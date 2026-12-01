"""
Interaktiv arizalar — oqim:

    new  →  in_progress  →  pending_review  →  completed
                ↑                  │
                └── (return) ──────┘

    Har qanday paytda: → rejected (rahbar rad etadi)

Ariza kelib tushishi:
  - PUBLIC endpoint orqali (mobil ilova)  → status = new; toifada bitta
    ijrochi bo'lsa to'g'ridan-to'g'ri unga biriktiriladi
  - Xodim o'zi qo'lda ("walk-in") kiritadi → status = in_progress, o'ziga
    yoki tanlagan hamkasbiga biriktiriladi. Toifada `allow_walkin` o'chiq
    bo'lsa (masalan Создание учётных записей) — faqat API orqali.

Toifalar (service_departments) bir-biriga ko'rinmaydi: xodim faqat rol
berishda o'ziga berilgan toifadagi arizalarni ko'radi va bajaradi
(utils.interactive_categories_for).

Ishtirokchilar:
  - user (ariza yuboruvchi)          — apidan yoki mobil ilovadan
  - admin (rahbar: admin+)          — biriktiradi, tasdiqlaydi, qaytaradi, rad etadi
  - worker (biriktirilgan xodim)     — bajarildini yuboradi
"""
import secrets
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from sqlalchemy.orm import joinedload
from sqlalchemy import func
from app import db
from app.models import (
    InteractiveRequest, InteractiveRequestHistory,
    ServiceDepartment, ServiceType, User,
)
from app.utils import (
    is_admin_or_above, log_audit, fetch_employee_from_isup,
    get_scope, div_user_ids, dept_user_ids, WORKER_ROLES, FULL_ACCESS_ROLES,
    interactive_categories_for, interactive_holder_ids, page_granted,
)
from app.services import events
from app.services.periods import range_from_args, utc_bounds

interactive_public_bp = Blueprint('interactive_public', __name__)
interactive_req_bp = Blueprint('interactive_requests', __name__)

# Bir nechta xizmat turini tanlash mumkinligi — bo'limning `multi_type` bayrog'i
# orqali aniqlanadi (admin panelda sozlanadi).


# =========================================================================
# HELPERS
# =========================================================================

def _log_history(req, status, actor=None, note=''):
    h = InteractiveRequestHistory(
        request_id=req.id,
        status=status,
        actor_id=actor.id if actor else None,
        actor_name=actor.full_name if actor else '',
        note=note,
    )
    db.session.add(h)


def _resolve_types(type_ids, department_id):
    """type_ids ro'yxatini validatsiya qilib, ServiceType obyektlarini qaytaradi"""
    ids = list(dict.fromkeys(int(t) for t in type_ids if t))  # unique
    if not ids:
        return None, "Kamida bitta xizmat turi tanlanishi shart"

    if len(ids) > 1:
        dept = ServiceDepartment.query.get(department_id)
        if not dept or not dept.multi_type:
            return None, "Ushbu bo'lim uchun faqat bitta xizmat turi tanlanishi mumkin"

    types = ServiceType.query.filter(ServiceType.id.in_(ids)).all()
    if len(types) != len(ids):
        return None, "Ba'zi xizmat turlari topilmadi"

    for t in types:
        if t.department_id != department_id:
            return None, f"'{t.name}' ushbu bo'limga tegishli emas"

    return types, None


def _read_type_ids(data):
    """`type_ids` array yoki eski `type_id` / `service_type` skalyar formalarni qabul qiladi"""
    if isinstance(data.get('type_ids'), list):
        return data['type_ids']
    single = data.get('type_id') or data.get('service_type')
    return [single] if single else []


def _on_vacation_ids():
    from app.models import Vacation
    from datetime import date as _date
    today = _date.today()
    return {v.user_id for v in Vacation.query.filter(
        Vacation.from_date <= today, Vacation.to_date >= today
    ).all()}


def _auto_assignee(category_id):
    """Toifada bitta ijrochi bo'lsa — o'sha xodim (aks holda None).

    Ijrochi — toifa berilgan oddiy xodim/agent. Ular yo'q bo'lib, toifada
    yagona bo'lim rahbari bo'lsa, ariza unga tushadi. Tatildagilar hisobga
    olinmaydi; bir nechta ijrochi bo'lsa ariza umumiy navbatda qoladi.
    """
    ids = interactive_holder_ids(category_id) - _on_vacation_ids()
    if not ids:
        return None
    holders = User.query.filter(
        User.id.in_(ids),
        User.role.in_(('department_admin',) + tuple(WORKER_ROLES)),
    ).all()
    workers = [u for u in holders if u.role in WORKER_ROLES]
    if len(workers) == 1:
        return workers[0]
    if not workers and len(holders) == 1:
        return holders[0]
    return None


def _assign_auto(req, worker):
    req.assigned_to = worker.id
    req.assigned_by = None
    req.assigned_at = datetime.now(timezone.utc)
    req.status = 'in_progress'
    _log_history(req, 'in_progress', actor=None,
                 note=f"Avtomatik biriktirildi: {worker.full_name} (toifadagi yagona ijrochi)")
    events.interactive_assigned(req, worker.id, actor=None)


def _auto_assign(req, category_id):
    """API arizasini yagona ijrochiga biriktiradi (bo'lsa). commit qilmaydi."""
    worker = _auto_assignee(category_id)
    if worker is not None:
        _assign_auto(req, worker)
    return worker


def assign_backlog_to_sole_workers():
    """Navbatda turgan (biriktirilmagan, yangi) arizalarni toifadagi yagona
    ijrochiga o'tkazadi. Avtomatik biriktirish qo'shilishidan oldin kelgan
    yoki ijrochilar soni kamaygan toifadagi arizalar shu yo'l bilan uniki
    bo'ladi. commit qilmaydi; nechta ariza o'tkazilganini qaytaradi.
    """
    pending = (InteractiveRequest.query
               .filter(InteractiveRequest.assigned_to.is_(None),
                       InteractiveRequest.status == 'new')
               .order_by(InteractiveRequest.created_at).all())
    by_cat = {}
    for req in pending:
        by_cat.setdefault(req.department_id, []).append(req)

    moved = 0
    for cat_id, reqs in by_cat.items():
        worker = _auto_assignee(cat_id)
        if worker is None:
            continue
        for req in reqs:
            _assign_auto(req, worker)
            moved += 1
    return moved


# =========================================================================
# PUBLIC — MOBIL ILOVA UCHUN
# =========================================================================

@interactive_public_bp.route('/employee/<tabel_num>', methods=['GET'])
def public_employee_lookup(tabel_num):
    """ISUP tizimidan tabel raqami bo'yicha xodim ma'lumotlari"""
    info = fetch_employee_from_isup(tabel_num)
    if not info:
        return jsonify({'error': 'Xodim topilmadi'}), 404
    return jsonify(info)


@interactive_public_bp.route('/departments', methods=['GET'])
def public_list_departments():
    depts = ServiceDepartment.query.order_by(ServiceDepartment.name).all()
    return jsonify([
        {'id': d.id, 'name': d.name, 'multi_type': bool(d.multi_type)}
        for d in depts
    ])


@interactive_public_bp.route('/departments/<int:dept_id>/types', methods=['GET'])
def public_list_types(dept_id):
    types = (ServiceType.query
             .filter_by(department_id=dept_id)
             .order_by(ServiceType.name)
             .all())
    return jsonify([{'id': t.id, 'name': t.name} for t in types])


@interactive_public_bp.route('/submit', methods=['POST'])
def public_submit():
    """Mobil ilovadan yangi ariza qabul qilish.

    Body:
        phone_num, tabel_num, department_id: majburiy
        type_ids: [1,2,...]  (yoki backward-compat: type_id / service_type)
        comment: ixtiyoriy
    """
    data = request.get_json() or {}

    phone_num = (data.get('phone_num') or '').strip()
    tabel_num = (data.get('tabel_num') or '').strip()
    comment = (data.get('comment') or '').strip()
    department_id = data.get('department_id')

    if not phone_num:
        return jsonify({'error': 'phone_num majburiy'}), 400
    if not tabel_num:
        return jsonify({'error': 'tabel_num majburiy'}), 400
    if not department_id:
        return jsonify({'error': 'department_id majburiy'}), 400

    dept = ServiceDepartment.query.get(int(department_id))
    if not dept:
        return jsonify({'error': "Bo'lim topilmadi"}), 404

    types, err = _resolve_types(_read_type_ids(data), int(department_id))
    if err:
        return jsonify({'error': err}), 400

    # ISUP dan xodim ma'lumotlari
    emp = fetch_employee_from_isup(tabel_num) or {}

    req = InteractiveRequest(
        tracking_id=secrets.token_urlsafe(9),
        phone_num=phone_num,
        tabel_num=tabel_num,
        full_name=emp.get('full_name') or '',
        position=emp.get('position') or '',
        division=emp.get('division') or '',
        comment=comment,
        department_id=int(department_id),
        source='public',
        status='new',
    )
    req.types = types
    db.session.add(req)
    db.session.flush()

    type_names = ", ".join(t.name for t in types)
    _log_history(req, 'new', actor=None,
                 note=f"Ariza qabul qilindi: {type_names}")
    _auto_assign(req, req.department_id)
    db.session.commit()

    return jsonify(req.to_public(with_history=True)), 201


@interactive_public_bp.route('/status/<tracking_id>', methods=['GET'])
def public_status(tracking_id):
    """Yakka ariza holati (tracking_id orqali)"""
    req = InteractiveRequest.query.filter_by(tracking_id=tracking_id).first()
    if not req:
        return jsonify({'error': 'Ariza topilmadi'}), 404
    return jsonify(req.to_public(with_history=True))


@interactive_public_bp.route('/history/<tabel_num>', methods=['GET'])
def public_history_by_tabel(tabel_num):
    """User tabel raqami bo'yicha barcha arizalari (eng yangisi birinchi)"""
    reqs = (InteractiveRequest.query
            .filter_by(tabel_num=tabel_num.strip())
            .order_by(InteractiveRequest.created_at.desc())
            .all())
    return jsonify({
        'tabel_num': tabel_num,
        'total': len(reqs),
        'items': [r.to_public(with_history=True) for r in reqs],
    })


# =========================================================================
# ICHKI — TIZIM ICHIDA
# =========================================================================

def _visible_categories(role, dept_id, div_id, user_id):
    """Rahbar/xodim ko'ra oladigan toifalar: None — hammasi.

    Boshqarma rahbari — boshqarmasidagi, bo'lim rahbari — bo'limidagi
    xodimlarga berilgan toifalar (+ o'ziniki); qolganlar — faqat o'ziga
    berilganlari. Rahbarning o'zida toifa bo'lmasa ham xodimlari toifasining
    navbatini ko'radi va taqsimlay oladi.
    """
    if role in FULL_ACCESS_ROLES:
        return None
    if role in ('admin', 'department_admin'):
        member_ids = _team_ids(role, dept_id, div_id, user_id)
        cats = set()
        for u in User.query.filter(User.id.in_(member_ids)).all():
            cats.update(interactive_categories_for(u))
        return cats
    return set(interactive_categories_for(User.query.get(user_id)))


def _team_ids(role, dept_id, div_id, user_id):
    """Rahbar ishini kuzatadigan xodimlar: boshqarma/bo'lim a'zolari (+o'zi)"""
    if role == 'admin':
        ids = dept_user_ids(dept_id) if dept_id else set()
    elif role == 'department_admin':
        ids = div_user_ids(div_id) if div_id else set()
    else:
        ids = set()
    ids.add(user_id)
    return ids


def _list_scope_filter(q, role, dept_id, div_id, user_id):
    """Interaktiv arizalar bo'yicha rol scope filtri (list va stats uchun umumiy).

    Ko'rinish:
      - superadmin/direksiya: hammasi
      - har kim: o'ziga biriktirilganlar + o'z toifasidagi hali hech kimga
        biriktirilmagan arizalar (umumiy navbat)
      - boshqarma / bo'lim rahbari: qo'shimcha ravishda boshqarmasi /
        bo'limi a'zolariga biriktirilganlar

    Toifalar bir-biriga ko'rinmaydi: "Создание учётных записей" berilmagan
    xodim bu toifaning navbatini ko'rmaydi.
    """
    if role in FULL_ACCESS_ROLES:
        return q
    cats = _visible_categories(role, dept_id, div_id, user_id) or set()
    conds = [
        InteractiveRequest.assigned_to == user_id,
        db.and_(InteractiveRequest.assigned_to.is_(None),
                InteractiveRequest.department_id.in_(cats)),
    ]
    if role in ('admin', 'department_admin'):
        conds.append(InteractiveRequest.assigned_to.in_(
            _team_ids(role, dept_id, div_id, user_id)))
    return q.filter(db.or_(*conds))


def _range_filter(q, d_from, d_to):
    """`from`/`to` (mahalliy kunlar) bo'yicha tushgan sana filtri; yo'q bo'lsa — hammasi."""
    if d_from is None:
        return q
    start, end = utc_bounds(d_from, d_to)
    return q.filter(InteractiveRequest.created_at >= start, InteractiveRequest.created_at < end)


def _category_arg(args):
    """`?category=<id>` — toifa filtri (ro'yxat, umumiy va batafsil statistika,
    eksport uchun umumiy). Bo'sh yoki noto'g'ri qiymat — hammasi."""
    val = (args.get('category') or '').strip()
    return int(val) if val.isdigit() else None


def _category_filter(q, category_id):
    if category_id is None:
        return q
    return q.filter(InteractiveRequest.department_id == category_id)


def _viewable_categories(role, dept_id, div_id, user_id):
    """Sahifada filtr sifatida taklif qilinadigan toifalar — ko'rinish
    doirasi bilan bir xil: hammasini ko'radigan rahbar barcha toifalarni,
    ijrochi / bo'lim rahbari faqat o'z ko'lamidagilarni."""
    q = ServiceDepartment.query.order_by(ServiceDepartment.id)
    if not _can_view_all(role, user_id):
        cats = _visible_categories(role, dept_id, div_id, user_id) or set()
        q = q.filter(ServiceDepartment.id.in_(cats)) if cats else q.filter(False)
    return [{'id': c.id, 'name': c.name} for c in q.all()]


def _can_view_all(role, user_id):
    """Barcha arizalarni (ikkala toifa, barcha ijrochilar) ko'rish huquqi.

    "Ko'rish" va "bajarish" alohida: sahifa rol yoki shaxsiy matritsada
    ATAYIN berilgan rahbar/xodim hamma arizani ko'radi, lekin biriktirish,
    tasdiqlash va tahrirlash avvalgidek toifa va ko'lam bo'yicha cheklanadi
    (`_list_scope_filter` — "ish doirasi"). Toifa berilgani uchun sahifa
    o'zi ochilgan ijrochi esa faqat o'z toifasini ko'radi.
    """
    if role in FULL_ACCESS_ROLES:
        return True
    return page_granted(User.query.get(user_id), 'interactive_requests')


def _view_filter(q, role, dept_id, div_id, user_id):
    """Ro'yxat/tafsilot/statistika uchun ko'rinish filtri."""
    if _can_view_all(role, user_id):
        return q
    return _list_scope_filter(q, role, dept_id, div_id, user_id)


def _work_scope_parts(role, dept_id, div_id, user_id):
    """`_in_work_scope` uchun bir marta hisoblanadigan qismlar."""
    cats = _visible_categories(role, dept_id, div_id, user_id) or set()
    team = _team_ids(role, dept_id, div_id, user_id) if role in ('admin', 'department_admin') else set()
    return cats, team


def _in_work_scope(r, role, user_id, cats, team):
    """`_list_scope_filter` ning Python ko'rinishi — ariza ustida amal
    bajarish mumkinmi (frontend `can_act` shunga qaraydi)."""
    if role in FULL_ACCESS_ROLES:
        return True
    if r.assigned_to == user_id:
        return True
    if r.assigned_to is None and r.department_id in cats:
        return True
    return r.assigned_to in team


def _visible_request(req_id, role, dept_id, div_id, user_id):
    """Ish doirasidagi ariza (amal bajarish uchun), bo'lmasa None."""
    q = _list_scope_filter(InteractiveRequest.query, role, dept_id, div_id, user_id)
    return q.filter(InteractiveRequest.id == req_id).first()


def _work_request(req_id, role, dept_id, div_id, user_id):
    """(ariza, xato-javob). Ariza ko'rinadi-yu ish doirasida bo'lmasa —
    403 bilan tushunarli xabar (ilgari 404 "topilmadi" chiqardi)."""
    r = _visible_request(req_id, role, dept_id, div_id, user_id)
    if r is not None:
        return r, None
    seen = _view_filter(InteractiveRequest.query, role, dept_id, div_id, user_id) \
        .filter(InteractiveRequest.id == req_id).first()
    if seen is not None:
        return None, (jsonify({'error': "Bu ariza sizning ish doirangizda emas — faqat ko'rish mumkin"}), 403)
    return None, (jsonify({'error': 'Ariza topilmadi'}), 404)


@interactive_req_bp.route('/my-categories', methods=['GET'])
@jwt_required()
def my_categories():
    """Joriy xodim ishlaydigan toifalar — "Ariza yaratish" oynasi uchun"""
    role, dept_id, div_id = get_scope(get_jwt())
    cats = _visible_categories(role, dept_id, div_id, int(get_jwt_identity()))
    q = ServiceDepartment.query
    if cats is not None:
        q = q.filter(ServiceDepartment.id.in_(cats))
    return jsonify([d.to_dict() for d in q.order_by(ServiceDepartment.name).all()])


@interactive_req_bp.route('', methods=['GET'])
@jwt_required()
def list_requests():
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())

    if assign_backlog_to_sole_workers():
        db.session.commit()

    d_from, d_to, err = range_from_args(request.args)
    if err:
        return jsonify({'error': err}), 400
    q = _range_filter(_view_filter(InteractiveRequest.query, role, dept_id, div_id, user_id), d_from, d_to)
    q = _category_filter(q, _category_arg(request.args))

    for param, col in [
        ('status', InteractiveRequest.status),
        ('department_id', InteractiveRequest.department_id),
        ('assigned_to', InteractiveRequest.assigned_to),
        ('tabel_num', InteractiveRequest.tabel_num),
    ]:
        val = request.args.get(param)
        if val:
            q = q.filter(col == val)

    reqs = q.order_by(InteractiveRequest.created_at.desc()).all()
    cats, team = _work_scope_parts(role, dept_id, div_id, user_id)
    out = []
    for r in reqs:
        d = r.to_dict()
        d['can_act'] = _in_work_scope(r, role, user_id, cats, team)
        out.append(d)
    return jsonify(out)


@interactive_req_bp.route('/<int:req_id>', methods=['GET'])
@jwt_required()
def get_request(req_id):
    # Ro'yxatdagi ko'rinish qoidasi bilan bir xil — ilgari ID bo'yicha har
    # kim istalgan arizani (telefon raqami va izohlari bilan) ocha olardi
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())
    r = _view_filter(InteractiveRequest.query, role, dept_id, div_id, user_id) \
        .filter(InteractiveRequest.id == req_id).first()
    if r is None:
        return jsonify({'error': 'Ariza topilmadi'}), 404
    d = r.to_dict()
    cats, team = _work_scope_parts(role, dept_id, div_id, user_id)
    d['can_act'] = _in_work_scope(r, role, user_id, cats, team)
    d['history'] = [h.to_public() for h in r.history]
    return jsonify(d)


@interactive_req_bp.route('/<int:req_id>', methods=['DELETE'])
@jwt_required()
def delete_request(req_id):
    """Arizani o'chirish. Faqat admin+ (boshqarma rahbari va yuqori)."""
    role, dept_id, div_id = get_scope(get_jwt())
    if not is_admin_or_above(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    r, err = _work_request(req_id, role, dept_id, div_id, int(get_jwt_identity()))
    if err:
        return err
    label = f"{r.tabel_num} — {', '.join(t.name for t in r.types)}"
    events.interactive_deleted(r.id)
    db.session.delete(r)
    log_audit('delete', 'interactive_request', req_id, entity_label=label)
    db.session.commit()
    return jsonify({'message': "O'chirildi"})


@interactive_req_bp.route('/<int:req_id>', methods=['PUT'])
@jwt_required()
def edit_request(req_id):
    """Ariza asosiy ma'lumotlarini tahrirlash (phone, tabel, department, types, comment).

    Ruxsat: boshqarma yoki bo'lim rahbari — o'ziga ko'rinadigan arizani.
    Toifa o'zgarsa va ijrochida yangi toifa bo'lmasa, ariza yangi toifa
    navbatiga o'tadi (noto'g'ri toifada kelgan arizani to'g'rilash uchun).
    Yakunlangan yoki rad etilgan arizani tahrirlab bo'lmaydi.
    """
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())

    if not (is_admin_or_above(role) or role == 'department_admin'):
        return jsonify({'error': "Ruxsat yo'q"}), 403
    r, err = _work_request(req_id, role, dept_id, div_id, user_id)
    if err:
        return err

    if r.status in ('completed', 'rejected'):
        return jsonify({'error': "Yakunlangan arizani tahrirlab bo'lmaydi"}), 400

    data = request.get_json() or {}
    actor = User.query.get(user_id)

    changed = []
    category_changed = False

    if 'phone_num' in data:
        v = (data.get('phone_num') or '').strip()
        if not v:
            return jsonify({'error': "phone_num bo'sh bo'lishi mumkin emas"}), 400
        if v != r.phone_num:
            r.phone_num = v
            changed.append('telefon')

    if 'tabel_num' in data:
        v = (data.get('tabel_num') or '').strip()
        if not v:
            return jsonify({'error': "tabel_num bo'sh bo'lishi mumkin emas"}), 400
        if v != r.tabel_num:
            r.tabel_num = v
            emp = fetch_employee_from_isup(v) or {}
            r.full_name = emp.get('full_name') or ''
            r.position = emp.get('position') or ''
            r.division = emp.get('division') or ''
            changed.append('tabel')

    if 'comment' in data:
        v = (data.get('comment') or '').strip()
        if v != (r.comment or ''):
            r.comment = v
            changed.append('izoh')

    new_dept_id = data.get('department_id')
    new_type_ids = _read_type_ids(data) if ('type_ids' in data or 'type_id' in data or 'service_type' in data) else None

    if new_dept_id or new_type_ids is not None:
        dept_id_final = int(new_dept_id) if new_dept_id else r.department_id
        dept = ServiceDepartment.query.get(dept_id_final)
        if not dept:
            return jsonify({'error': "Bo'lim topilmadi"}), 404

        if new_type_ids is not None:
            types, err = _resolve_types(new_type_ids, dept_id_final)
            if err:
                return jsonify({'error': err}), 400
        else:
            types = list(r.types)
            for t in types:
                if t.department_id != dept_id_final:
                    return jsonify({'error': "Xizmat turlari yangi bo'limga mos emas — turlarini ham yangilang"}), 400

        if dept_id_final != r.department_id:
            r.department_id = dept_id_final
            category_changed = True
            changed.append("xizmat bo'limi")
        if new_type_ids is not None:
            r.types = types
            changed.append("xizmat turlari")

    # Ijrochi yangi toifada ishlamasa — ariza o'sha toifa navbatiga o'tadi
    moved = (category_changed and r.assigned_to is not None
             and r.assigned_to not in interactive_holder_ids(r.department_id))
    if moved:
        r.assigned_to = None
        r.assigned_by = None
        r.assigned_at = None
        r.status = 'new'

    if changed:
        _log_history(r, r.status, actor=actor,
                     note="Tahrirlandi: " + ", ".join(changed))
        if moved:
            name = r.department.name if r.department else ''
            _log_history(r, 'new', actor=actor,
                         note=f"«{name}» toifasi navbatiga o'tkazildi")
            _auto_assign(r, r.department_id)
        log_audit('update', 'interactive_request', r.id,
                  entity_label=r.tabel_num, details=", ".join(changed))
        db.session.commit()

    d = r.to_dict()
    d['history'] = [h.to_public() for h in r.history]
    return jsonify(d)


@interactive_req_bp.route('/walkin', methods=['POST'])
@jwt_required()
def walkin_create():
    """Xodim o'zi qo'lda kiritayotgan ariza (telefon orqali kelgan zayavka).

    Ariza yaratuvchining o'ziga yoki `assigned_to` da ko'rsatilgan
    hamkasbiga biriktiriladi, status = in_progress. Faqat xodimga berilgan
    va qo'lda yaratishga ruxsat etilgan (`allow_walkin`) toifada.
    """
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())
    actor = User.query.get(user_id)
    if not actor:
        return jsonify({'error': "Foydalanuvchi topilmadi"}), 401

    data = request.get_json() or {}

    phone_num = (data.get('phone_num') or '').strip()
    tabel_num = (data.get('tabel_num') or '').strip()
    comment = (data.get('comment') or '').strip()
    department_id = data.get('department_id')

    if not (phone_num and tabel_num and department_id):
        return jsonify({'error': 'phone_num, tabel_num, department_id majburiy'}), 400

    dept = ServiceDepartment.query.get(int(department_id))
    if not dept:
        return jsonify({'error': "Bo'lim topilmadi"}), 404
    if not dept.allow_walkin:
        return jsonify({'error': f"«{dept.name}» arizalari faqat API orqali qabul qilinadi"}), 400

    cats = _visible_categories(role, dept_id, div_id, user_id)
    if cats is not None and dept.id not in cats:
        return jsonify({'error': "Bu toifadagi arizalar bilan ishlash huquqingiz yo'q"}), 403

    types, err = _resolve_types(_read_type_ids(data), int(department_id))
    if err:
        return jsonify({'error': err}), 400

    assignee = actor
    if data.get('assigned_to') and int(data['assigned_to']) != user_id:
        allowed = {w.id: w for w in _assignable_workers(role, dept_id, div_id, user_id, dept.id)}
        assignee = allowed.get(int(data['assigned_to']))
        if assignee is None:
            return jsonify({'error': "Bu xodimga biriktirish huquqingiz yo'q"}), 403

    emp = fetch_employee_from_isup(tabel_num) or {}
    now = datetime.now(timezone.utc)
    req = InteractiveRequest(
        tracking_id=secrets.token_urlsafe(9),
        phone_num=phone_num,
        tabel_num=tabel_num,
        full_name=emp.get('full_name') or '',
        position=emp.get('position') or '',
        division=emp.get('division') or '',
        comment=comment,
        department_id=int(department_id),
        source='walkin',
        status='in_progress',
        assigned_to=assignee.id,
        assigned_by=user_id,
        assigned_at=now,
    )
    req.types = types
    db.session.add(req)
    db.session.flush()

    type_names = ", ".join(t.name for t in types)
    _log_history(req, 'new', actor=actor,
                 note=f"Ariza qo'lda kiritildi (walk-in): {type_names}")
    if assignee.id == user_id:
        _log_history(req, 'in_progress', actor=actor,
                     note="Ariza yaratuvchi xodimga biriktirildi")
    else:
        _log_history(req, 'in_progress', actor=actor,
                     note=f"{assignee.full_name} xodimga biriktirildi")
        events.interactive_assigned(req, assignee.id, actor=actor)

    log_audit('create', 'interactive_request', req.id,
              entity_label=f"{tabel_num} — {type_names}",
              details=f"walk-in, source={req.source}")
    db.session.commit()
    return jsonify(req.to_dict()), 201


def _assignable_workers(role, dept_id, div_id, user_id, category_id):
    """Shu toifadagi arizani kimga yuklash mumkin. Tatildagilar chiqariladi.

    Faqat toifa berilgan xodimlar (toifalar bir-biriga o'tmaydi):
      - superadmin/direksiya: toifadagi barcha xodimlar
      - boshqarma rahbari: o'z boshqarmasidagilari
      - bo'lim rahbari va oddiy xodim: o'z bo'limidagilari (+ o'zi)
    """
    ids = interactive_holder_ids(category_id)
    if role not in FULL_ACCESS_ROLES:
        if role == 'admin':
            ids &= _team_ids('admin', dept_id, div_id, user_id)
        elif div_id:
            ids &= _team_ids('department_admin', dept_id, div_id, user_id)
        else:
            ids &= {user_id}
    ids -= _on_vacation_ids()
    if not ids:
        return []
    return (User.query
            .filter(User.id.in_(ids), User.is_active == True)
            .order_by(User.full_name).all())


def _can_assign(role, user_id, req):
    """Arizani (qayta) yuklay oladimi. Rahbar — o'ziga ko'rinadigan har
    qanday arizani, oddiy xodim — navbatdagi yoki o'ziga biriktirilganini."""
    if req.status in ('completed', 'rejected'):
        return False
    if is_admin_or_above(role) or role == 'department_admin':
        return True
    return req.status in ('new', 'in_progress') and req.assigned_to in (None, user_id)


@interactive_req_bp.route('/assignable-workers', methods=['GET'])
@jwt_required()
def assignable_workers():
    """Arizani yuklash mumkin bo'lgan xodimlar.

    `?request_id=` yoki `?department_id=` (toifa) — shu toifa bo'yicha.
    Parametrsiz — joriy xodimning barcha toifalari bo'yicha.
    """
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())
    cats = _visible_categories(role, dept_id, div_id, user_id)

    if request.args.get('request_id'):
        r = _visible_request(int(request.args['request_id']), role, dept_id, div_id, user_id)
        if r is None or not _can_assign(role, user_id, r):
            return jsonify([])
        cat_ids = [r.department_id]
    elif request.args.get('department_id'):
        cat_ids = [int(request.args['department_id'])]
        if cats is not None and cat_ids[0] not in cats:
            return jsonify([])
    else:
        cat_ids = sorted(cats) if cats is not None else [
            d.id for d in ServiceDepartment.query.all()]

    seen = {}
    for cid in cat_ids:
        for w in _assignable_workers(role, dept_id, div_id, user_id, cid):
            seen[w.id] = w
    workers = sorted(seen.values(), key=lambda w: w.full_name or '')
    return jsonify([w.to_dict() for w in workers])


@interactive_req_bp.route('/<int:req_id>/assign', methods=['POST'])
@jwt_required()
def assign(req_id):
    """Arizani xodimga yuklash yoki boshqaga qayta yuklash (status → in_progress).

    Bo'lim rahbari — o'z bo'limi xodimlariga; oddiy xodim — navbatdagi yoki
    o'ziga biriktirilgan arizani o'zi olishi yoki hamkasbiga berishi mumkin.
    Faqat shu toifa berilgan xodimga.
    """
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())

    r, err = _work_request(req_id, role, dept_id, div_id, user_id)
    if err:
        return err
    if r.status in ('completed', 'rejected'):
        return jsonify({'error': "Yakunlangan arizani qayta biriktirib bo'lmaydi"}), 400
    if not _can_assign(role, user_id, r):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    data = request.get_json() or {}
    worker_id = data.get('user_id')
    if not worker_id:
        return jsonify({'error': 'user_id majburiy'}), 400

    # Tatildagi xodimga biriktirib bo'lmaydi
    from app.models import Vacation
    from datetime import date as _date
    today = _date.today()
    vac = Vacation.query.filter(
        Vacation.user_id == int(worker_id),
        Vacation.from_date <= today,
        Vacation.to_date >= today,
    ).first()
    if vac:
        return jsonify({'error': f"Bu xodim tatilda ({vac.type_label if hasattr(vac,'type_label') else vac.type}), biriktirib bo'lmaydi"}), 400

    allowed_ids = {w.id for w in _assignable_workers(role, dept_id, div_id, user_id, r.department_id)}
    if int(worker_id) not in allowed_ids:
        return jsonify({'error': "Bu xodimga biriktirish huquqingiz yo'q"}), 403

    worker = User.query.get(int(worker_id))
    if not worker or not worker.is_active:
        return jsonify({'error': 'Xodim topilmadi'}), 404

    actor = User.query.get(user_id)
    now = datetime.now(timezone.utc)

    prev_assignee = r.assignee.full_name if r.assignee else None
    r.assigned_to = worker.id
    r.assigned_by = user_id
    r.assigned_at = now
    r.status = 'in_progress'

    if worker.id == user_id and not prev_assignee:
        note = f"{worker.full_name} arizani o'zi qabul qildi"
    elif prev_assignee and prev_assignee != worker.full_name:
        note = f"{prev_assignee} → {worker.full_name} ga qayta biriktirildi"
    else:
        note = f"{worker.full_name} xodimga biriktirildi"
    _log_history(r, 'in_progress', actor=actor, note=note)

    log_audit('assign', 'interactive_request', r.id,
              entity_label=f"{r.tabel_num} → {worker.full_name}")
    events.interactive_assigned(r, worker.id, actor=actor)
    db.session.commit()
    return jsonify(r.to_dict())


@interactive_req_bp.route('/<int:req_id>/submit-review', methods=['POST'])
@jwt_required()
def submit_review(req_id):
    """Xodim: 'Bajarildi' — rahbarqa tekshirish uchun yuboradi (status → pending_review)"""
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())
    actor = User.query.get(user_id)
    # Faqat ish doirasidagi ariza — ilgari ID bo'yicha istalgan ariza olinardi
    r, err = _work_request(req_id, role, dept_id, div_id, user_id)
    if err:
        return err

    if r.status != 'in_progress':
        return jsonify({'error': "Faqat 'Ishlash jarayonida' bo'lgan arizani yuborish mumkin"}), 400

    # Faqat biriktirilgan xodim yoki admin yubora oladi
    if r.assigned_to != user_id and not is_admin_or_above(role):
        return jsonify({'error': "Bu ariza sizga biriktirilmagan"}), 403

    data = request.get_json() or {}
    result = (data.get('result_note') or '').strip()

    r.status = 'pending_review'
    r.result_note = result
    r.submitted_review_at = datetime.now(timezone.utc)

    _log_history(r, 'pending_review', actor=actor,
                 note=result or "Ish bajarildi, rahbar tekshiruvi kutilmoqda")
    log_audit('submit_review', 'interactive_request', r.id,
              entity_label=r.tabel_num)
    events.interactive_status_changed(r, 'pending_review', actor=actor)
    db.session.commit()
    return jsonify(r.to_dict())


def _can_review(role, dept_id, div_id, user_id, req):
    """Rahbar arizani review qila oladimi (approve/return/reject)?
       - superadmin/direksiya: hammasi
       - boshqarma / bo'lim rahbari: faqat o'z boshqarmasi / bo'limi
         a'zolariga yoki o'ziga biriktirilgan arizalar
    """
    if role in FULL_ACCESS_ROLES:
        return True
    # Rahbar o'zi bajargan arizani o'zi tasdiqlaydi — bo'limda boshqa
    # ijrochi bo'lmasa ariza unga tushadi va yakunlovchi ham o'zi
    if role in ('admin', 'department_admin'):
        return req.assigned_to in _team_ids(role, dept_id, div_id, user_id)
    return False


@interactive_req_bp.route('/<int:req_id>/approve', methods=['POST'])
@jwt_required()
def approve(req_id):
    """Rahbar: 'Tasdiqlandi' → status = completed (yakuniy)"""
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())

    r = InteractiveRequest.query.get_or_404(req_id)
    if not _can_review(role, dept_id, div_id, user_id, r):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    if r.status != 'pending_review':
        return jsonify({'error': "Faqat 'Tasdiqlash kutilmoqda' arizani tasdiqlash mumkin"}), 400

    actor = User.query.get(user_id)

    r.status = 'completed'
    r.reviewed_by = actor.id
    r.completed_at = datetime.now(timezone.utc)

    _log_history(r, 'completed', actor=actor, note="Rahbar tomonidan tasdiqlandi")
    log_audit('approve', 'interactive_request', r.id, entity_label=r.tabel_num)
    events.interactive_status_changed(r, 'completed', actor=actor)
    db.session.commit()
    return jsonify(r.to_dict())


@interactive_req_bp.route('/<int:req_id>/return', methods=['POST'])
@jwt_required()
def return_to_worker(req_id):
    """Rahbar: 'Qaytarildi' — ish chala, xodim qayta bajaradi (status → in_progress)"""
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())

    r = InteractiveRequest.query.get_or_404(req_id)
    if not _can_review(role, dept_id, div_id, user_id, r):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    if r.status != 'pending_review':
        return jsonify({'error': "Faqat 'Tasdiqlash kutilmoqda' arizani qaytarish mumkin"}), 400

    data = request.get_json() or {}
    reason = (data.get('return_reason') or data.get('reason') or '').strip()
    if not reason:
        return jsonify({'error': "Qaytarish sababi kiritilishi shart"}), 400

    actor = User.query.get(user_id)

    r.status = 'in_progress'
    r.return_count = (r.return_count or 0) + 1
    r.result_note = ''  # yangi urinish uchun

    _log_history(r, 'in_progress', actor=actor,
                 note=f"Qaytarildi (#{r.return_count}): {reason}")
    log_audit('return', 'interactive_request', r.id,
              entity_label=r.tabel_num, details=reason)
    events.interactive_status_changed(r, 'in_progress', actor=actor, reason=reason)
    db.session.commit()
    return jsonify(r.to_dict())


@interactive_req_bp.route('/<int:req_id>/reject', methods=['POST'])
@jwt_required()
def reject(req_id):
    """Rad etish (butunlay bekor qiladi) — sabab majburiy.

    Rahbar — o'zi tekshiradigan arizani; ijrochi — o'ziga biriktirilgan
    arizani o'qib chiqib bajarib bo'lmasa (rahbarga xabar boradi).
    """
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())

    r = InteractiveRequest.query.get_or_404(req_id)
    is_assignee = r.assigned_to == user_id and r.status in ('new', 'in_progress')
    if not (is_assignee or _can_review(role, dept_id, div_id, user_id, r)):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    if r.status in ('completed', 'rejected'):
        return jsonify({'error': "Ariza allaqachon yakunlangan"}), 400

    data = request.get_json() or {}
    reason = (data.get('reject_reason') or '').strip()
    if not reason:
        return jsonify({'error': "Rad etish sababi kiritilishi shart"}), 400

    actor = User.query.get(user_id)

    r.status = 'rejected'
    r.reject_reason = reason
    r.reviewed_by = actor.id
    r.completed_at = datetime.now(timezone.utc)

    _log_history(r, 'rejected', actor=actor, note=reason)
    log_audit('reject', 'interactive_request', r.id,
              entity_label=r.tabel_num, details=reason)
    events.interactive_status_changed(r, 'rejected', actor=actor, reason=reason)
    db.session.commit()
    return jsonify(r.to_dict())


@interactive_req_bp.route('/stats/summary', methods=['GET'])
@jwt_required()
def stats_summary():
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())

    d_from, d_to, err = range_from_args(request.args)
    if err:
        return jsonify({'error': err}), 400
    base = _range_filter(_view_filter(InteractiveRequest.query, role, dept_id, div_id, user_id), d_from, d_to)
    base = _category_filter(base, _category_arg(request.args))

    rows = (base.with_entities(InteractiveRequest.status,
                               func.count(InteractiveRequest.id))
            .group_by(InteractiveRequest.status).all())
    by_status = {s: c for s, c in rows}

    return jsonify({
        'total': sum(by_status.values()),
        'by_status': {
            k: by_status.get(k, 0)
            for k in ('new', 'in_progress', 'pending_review', 'completed', 'rejected')
        },
        # Sahifadagi toifa filtri uchun — ko'rinish doirasidagi toifalar
        'categories': _viewable_categories(role, dept_id, div_id, user_id),
    })

from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from app import db
from app.models import (
    User, Division, RolePage, UserPage, AdminPermission, RolePermission,
    ServiceDepartment,
)
from app.utils import (
    get_scope, is_superadmin, can_manage_roles, can_manage_page_access, log_audit,
    PAGES, PAGE_KEYS, LOCKED_ROLES, SERVICE_PROVIDER_PAGES,
    DEFAULT_ROLE_PAGES, role_page_matrix, allowed_pages, allowed_pages_for_user,
    user_page_override, PERMISSION_DEFS, PERMISSION_KEYS,
    DEFAULT_ROLE_PERMISSIONS, FULL_ACCESS_ROLES, role_permission_matrix,
    role_permissions, effective_permissions, interactive_categories_for,
    page_granted,
)

permissions_bp = Blueprint('permissions', __name__)

VALID_ROLES = ('superadmin', 'director', 'deputy_director', 'admin',
               'department_admin', 'user', 'agent')

ROLE_LABELS = {
    'superadmin': 'Bosh Administrator',
    'director': 'Direksiya Direktori',
    'deputy_director': "Direktor O'rinbosari",
    'admin': "Boshqarma Rahbari",
    'department_admin': "Bo'lim Rahbari",
    'user': 'Xodim',
    'agent': 'Interaktiv xizmat agenti',
}


@permissions_bp.route('/users', methods=['GET'])
@jwt_required()
def list_users():
    role, _, _ = get_scope(get_jwt())
    if not can_manage_roles(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    users = User.query.filter_by(is_active=True).order_by(User.full_name).all()
    return jsonify([_user_dict(u) for u in users])


@permissions_bp.route('/roles', methods=['GET'])
@jwt_required()
def get_roles():
    return jsonify([{'value': k, 'label': v} for k, v in ROLE_LABELS.items()])


@permissions_bp.route('/definitions', methods=['GET'])
@jwt_required()
def get_permission_definitions():
    """Rol berish oynasida ko'rsatiladigan qo'shimcha huquqlar ro'yxati."""
    return jsonify(PERMISSION_DEFS)


def _set_permissions(user, permissions):
    """Foydalanuvchining qo'shimcha huquqlarini yangilaydi (commit chaqirmaydi)."""
    allowed = [p for p in (permissions or []) if p in PERMISSION_KEYS]
    record = user.admin_permission
    if record is None:
        record = AdminPermission(user_id=user.id)
        db.session.add(record)
    record.permissions = allowed
    record.updated_at = datetime.now(timezone.utc)
    return allowed


@permissions_bp.route('/set-role', methods=['POST'])
@jwt_required()
def set_role():
    role, _, _ = get_scope(get_jwt())
    if not can_manage_roles(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    data = request.get_json()
    user_id = data.get('user_id')
    new_role = data.get('role', 'user')
    dept_id = data.get('department_id') or None
    div_id = data.get('division_id') or None
    # `permissions` yuborilmasa mavjud huquqlar tegilmaydi (eski mijozlar uchun)
    permissions = data.get('permissions')
    # Interaktiv ariza toifalari (service_departments.id) — yuborilmasa tegilmaydi
    categories = data.get('interactive_categories')
    if categories is not None and not isinstance(categories, list):
        return jsonify({'error': "interactive_categories ro'yxat bo'lishi kerak"}), 400

    if new_role not in VALID_ROLES:
        return jsonify({'error': "Noto'g'ri rol"}), 400

    user = User.query.get_or_404(user_id)

    if user.role == 'superadmin':
        return jsonify({'error': "Bosh admin rolini o'zgartirib bo'lmaydi"}), 400

    # Direktor Bosh Administrator yoki direktor tayinlay olmaydi va o'ziga
    # teng/yuqori xodimning rolini o'zgartirmaydi (ilgari direktor o'zini
    # yoki istalgan odamni superadmin qila olardi)
    if role != 'superadmin':
        if new_role in ('superadmin', 'director'):
            return jsonify({'error': "Bu rolni faqat Bosh Administrator beradi"}), 403
        if user.role in ('superadmin', 'director'):
            return jsonify({'error': "Bu xodimning rolini faqat Bosh Administrator o'zgartiradi"}), 403

    user.role = new_role
    granted = None
    if permissions is not None:
        granted = _set_permissions(user, permissions)
    if categories is not None:
        valid = {d.id for d in ServiceDepartment.query.all()}
        user.interactive_categories = sorted(
            {int(c) for c in categories if str(c).isdigit() and int(c) in valid})

    if new_role == 'admin':
        user.department_id = dept_id
        user.division_id = None
    elif new_role == 'department_admin':
        user.division_id = div_id
        if div_id:
            div = Division.query.get(div_id)
            user.department_id = div.department_id if div else None
        else:
            user.department_id = dept_id
    else:
        # user: assign home division/dept
        user.division_id = div_id
        if div_id:
            div = Division.query.get(div_id)
            user.department_id = div.department_id if div else dept_id
        else:
            user.department_id = dept_id

    details = f"role={new_role}, dept_id={user.department_id}, div_id={user.division_id}"
    if granted is not None:
        details += f", huquqlar={','.join(granted) or '—'}"
    if categories is not None:
        details += f", toifalar={','.join(map(str, user.interactive_categories)) or '—'}"
    log_audit('set_role', 'user', user.id, entity_label=user.full_name, details=details)
    db.session.commit()

    # Toifada yagona ijrochi qolgan bo'lsa — navbatdagi arizalar unga o'tadi
    from app.routes.interactive_requests import assign_backlog_to_sole_workers
    if assign_backlog_to_sole_workers():
        db.session.commit()
    return jsonify({'message': "Rol o'zgartirildi", 'user': _user_dict(user)})


@permissions_bp.route('/user/<int:user_id>', methods=['GET'])
@jwt_required()
def get_user_role(user_id):
    role, _, _ = get_scope(get_jwt())
    if not can_manage_roles(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    user = User.query.get_or_404(user_id)
    return jsonify(_user_dict(user))


# =========================================================================
# ROL ↔ SAHIFA MATRITSASI
# =========================================================================

@permissions_bp.route('/my-pages', methods=['GET'])
@jwt_required()
def my_pages():
    """Joriy foydalanuvchi ko'ra oladigan sahifalar — frontend nav/route uchun.

    Har ochilishda so'raladi, shuning uchun Bosh Administrator matritsani
    o'zgartirsa xodim qayta login qilmasdan (sahifa yangilanishida) ko'radi.
    """
    role, _, _ = get_scope(get_jwt())
    user = User.query.get(int(get_jwt_identity()))

    # Shaxsiy sozlama bo'lsa u ustun; bo'lmasa roldagi qiymat. JWT eskirgan
    # bo'lsa ham bazadagi rol ishlatiladi (user obyekti orqali).
    pages = allowed_pages_for_user(user) if user else allowed_pages(role)
    # Qo'shimcha huquqlar ham shu yerdan qaytadi: JWT uzoq yashaydi, yangi
    # berilgan huquq xodim qayta kirmasdan, sahifa yangilanishida kuchga kirsin
    perms = effective_permissions(user) if user else role_permissions(role)
    return jsonify({
        'role': role,
        'pages': pages,
        'permissions': perms,
        'home': _home_path(pages),
    })


def _home_path(pages):
    """Rolning bosh sahifasi — PAGES tartibidagi birinchi ruxsat etilgani"""
    for p in PAGES:
        if p['key'] in pages:
            return p['path']
    return '/'


@permissions_bp.route('/page-access', methods=['GET'])
@jwt_required()
def get_page_access():
    """To'liq matritsa — faqat Bosh Administrator uchun"""
    role, _, _ = get_scope(get_jwt())
    if not can_manage_page_access(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    matrix = role_page_matrix()
    return jsonify({
        'roles': [
            {
                'value': r,
                'label': ROLE_LABELS.get(r, r),
                'locked': r in LOCKED_ROLES,
                # Huquqlar to'liq kirish rollarida doim yoqiq — o'zgartirilmaydi
                'perm_locked': r in FULL_ACCESS_ROLES,
                'user_count': User.query.filter_by(role=r, is_active=True).count(),
            }
            for r in VALID_ROLES
        ],
        'pages': PAGES,
        'matrix': matrix,
        'defaults': DEFAULT_ROLE_PAGES,
        'service_provider_pages': list(SERVICE_PROVIDER_PAGES),
        # Rol ↔ qo'shimcha huquq matritsasi (loyihani tahrirlash/o'chirish,
        # barcha loyihalarni ko'rish, ...) — sahifalar bilan bitta oynada
        'permissions': PERMISSION_DEFS,
        'permission_matrix': role_permission_matrix(),
        'permission_defaults': DEFAULT_ROLE_PERMISSIONS,
    })


@permissions_bp.route('/page-access', methods=['PUT'])
@jwt_required()
def set_page_access():
    """Matritsani saqlash.

    Body: {
      "matrix": {"agent": ["interactive_requests"], ...},          # sahifalar
      "permission_matrix": {"admin": ["project.delete"], ...}      # huquqlar
    }

    Ikkalasi ham ixtiyoriy, lekin kamida bittasi kelishi kerak. Faqat kelgan
    rollar yangilanadi — qolganlari tegilmaydi.
    """
    role, _, _ = get_scope(get_jwt())
    if not can_manage_page_access(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    data = request.get_json() or {}
    matrix = data.get('matrix') or {}
    perm_matrix = data.get('permission_matrix') or {}
    if not isinstance(matrix, dict) or not isinstance(perm_matrix, dict):
        return jsonify({'error': "matrix lug'at bo'lishi kerak"}), 400
    if not matrix and not perm_matrix:
        return jsonify({'error': 'matrix majburiy'}), 400

    changed = []
    for target_role, page_list in matrix.items():
        if target_role not in VALID_ROLES:
            return jsonify({'error': f"Noma'lum rol: {target_role}"}), 400
        if target_role in LOCKED_ROLES:
            # Bosh Administrator o'zini qulflab qo'ymasligi uchun — jim o'tkazamiz
            continue
        if not isinstance(page_list, list):
            return jsonify({'error': f"{target_role} uchun ro'yxat kutilgan"}), 400

        wanted = {p for p in page_list if p in PAGE_KEYS}
        unknown = set(page_list) - wanted
        if unknown:
            return jsonify({'error': f"Noma'lum sahifa: {', '.join(sorted(unknown))}"}), 400

        existing = {rp.page: rp for rp in RolePage.query.filter_by(role=target_role).all()}
        for page in PAGE_KEYS:
            allow = page in wanted
            row = existing.get(page)
            if row is None:
                db.session.add(RolePage(role=target_role, page=page, allowed=allow))
            elif bool(row.allowed) != allow:
                row.allowed = allow
        changed.append(f"{target_role}=[{','.join(sorted(wanted))}]")

    if changed:
        log_audit('update', 'role_pages', entity_label='Rol ↔ sahifa matritsasi',
                  details='; '.join(changed))

    perm_changed = []
    for target_role, perm_list in perm_matrix.items():
        if target_role not in VALID_ROLES:
            return jsonify({'error': f"Noma'lum rol: {target_role}"}), 400
        if target_role in FULL_ACCESS_ROLES:
            # Bu rollarda huquqlar doim to'liq — jim o'tkazamiz
            continue
        if not isinstance(perm_list, list):
            return jsonify({'error': f"{target_role} uchun ro'yxat kutilgan"}), 400

        wanted = {p for p in perm_list if p in PERMISSION_KEYS}
        unknown = set(perm_list) - wanted
        if unknown:
            return jsonify({'error': f"Noma'lum huquq: {', '.join(sorted(unknown))}"}), 400

        existing = {rp.permission: rp
                    for rp in RolePermission.query.filter_by(role=target_role).all()}
        for perm in PERMISSION_KEYS:
            allow = perm in wanted
            row = existing.get(perm)
            if row is None:
                db.session.add(RolePermission(role=target_role, permission=perm, allowed=allow))
            elif bool(row.allowed) != allow:
                row.allowed = allow
        perm_changed.append(f"{target_role}=[{','.join(sorted(wanted))}]")

    if perm_changed:
        log_audit('update', 'role_permissions', entity_label='Rol ↔ huquq matritsasi',
                  details='; '.join(perm_changed))

    db.session.commit()

    return jsonify({
        'message': 'Saqlandi',
        'matrix': role_page_matrix(),
        'permission_matrix': role_permission_matrix(),
    })


def _auto_pages(user):
    """Interaktiv ariza toifasi (o'zida yoki xodimlarida) tufayli o'zi
    ochilgan sahifalar — matritsada belgilanmagan bo'lsa ham ochiq. Matritsa
    bularni belgisiz, "toifa orqali" yorlig'i bilan ko'rsatadi."""
    return [p for p in allowed_pages_for_user(user) if not page_granted(user, p)]


@permissions_bp.route('/page-access/users', methods=['GET'])
@jwt_required()
def page_access_users():
    """Bitta roldagi xodimlar va ularning amaldagi sahifa ruxsatlari.

    `?role=department_admin` — rol qatori ochilganda so'raladi. Bir roldagi
    xodimlarga har xil oyna kerak bo'lishi mumkin, shuning uchun har biri
    alohida sozlanadi.
    """
    role, _, _ = get_scope(get_jwt())
    if not can_manage_page_access(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    target = request.args.get('role')
    if target not in VALID_ROLES:
        return jsonify({'error': f"Noma'lum rol: {target}"}), 400

    users = (User.query
             .filter_by(role=target, is_active=True)
             .order_by(User.full_name).all())

    from_role = role_permissions(target)
    return jsonify([
        {
            'id': u.id,
            'full_name': u.full_name,
            'position': u.position or '',
            'department_name': u.managed_department.name if u.managed_department else None,
            'division_name': u.division.name if u.division else None,
            'pages': allowed_pages_for_user(u),
            'auto_pages': _auto_pages(u),
            # True — shaxsiy sozlama bor, roldagi qiymatdan ajralgan
            'has_override': user_page_override(u.id) is not None,
            'locked': u.role in LOCKED_ROLES,
            # Huquqlar: shaxsiy berilgani va rolidan kelgani alohida —
            # matritsada roldan kelgani o'chirib bo'lmaydigan qilib ko'rsatiladi
            'permissions': u.extra_permissions(),
            'role_permissions': list(from_role),
            'perm_locked': u.role in FULL_ACCESS_ROLES,
        }
        for u in users
    ])


@permissions_bp.route('/page-access/user', methods=['PUT'])
@jwt_required()
def set_user_page_access():
    """Bitta xodimga shaxsiy ruxsat berish.

    Body: {
      "user_id": 12,
      "pages": ["dashboard", "statistics"],       # ixtiyoriy
      "permissions": ["project.delete"]           # ixtiyoriy
    }

    Ikkalasi ham ixtiyoriy — yuborilmagani tegilmaydi.
    """
    role, _, _ = get_scope(get_jwt())
    if not can_manage_page_access(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    data = request.get_json() or {}
    user_id = data.get('user_id')
    page_list = data.get('pages')
    perm_list = data.get('permissions')

    if not user_id:
        return jsonify({'error': 'user_id majburiy'}), 400
    if page_list is None and perm_list is None:
        return jsonify({'error': 'pages yoki permissions majburiy'}), 400
    if page_list is not None and not isinstance(page_list, list):
        return jsonify({'error': "pages ro'yxat bo'lishi kerak"}), 400
    if perm_list is not None and not isinstance(perm_list, list):
        return jsonify({'error': "permissions ro'yxat bo'lishi kerak"}), 400

    user = User.query.get_or_404(int(user_id))
    if user.role in LOCKED_ROLES:
        return jsonify({'error': "Bosh Administrator ruxsatini o'zgartirib bo'lmaydi"}), 400

    if page_list is not None:
        wanted = {p for p in page_list if p in PAGE_KEYS}
        unknown = set(page_list) - wanted
        if unknown:
            return jsonify({'error': f"Noma'lum sahifa: {', '.join(sorted(unknown))}"}), 400

        existing = {up.page: up for up in UserPage.query.filter_by(user_id=user.id).all()}
        for page in PAGE_KEYS:
            allow = page in wanted
            row = existing.get(page)
            if row is None:
                db.session.add(UserPage(user_id=user.id, page=page, allowed=allow))
            elif bool(row.allowed) != allow:
                row.allowed = allow

        log_audit('update', 'user_pages', user.id, entity_label=user.full_name,
                  details=f"pages=[{','.join(sorted(wanted))}]")

    if perm_list is not None:
        unknown = set(perm_list) - set(PERMISSION_KEYS)
        if unknown:
            return jsonify({'error': f"Noma'lum huquq: {', '.join(sorted(unknown))}"}), 400
        granted = _set_permissions(user, perm_list)
        log_audit('update', 'user_permissions', user.id, entity_label=user.full_name,
                  details=f"huquqlar=[{','.join(sorted(granted))}]")

    db.session.commit()

    return jsonify({
        'message': 'Saqlandi',
        'user_id': user.id,
        'pages': allowed_pages_for_user(user),
        'auto_pages': _auto_pages(user),
        'has_override': user_page_override(user.id) is not None,
        'permissions': user.extra_permissions(),
        'role_permissions': role_permissions(user.role),
    })


@permissions_bp.route('/page-access/user/reset', methods=['POST'])
@jwt_required()
def reset_user_page_access():
    """Xodimning shaxsiy sozlamasini o'chirish — u yana rol qiymatiga qaytadi"""
    role, _, _ = get_scope(get_jwt())
    if not can_manage_page_access(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    data = request.get_json() or {}
    user_id = data.get('user_id')
    if not user_id:
        return jsonify({'error': 'user_id majburiy'}), 400

    user = User.query.get_or_404(int(user_id))
    UserPage.query.filter_by(user_id=user.id).delete(synchronize_session=False)
    # Shaxsiy huquqlar ham olib tashlanadi — "rolga qaytarish" degani xodimda
    # roldan tashqari hech narsa qolmasligi
    _set_permissions(user, [])
    log_audit('reset', 'user_pages', user.id, entity_label=user.full_name,
              details='rol qiymatiga qaytarildi (sahifalar va huquqlar)')
    db.session.commit()

    return jsonify({
        'message': 'Rol qiymatiga qaytarildi',
        'user_id': user.id,
        'pages': allowed_pages_for_user(user),
        'auto_pages': _auto_pages(user),
        'has_override': False,
        'permissions': user.extra_permissions(),
        'role_permissions': role_permissions(user.role),
    })


@permissions_bp.route('/page-access/reset', methods=['POST'])
@jwt_required()
def reset_page_access():
    """Matritsani standart (kodda yozilgan) holatga qaytarish.

    Body: {"role": "agent"} — faqat bitta rol, yoki bo'sh bo'lsa hammasi.
    """
    role, _, _ = get_scope(get_jwt())
    if not can_manage_page_access(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    data = request.get_json() or {}
    target = data.get('role')

    q = RolePage.query
    perm_q = RolePermission.query
    users_q = UserPage.query
    target_users = User.query.all()
    if target:
        if target not in VALID_ROLES:
            return jsonify({'error': f"Noma'lum rol: {target}"}), 400
        q = q.filter_by(role=target)
        perm_q = perm_q.filter_by(role=target)
        target_users = User.query.filter_by(role=target).all()
        target_ids = [u.id for u in target_users]
        users_q = users_q.filter(UserPage.user_id.in_(target_ids)) if target_ids else None

    q.delete(synchronize_session=False)
    perm_q.delete(synchronize_session=False)
    # Xodimlarning shaxsiy sozlamalari ham olib tashlanadi — aks holda
    # "standart holatga qaytarildi" deb yozilsayu, ular kuchda qolib ketardi
    if users_q is not None:
        users_q.delete(synchronize_session=False)
    for u in target_users:
        if u.admin_permission is not None:
            _set_permissions(u, [])
    log_audit('reset', 'role_pages',
              entity_label=target or 'barcha rollar',
              details='standart qiymatlarga qaytarildi (sahifalar va huquqlar)')
    db.session.commit()

    return jsonify({
        'message': 'Standart holatga qaytarildi',
        'matrix': role_page_matrix(),
        'permission_matrix': role_permission_matrix(),
    })


def _user_dict(u):
    dept = u.managed_department
    div = u.division
    return {
        'id': u.id,
        'full_name': u.full_name,
        'position': u.position or '',
        'department': u.department or '',
        'role': u.role,
        'role_label': ROLE_LABELS.get(u.role, u.role),
        'department_id': u.department_id,
        'department_name': dept.name if dept else None,
        'division_id': u.division_id,
        'division_name': div.name if div else None,
        'permissions': u.extra_permissions(),
        'interactive_categories': interactive_categories_for(u),
        # Sahifa matritsada ATAYIN berilgan — barcha arizalarni va
        # statistikani ko'radi (bajarish esa toifaga bog'liq)
        'interactive_view': page_granted(u, 'interactive_requests'),
        'is_active': u.is_active,
    }

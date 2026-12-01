"""
Eski kunlik qo'shimcha hisobotlar (work_logs) — faqat o'qish uchun arxiv.

Kunlik qo'shimcha hisobot yuritish tizimdan olib tashlandi: ish faqat vazifa
("Vazifa yaratish") orqali yuritiladi. Avval yozilgan hisobotlar o'chirilmagan —
har biridan vazifa yasalgan (services/work_log_migration.py) va ular "Xodim
hisobotlari" / "Hisobotlarim" sahifasida vazifa sifatida ko'rinadi.

Bu yerda yaratish, tahrirlash, o'chirish, tasdiqlash yo'q. Qolgan ikki
endpoint asl yozuvlarni (qaysi vazifaga aylanganini ham) ko'rsatadi:

  GET /api/work-logs             — mening eski hisobotlarim
  GET /api/work-logs/department  — rahbar: ko'lamidagi xodimlarning eski hisobotlari
"""
from datetime import date as _date
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from app import db
from app.models import WorkLog
from app.utils import get_scope, is_any_admin, scope_user_ids

work_logs_bp = Blueprint('work_logs', __name__)


def _parse_date(s):
    if not s:
        return None
    try:
        return _date.fromisoformat(s[:10])
    except (ValueError, TypeError):
        return None


def _apply_date_range(q):
    d_from = _parse_date(request.args.get('from'))
    d_to = _parse_date(request.args.get('to'))
    if d_from:
        q = q.filter(WorkLog.work_date >= d_from)
    if d_to:
        q = q.filter(WorkLog.work_date <= d_to)
    return q


def _payload(w):
    data = w.to_dict()
    data['migrated_task_id'] = w.migrated_task_id
    return data


@work_logs_bp.route('', methods=['GET'])
@jwt_required()
def list_mine():
    user_id = int(get_jwt_identity())
    q = _apply_date_range(WorkLog.query.filter_by(user_id=user_id))
    items = q.order_by(WorkLog.work_date.desc(), WorkLog.id.desc()).all()
    return jsonify([_payload(w) for w in items])


@work_logs_bp.route('/department', methods=['GET'])
@jwt_required()
def list_department():
    role, dept_id, div_id = get_scope(get_jwt())
    self_id = int(get_jwt_identity())
    if not is_any_admin(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    q = WorkLog.query
    ids = scope_user_ids(role, dept_id, div_id, self_id)
    if ids is not None:
        q = q.filter(WorkLog.user_id.in_(ids)) if ids else q.filter(db.false())
    uid = request.args.get('user_id', type=int)
    if uid:
        q = q.filter(WorkLog.user_id == uid)
    q = _apply_date_range(q)
    items = q.order_by(WorkLog.work_date.desc(), WorkLog.id.desc()).all()
    return jsonify([_payload(w) for w in items])

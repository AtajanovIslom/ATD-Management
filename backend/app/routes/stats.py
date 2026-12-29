from datetime import datetime, timedelta, timezone
from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from sqlalchemy.orm import selectinload
from app.models import (
    User, Task, TaskReport, Team, Project, ProjectStage, DailyReport, InteractiveRequest,
)
from app.utils import (
    get_scope, is_dept_admin_or_above, is_any_admin, scope_user_ids, bucket_counts,
)

stats_bp = Blueprint('stats', __name__)


def _strip(dt):
    if dt and dt.tzinfo:
        return dt.replace(tzinfo=None)
    return dt


def _summarize(items):
    # Bekor qilingan ishlar umuman hisobga olinmaydi — ular bajarilishi
    # kutilmagan, shuning uchun xodim KPI'sini pasaytirmasligi kerak
    items = [it for it in items if it.status != 'cancelled']
    total = len(items)
    completed = on_time = late = in_progress = 0
    for it in items:
        if it.status == 'completed':
            completed += 1
            dl = _strip(it.deadline)
            ca = _strip(it.completed_at)
            if dl and ca and ca > dl:
                late += 1
            else:
                on_time += 1
        elif it.status in ('active', 'in_progress', 'review', 'returned', 'pending'):
            in_progress += 1
    return {'total': total, 'completed': completed, 'on_time': on_time, 'late': late, 'in_progress': in_progress}


@stats_bp.route('/employees', methods=['GET'])
@jwt_required()
def employee_stats():
    role, dept_id, div_id = get_scope(get_jwt())
    if not is_dept_admin_or_above(role):
        return jsonify({'error': "Ruxsat yo'q"}), 403

    q = User.query.filter_by(is_active=True).filter(User.role.in_(['user', 'department_admin']))
    # Bo'limi orqali boshqarmaga tegishli xodimlar ham kiradi; boshqarmasi
    # biriktirilmagan rahbar butun tashkilotni ko'rmaydi
    scope = scope_user_ids(role, dept_id, div_id, int(get_jwt_identity()))
    if scope is not None:
        q = q.filter(User.id.in_(scope))
    users = q.order_by(User.full_name).all()
    tasks = Task.query.all()
    stages = ProjectStage.query.all()

    result = []
    for u in users:
        uid = u.id
        u_team_ids = {t.id for t in u.teams}

        u_tasks = []
        for t in tasks:
            a_ids = {a.id for a in t.assignees}
            if (t.assignee_id == uid) or (uid in a_ids) or \
               (not t.assignee_id and not a_ids and t.team_id in u_team_ids):
                u_tasks.append(t)

        u_stages = []
        for s in stages:
            a_ids = {a.id for a in s.assignees}
            if (s.assignee_id == uid) or (uid in a_ids) or \
               (not s.assignee_id and not a_ids and s.team_id in u_team_ids):
                u_stages.append(s)

        task_reports = TaskReport.query.filter_by(user_id=uid).count()
        project_reports = DailyReport.query.filter_by(user_id=uid).count()

        task_summary = _summarize(u_tasks)
        stage_summary = _summarize(u_stages)

        total_items = task_summary['total'] + stage_summary['total']
        total_completed = task_summary['completed'] + stage_summary['completed']
        total_on_time = task_summary['on_time'] + stage_summary['on_time']
        total_late = task_summary['late'] + stage_summary['late']
        total_in_progress = task_summary['in_progress'] + stage_summary['in_progress']

        # Samaradorlik (KPI) — jami vazifadan qanchasi bajarilgan (masalan 4 tadan 1 tasi = 25%).
        # "on-time" ko'rsatkichi alohida qoladi — bajarilganlar ichida vaqtida bajarilganlar foizi.
        kpi = round(total_completed / total_items * 100) if total_items else 0
        on_time_rate = round(total_on_time / total_completed * 100) if total_completed else 0
        completion_rate = kpi  # eski maydon nomiga moslik uchun

        work_items = []
        for t in u_tasks:
            work_items.append({
                'type': 'task',
                'type_label': 'Vazifa',
                'id': t.id,
                'name': t.name,
                'parent': None,
                'status': t.status,
                'deadline': t.deadline.isoformat() if t.deadline else None,
                'completed_at': t.completed_at.isoformat() if t.completed_at else None,
                'is_overdue': t.is_overdue,
            })
        for s in u_stages:
            work_items.append({
                'type': 'stage',
                'type_label': 'Loyiha bosqichi',
                'id': s.id,
                'name': s.name,
                'parent': s.project.name if s.project else None,
                'status': s.status,
                'deadline': s.deadline.isoformat() if s.deadline else None,
                'completed_at': s.completed_at.isoformat() if s.completed_at else None,
                'is_overdue': s.is_overdue,
            })

        result.append({
            'user_id': uid,
            'full_name': u.full_name,
            'department': u.department,
            'position': u.position or '',
            'total_items': total_items,
            'completed': total_completed,
            'on_time': total_on_time,
            'late': total_late,
            'in_progress': total_in_progress,
            'task_count': task_summary['total'],
            'stage_count': stage_summary['total'],
            'reports': task_reports + project_reports,
            'kpi': kpi,
            'completion_rate': completion_rate,
            'on_time_rate': on_time_rate,
            'work_items': work_items,
        })

    return jsonify(result)


# =========================================================================
# ASOSIY SAHIFA
# =========================================================================

HOME_MONTHS = 6          # dinamika chartidagi oylar
HOME_DUE_DAYS = 3        # "muddati yaqin" chegarasi
HOME_ATTENTION = 8       # diqqat ro'yxatidagi ishlar
HOME_WORKLOAD = 6        # bandlik chartidagi xodimlar


def _local(dt):
    """Bazadagi UTC vaqt → server mintaqasi (oy chegarasi mahalliy bo'lsin)."""
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone()


def _month_key(dt):
    local = _local(dt)
    return local.strftime('%Y-%m') if local else None


def _last_months(n):
    now = datetime.now().astimezone()
    y, m = now.year, now.month
    keys = []
    for _ in range(n):
        keys.append(f'{y}-{m:02d}')
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return keys[::-1]


def _pct(part, whole):
    return round(part / whole * 100) if whole else None


@stats_bp.route('/home', methods=['GET'])
@jwt_required()
def home_stats():
    """Asosiy sahifa ma'lumotlari — bitta so'rovda.

    Rahbar (bo'lim rahbari va yuqori): o'z ko'lamidagi loyiha va vazifalar,
    ya'ni "Loyihalar"/"Vazifalar" sahifalarida ko'rinadigan ro'yxatning o'zi.
    Oddiy xodim: faqat o'ziga tegishli ishlar ("Barcha loyihalarni ko'rish"
    huquqi bo'lsa ham).
    """
    from app.routes.projects import _scoped_projects_query, _is_stage_worker
    from app.routes.tasks import _Actor, _scoped_query, _worker_ids

    actor = _Actor()
    leader = is_any_admin(actor.role)

    tasks = _scoped_query(actor).options(
        selectinload(Task.assignees), selectinload(Task.assignee),
        selectinload(Task.team).selectinload(Team.members),
    ).all()
    projects = _scoped_projects_query(
        actor.role, actor.dept_id, actor.div_id, actor.id, own_only=not leader,
    ).options(selectinload(Project.stages)).all()

    task_counts, project_counts = bucket_counts(tasks), bucket_counts(projects)
    done = [t for t in tasks if t.status == 'completed']
    # Hali ijrochida turgan ish — tekshiruvga topshirilgani endi rahbarda
    open_tasks = [t for t in tasks if (t.status or 'active') in Task.ACTIVE_STATUSES
                  and t.status != 'review']

    now = datetime.utcnow()
    soon = now + timedelta(days=HOME_DUE_DAYS)

    def due_soon(item):
        dl = _strip(item.deadline)
        return dl is not None and now <= dl <= soon

    months = {k: {'month': k, 'created': 0, 'completed': 0} for k in _last_months(HOME_MONTHS)}
    for t in tasks:
        if t.status == 'cancelled':
            continue
        key = _month_key(t.created_at)
        if key in months:
            months[key]['created'] += 1
        if t.status == 'completed':
            key = _month_key(t.completed_at)
            if key in months:
                months[key]['completed'] += 1
    months = list(months.values())

    # Diqqat talab qiladigan ishlar: qaytarilgan (xodim uchun), kechikkan,
    # muddati yaqin
    def who(t):
        if not leader:
            return None
        if t.assignee or t.assignees:
            return ', '.join(dict.fromkeys(
                u.full_name for u in ([t.assignee] if t.assignee else []) + list(t.assignees)))
        return t.team.name if t.team else None

    attention = []
    for t in open_tasks:
        reason = ('returned' if t.status == 'returned' and not leader
                  else 'overdue' if t.is_overdue else 'soon' if due_soon(t) else None)
        if reason:
            attention.append({'type': 'task', 'id': t.id, 'name': t.name, 'reason': reason,
                              'deadline': t.deadline, 'who': who(t)})
    for p in projects:
        if (p.status or 'active') != Project.STATUS_ACTIVE:
            continue
        reason = 'overdue' if p.is_overdue else 'soon' if due_soon(p) else None
        if reason:
            attention.append({'type': 'project', 'id': p.id, 'name': p.name, 'reason': reason,
                              'deadline': p.deadline, 'who': None})
    order = {'returned': 0, 'overdue': 1, 'soon': 2}
    attention.sort(key=lambda a: (order[a['reason']], _strip(a['deadline']) or datetime.max))
    attention_total = len(attention)
    attention = [{**a, 'deadline': a['deadline'].isoformat() if a['deadline'] else None}
                 for a in attention[:HOME_ATTENTION]]

    data = {
        'leader': leader,
        'projects': project_counts,
        'tasks': task_counts,
        'due_days': HOME_DUE_DAYS,
        'due_soon': sum(1 for t in open_tasks if not t.is_overdue and due_soon(t)),
        'completed_month': months[-1]['completed'],
        'completed_prev_month': months[-2]['completed'],
        # Muddatida topshirilganlar ulushi (tugallangan vazifalar ichida)
        'on_time_rate': _pct(sum(1 for t in done if not t.is_overdue), len(done)),
        'completion_rate': _pct(task_counts['completed'], task_counts['total']),
        'months': months,
        'attention': attention,
        'attention_total': attention_total,
    }

    if leader:
        q = User.query.filter(User.is_active.is_(True), User.role.in_(['user', 'department_admin']))
        if actor.scope is not None:
            q = q.filter(User.id.in_(actor.scope))
        load = {u.id: {'user_id': u.id, 'name': u.full_name, 'active': 0, 'overdue': 0}
                for u in q.all()}
        for t in open_tasks:
            key = 'overdue' if t.is_overdue else 'active'
            for uid in _worker_ids(t):
                if uid in load:
                    load[uid][key] += 1
        rows = sorted(load.values(), key=lambda r: (-(r['active'] + r['overdue']), r['name']))
        busy = [r for r in rows if r['active'] + r['overdue']]
        data['employees'] = {'total': len(rows), 'busy': len(busy)}
        data['workload'] = busy[:HOME_WORKLOAD]
    else:
        def split(items, review_status, is_late):
            row = {'completed': 0, 'review': 0, 'active': 0, 'overdue': 0}
            for it in items:
                row['completed' if it.status == 'completed'
                    else 'review' if it.status == review_status
                    else 'overdue' if is_late(it) else 'active'] += 1
            return row

        stages = [s for p in projects
                  if (p.status or 'active') in (Project.STATUS_ACTIVE, Project.STATUS_COMPLETED)
                  for s in p.stages if _is_stage_worker(s, actor.id)]
        requests = InteractiveRequest.query.filter(
            InteractiveRequest.assigned_to == actor.id,
            InteractiveRequest.status != 'rejected').all()
        data['my_work'] = {
            'tasks': {k: task_counts[k] for k in ('completed', 'review', 'active', 'overdue')},
            'stages': split(stages, 'review', lambda s: s.is_overdue),
            # Arizada muddat yo'q — kechikkan bo'lmaydi
            'requests': split(requests, 'pending_review', lambda r: False),
        }

    return jsonify(data)

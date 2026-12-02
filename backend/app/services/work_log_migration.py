"""Eski kunlik qo'shimcha hisobotlarni (work_logs) vazifa sifatida rasmiylashtirish.

Kunlik qo'shimcha hisobot yuritish tizimdan olib tashlandi — ish faqat vazifa
orqali yuritiladi. Shu kungacha yozilgan hisobotlar yo'qolmasin: har biridan
xodimning o'zi uchun yaratgan vazifasi (Task) va uning hisoboti (TaskReport)
yasaladi, asl work_logs yozuvi o'chirilmaydi, faqat `migrated_task_id` bilan
belgilanadi. Shu belgi tufayli funksiya har restartda bezarar — bir marta
o'tkazilgan hisobot qayta yaratilmaydi (vazifa keyin o'chirilsa ham).

Holat mosligi:
  pending  → review     (rahbar tasdiqlashini kutmoqda)
  approved → completed  (completed_at = approved_at, approved_by saqlanadi)
  returned → returned   (qaytarish sababi vazifa tavsifiga yoziladi)

Muddat qo'yilmaydi: kunlik hisobot ertasi kuni tasdiqlansa "kechikkan"
bo'lib statistikani buzmasin. Boshlanish sanasi — hisobot kuni.

Eski "tekshiruvsiz" hisobotlar (accept_legacy_pending): kunlik hisobotga
rahbar tasdiqlashi 2026-12-01 kuni (commit 101be15) kiritilgan. Undan oldin
(2026-10-15 – 2026-12-01 oralig'ida "Xodim hisobotlari"da, undan ham oldin
"Kunlik hisobot" sahifasida) hisobot yozilgan zahoti qabul qilingan
hisoblanardi — holati "—", tasdiqlash tugmasi yo'q edi, bazada esa
'pending' bo'lib qolgan. Vazifaga o'tganda ular "Tekshiruvda" bo'lib
chiqdi. Shuning uchun tasdiqlash bosqichidan OLDIN yozilgan va hali
'pending' turgan hisobot tasdiqlangan deb belgilanadi: tasdiqlovchi yo'q,
vaqti — yozilgan vaqti; undan yasalgan vazifa (hali tekshiruvda bo'lsa)
tugallangan bo'ladi. 2026-12-01 dan keyin yozilganlar haqiqiy oqimda qoladi.
"""
from datetime import datetime, time, timezone

from app import db
from app.models import Task, TaskReport, WorkLog

NAME_PREFIX = 'Kunlik hisobot'
# Kunlik hisobotga tasdiqlash bosqichi kiritilgan payt (UTC; 10:10 Toshkent)
APPROVAL_FLOW_SINCE = datetime(2026, 12, 1, 5, 10)
MAX_NAME = 255
MAX_SNIPPET = 70

STATUS_MAP = {
    'approved': 'completed',
    'returned': 'returned',
    'pending': 'review',
}


def _snippet(content):
    first = (content or '').strip().splitlines()
    first = first[0].strip() if first else ''
    if len(first) > MAX_SNIPPET:
        first = first[:MAX_SNIPPET - 1].rstrip() + '…'
    return first


def task_name_for(w):
    day = w.work_date.strftime('%d.%m.%Y') if w.work_date else ''
    base = f'{NAME_PREFIX} {day}'.strip()
    snippet = _snippet(w.content)
    name = f'{base}: {snippet}' if snippet else base
    return name[:MAX_NAME]


def task_description_for(w):
    parts = []
    ref = w.ref_label() if hasattr(w, 'ref_label') else '—'
    if ref and ref != '—':
        parts.append(ref)
    parts.append((w.content or '').strip())
    if (w.status or 'pending') == 'returned' and (w.return_reason or '').strip():
        parts.append(f"Qaytarish sababi: {w.return_reason.strip()}")
    return '\n\n'.join(p for p in parts if p)


def _utc_naive(d):
    """Mahalliy kun boshi → bazadagi naive UTC (vazifalar shunday saqlanadi)."""
    if d is None:
        return None
    return datetime.combine(d, time.min).astimezone(timezone.utc).replace(tzinfo=None)


def build_task(w):
    status = STATUS_MAP.get(w.status or 'pending', 'review')
    approved = status == 'completed'
    created = w.created_at or datetime.now(timezone.utc)
    task = Task(
        name=task_name_for(w),
        description=task_description_for(w),
        status=status,
        start_date=_utc_naive(w.work_date),
        deadline=None,
        assignee_id=w.user_id,
        created_by=w.user_id,
        created_at=created,
        completed_at=w.approved_at if approved else None,
        approved_by=w.approved_by if approved else None,
    )
    report = TaskReport(user_id=w.user_id, content=(w.content or '').strip() or '—', created_at=created)
    return task, report


def _legacy_pending_query():
    """Tasdiqlash bosqichi kiritilishidan oldin yozilgan, hali 'pending'."""
    before = db.or_(
        WorkLog.created_at < APPROVAL_FLOW_SINCE,
        db.and_(WorkLog.created_at.is_(None), WorkLog.work_date < APPROVAL_FLOW_SINCE.date()),
    )
    pending = db.or_(WorkLog.status.is_(None), WorkLog.status == 'pending')
    return WorkLog.query.filter(pending, before).order_by(WorkLog.id)


def accept_legacy_pending():
    """Tekshiruvsiz davrda yozilgan hisobotlarni tasdiqlangan deb belgilaydi.
    Belgilanganlar sonini qaytaradi; 'pending' qolmagani uchun qayta ishlamaydi.

    Vazifasi faqat hali tekshiruvda bo'lsa va unda hisobotdan yasalgan
    bittagina hisobot bo'lsa tugallanadi — rahbar allaqachon qaytargan va
    xodim qayta topshirgan vazifaga tegilmaydi."""
    done = 0
    for w in _legacy_pending_query().all():
        accepted_at = w.created_at or datetime.combine(w.work_date, time.min)
        task = db.session.get(Task, w.migrated_task_id) if w.migrated_task_id else None
        if task is not None:
            if task.status == 'review' and task.approved_by is None and len(task.reports) <= 1:
                task.status = 'completed'
                task.completed_at = accepted_at
            elif task.status != 'completed':
                # Rahbar qaytargan / xodim qayta topshirgan — haqiqiy oqimda
                continue
        w.status = 'approved'
        w.approved_by = None
        w.approved_at = accepted_at
        w.return_reason = ''
        done += 1
    if done:
        db.session.commit()
    return done


def migrate_work_logs_to_tasks(batch_size=200):
    """Hali o'tkazilmagan hisobotlardan vazifa yasaydi. Yaratilganlar sonini qaytaradi."""
    total = 0
    while True:
        rows = (WorkLog.query.filter(WorkLog.migrated_task_id.is_(None))
                .order_by(WorkLog.id).limit(batch_size).all())
        if not rows:
            break
        for w in rows:
            task, report = build_task(w)
            db.session.add(task)
            db.session.flush()
            report.task_id = task.id
            db.session.add(report)
            w.migrated_task_id = task.id
        db.session.commit()
        total += len(rows)
    return total

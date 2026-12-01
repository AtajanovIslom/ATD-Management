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
"""
from datetime import datetime, time, timezone

from app import db
from app.models import Task, TaskReport, WorkLog

NAME_PREFIX = 'Kunlik hisobot'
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

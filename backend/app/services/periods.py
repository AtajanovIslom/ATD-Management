"""Sana oralig'i yordamchilari — so'rov parametrlaridan mahalliy kalendar
kunlari, ulardan bazadagi naive-UTC vaqt chegaralari.

Bazada vaqtlar UTC (tzinfo'siz) saqlanadi, foydalanuvchi esa mahalliy
(Toshkent) kunlar bo'yicha filtrlaydi; konteynerda TZ=Asia/Tashkent.
"""
from datetime import date, datetime, time, timedelta, timezone

MAX_RANGE_DAYS = 3 * 366


def parse_date(s):
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def range_from_args(args):
    """`from`/`to` parametrlaridan (d_from, d_to, xato).

    Ikkalasi ham bo'lmasa — (None, None, None): cheklov yo'q. Faqat bittasi
    kelsa ikkinchisi bugun bilan to'ldiriladi. Teskari tartib tuzatiladi.
    """
    d_from = parse_date(args.get('from'))
    d_to = parse_date(args.get('to'))
    if d_from is None and d_to is None:
        if args.get('from') or args.get('to'):
            return None, None, "Sana formati noto'g'ri (YYYY-MM-DD)"
        return None, None, None
    if d_from is None:
        d_from = d_to
    if d_to is None:
        d_to = date.today()
    if d_from > d_to:
        d_from, d_to = d_to, d_from
    if (d_to - d_from).days > MAX_RANGE_DAYS:
        return None, None, "Davr uch yildan oshmasligi kerak"
    return d_from, d_to, None


def utc_bounds(d_from, d_to):
    """Mahalliy kunlar [d_from, d_to] → naive UTC [start, end) oralig'i."""
    start = datetime.combine(d_from, time.min).astimezone(timezone.utc).replace(tzinfo=None)
    end = datetime.combine(d_to + timedelta(days=1), time.min).astimezone(timezone.utc).replace(tzinfo=None)
    return start, end


def to_local(dt):
    """Bazadagi naive UTC → mahalliy vaqt (None bo'lsa None)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone()


def fmt_local(dt, pattern='%d.%m.%Y %H:%M'):
    loc = to_local(dt)
    return loc.strftime(pattern) if loc else ''

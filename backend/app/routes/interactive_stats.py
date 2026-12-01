"""
Interaktiv arizalar — davr bo'yicha statistika va eksport.

  GET /api/interactive-requests/stats/detail?from&to
      Tanlangan davrda (ariza tushgan sana bo'yicha) to'liq statistika:
      holatlar, manba, vaqt kesimi (kun/hafta/oy), toifa va xizmat turi
      kesimi, ijrochilar kesimi, hafta kunlari.
  GET /api/interactive-requests/stats/export?from&to&format=docx|xlsx
      &sections=summary,timeline,categories,types,workers,requests&lang=uz|ru
      Tanlangan bo'limlarni jadval ko'rinishida Word yoki Excel faylga.

Ko'rinish doirasi ro'yxat bilan bir xil (`_view_filter`): rahbar o'z
ko'lamidagi, ijrochi o'z toifasidagi arizalar bo'yicha statistika oladi.
Barcha ko'rsatkichlar davrda TUSHGAN arizalar bo'yicha (created_at), vaqt
kesimida "yakunlandi" esa yakunlangan sanasi bo'yicha hisoblanadi.
"""
from collections import OrderedDict
from datetime import date as _date, datetime, timedelta
from io import BytesIO

from flask import request, jsonify, send_file
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from sqlalchemy import func

from app.models import InteractiveRequest, ServiceDepartment, User
from app.utils import get_scope
from app.services.periods import range_from_args, utc_bounds, to_local, fmt_local
from app.routes.interactive_requests import (interactive_req_bp, _view_filter,
                                             _category_arg, _category_filter)

STATUSES = ('new', 'in_progress', 'pending_review', 'completed', 'rejected')
SECTIONS = ('summary', 'timeline', 'categories', 'types', 'workers', 'requests')

TEXTS = {
    'uz': {
        'title': 'Interaktiv arizalar statistikasi',
        'period': 'Davr', 'all_time': 'Butun davr', 'generated': 'Tuzildi', 'by': 'Tuzuvchi',
        'all_categories': 'Barcha toifalar',
        'status': {'new': 'Yangi', 'in_progress': 'Ishlash jarayonida',
                   'pending_review': 'Tasdiqlash kutilmoqda', 'completed': 'Yakunlandi',
                   'rejected': 'Rad etildi'},
        'source': {'public': 'Mobil ilova', 'walkin': 'Xodim kiritgan (walk-in)'},
        'sec': {'summary': 'Umumiy ko\'rsatkichlar', 'timeline': 'Vaqt kesimida',
                'categories': 'Toifalar kesimida', 'types': 'Xizmat turlari kesimida',
                'workers': 'Ijrochilar kesimida', 'requests': 'Arizalar ro\'yxati'},
        'gran': {'day': 'Kun', 'week': 'Hafta (boshi)', 'month': 'Oy'},
        'col': {
            'indicator': 'Ko\'rsatkich', 'value': 'Qiymat', 'total': 'Jami',
            'received': 'Tushgan', 'completed': 'Yakunlangan', 'rejected': 'Rad etilgan',
            'in_progress': 'Jarayonda', 'pending_review': 'Tasdiqlashda', 'new': 'Yangi',
            'share': 'Ulush, %', 'category': 'Toifa', 'type': 'Xizmat turi',
            'worker': 'Ijrochi', 'division': 'Bo\'lim', 'returned': 'Qaytarilgan',
            'avg_hours': 'O\'rtacha bajarish, soat', 'no': '№', 'date': 'Sana',
            'tab': 'Tabel', 'full_name': 'Ism sharifi', 'position': 'Lavozim',
            'applicant_division': 'Arizachi bo\'limi', 'phone': 'Telefon',
            'types': 'Xizmat turlari', 'status': 'Holati', 'assigned_at': 'Biriktirilgan',
            'completed_at': 'Yakunlangan', 'source': 'Manba', 'result': 'Natija / izoh',
            'avg_completion': 'O\'rtacha bajarish vaqti (tushganidan yakunigacha), soat',
            'avg_work': 'O\'rtacha ish vaqti (biriktirilganidan yakunigacha), soat',
            'returned_total': 'Qaytarilgan arizalar', 'unassigned': 'Biriktirilmagan',
            'weekday': 'Hafta kuni', 'worker_count': 'Ijrochilar soni',
        },
        'weekday': ['Dushanba', 'Seshanba', 'Chorshanba', 'Payshanba', 'Juma', 'Shanba', 'Yakshanba'],
        'empty': 'Ma\'lumot yo\'q',
    },
    'ru': {
        'title': 'Статистика интерактивных заявок',
        'period': 'Период', 'all_time': 'За всё время', 'generated': 'Сформировано', 'by': 'Составил',
        'all_categories': 'Все категории',
        'status': {'new': 'Новая', 'in_progress': 'В работе',
                   'pending_review': 'Ожидает подтверждения', 'completed': 'Завершена',
                   'rejected': 'Отклонена'},
        'source': {'public': 'Мобильное приложение', 'walkin': 'Внесена сотрудником (walk-in)'},
        'sec': {'summary': 'Общие показатели', 'timeline': 'По времени',
                'categories': 'По категориям', 'types': 'По видам услуг',
                'workers': 'По исполнителям', 'requests': 'Список заявок'},
        'gran': {'day': 'День', 'week': 'Неделя (начало)', 'month': 'Месяц'},
        'col': {
            'indicator': 'Показатель', 'value': 'Значение', 'total': 'Всего',
            'received': 'Поступило', 'completed': 'Завершено', 'rejected': 'Отклонено',
            'in_progress': 'В работе', 'pending_review': 'На подтверждении', 'new': 'Новые',
            'share': 'Доля, %', 'category': 'Категория', 'type': 'Вид услуги',
            'worker': 'Исполнитель', 'division': 'Отдел', 'returned': 'Возвращено',
            'avg_hours': 'Среднее выполнение, ч', 'no': '№', 'date': 'Дата',
            'tab': 'Табель', 'full_name': 'Ф.И.О.', 'position': 'Должность',
            'applicant_division': 'Подразделение заявителя', 'phone': 'Телефон',
            'types': 'Виды услуг', 'status': 'Статус', 'assigned_at': 'Назначена',
            'completed_at': 'Завершена', 'source': 'Источник', 'result': 'Результат / комментарий',
            'avg_completion': 'Среднее время выполнения (от поступления до завершения), ч',
            'avg_work': 'Среднее рабочее время (от назначения до завершения), ч',
            'returned_total': 'Возвращённые заявки', 'unassigned': 'Не назначено',
            'weekday': 'День недели', 'worker_count': 'Исполнителей',
        },
        'weekday': ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье'],
        'empty': 'Нет данных',
    },
}


# =========================================================================
# HISOBLASH
# =========================================================================

def _scoped_query():
    role, dept_id, div_id = get_scope(get_jwt())
    user_id = int(get_jwt_identity())
    return _view_filter(InteractiveRequest.query, role, dept_id, div_id, user_id)


def _apply_range(q, d_from, d_to):
    if d_from is None:
        return q
    start, end = utc_bounds(d_from, d_to)
    return q.filter(InteractiveRequest.created_at >= start, InteractiveRequest.created_at < end)


def _granularity(d_from, d_to):
    days = (d_to - d_from).days + 1
    if days <= 62:
        return 'day'
    if days <= 400:
        return 'week'
    return 'month'


def _bucket_key(d, gran):
    if gran == 'day':
        return d
    if gran == 'week':
        return d - timedelta(days=d.weekday())
    return d.replace(day=1)


def _next_bucket(d, gran):
    if gran == 'day':
        return d + timedelta(days=1)
    if gran == 'week':
        return d + timedelta(days=7)
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def _hours(a, b):
    if a is None or b is None:
        return None
    return (b - a).total_seconds() / 3600.0


def _avg(values):
    vals = [v for v in values if v is not None and v >= 0]
    return round(sum(vals) / len(vals), 1) if vals else None


def _empty_counts():
    return {s: 0 for s in STATUSES}


def compute_stats(rows, d_from, d_to):
    """Davrdagi arizalar ro'yxatidan statistika lug'ati."""
    today = _date.today()
    if d_from is None:
        firsts = [to_local(r.created_at).date() for r in rows if r.created_at]
        eff_from = min(firsts) if firsts else today
        eff_to = today
    else:
        eff_from, eff_to = d_from, d_to
    gran = _granularity(eff_from, eff_to)

    # Vaqt kesimi — bo'sh bucket'lar ham chiqsin (chartda uzilish bo'lmasin)
    timeline = OrderedDict()
    cur = _bucket_key(eff_from, gran)
    last = _bucket_key(eff_to, gran)
    while cur <= last:
        timeline[cur] = {'received': 0, 'completed': 0, 'rejected': 0}
        cur = _next_bucket(cur, gran)

    by_status = _empty_counts()
    by_source = {'public': 0, 'walkin': 0}
    cats, types, workers = {}, {}, {}
    weekday = [0] * 7
    completion, work = [], []
    returned_total = 0
    unassigned = 0

    def bump(bucket, r):
        bucket['total'] += 1
        bucket[r.status] = bucket.get(r.status, 0) + 1

    for r in rows:
        st = r.status if r.status in STATUSES else 'new'
        by_status[st] += 1
        by_source['walkin' if r.source == 'walkin' else 'public'] += 1
        if (r.return_count or 0) > 0:
            returned_total += 1
        if r.assigned_to is None:
            unassigned += 1

        created = to_local(r.created_at)
        if created:
            weekday[created.weekday()] += 1
            k = _bucket_key(created.date(), gran)
            if k in timeline:
                timeline[k]['received'] += 1
        if st == 'completed':
            done = to_local(r.completed_at)
            if done:
                k = _bucket_key(done.date(), gran)
                if k in timeline:
                    timeline[k]['completed'] += 1
            completion.append(_hours(r.created_at, r.completed_at))
            work.append(_hours(r.assigned_at or r.created_at, r.completed_at))
        elif st == 'rejected':
            done = to_local(r.completed_at)
            if done:
                k = _bucket_key(done.date(), gran)
                if k in timeline:
                    timeline[k]['rejected'] += 1

        c = cats.setdefault(r.department_id, {
            'id': r.department_id, 'name': r.department.name if r.department else '—',
            'total': 0, 'returned': 0, 'unassigned': 0, '_hours': [], '_workers': set(),
            **_empty_counts()})
        bump(c, r)
        if (r.return_count or 0) > 0:
            c['returned'] += 1
        if r.assigned_to is None:
            c['unassigned'] += 1
        else:
            c['_workers'].add(r.assigned_to)
        if st == 'completed':
            c['_hours'].append(_hours(r.assigned_at or r.created_at, r.completed_at))

        for t in (r.types or []):
            tb = types.setdefault(t.id, {
                'id': t.id, 'name': t.name,
                'category': r.department.name if r.department else '—',
                'category_id': r.department_id,
                'total': 0, **_empty_counts()})
            bump(tb, r)

        if r.assigned_to:
            w = workers.setdefault(r.assigned_to, {
                'id': r.assigned_to,
                'name': r.assignee.full_name if r.assignee else f'#{r.assigned_to}',
                'division': (r.assignee.division.name if r.assignee and r.assignee.division else ''),
                'total': 0, 'returned': 0, '_hours': [], **_empty_counts()})
            bump(w, r)
            if (r.return_count or 0) > 0:
                w['returned'] += 1
            if st == 'completed':
                w['_hours'].append(_hours(r.assigned_at or r.created_at, r.completed_at))

    for w in workers.values():
        w['avg_hours'] = _avg(w.pop('_hours'))
    for c in cats.values():
        c['avg_hours'] = _avg(c.pop('_hours'))
        c['workers'] = len(c.pop('_workers'))

    total = len(rows)
    return {
        'period': {
            'from': d_from.isoformat() if d_from else None,
            'to': d_to.isoformat() if d_to else None,
            'effective_from': eff_from.isoformat(),
            'effective_to': eff_to.isoformat(),
            'granularity': gran,
        },
        'totals': {
            'total': total,
            'by_status': by_status,
            'by_source': by_source,
            'returned': returned_total,
            'unassigned': unassigned,
            'avg_completion_hours': _avg(completion),
            'avg_work_hours': _avg(work),
        },
        'timeline': [{'date': k.isoformat(), **v} for k, v in timeline.items()],
        'by_weekday': weekday,
        'by_category': sorted(cats.values(), key=lambda x: -x['total']),
        'by_type': sorted(types.values(), key=lambda x: (-x['total'], x['name'])),
        'by_worker': sorted(workers.values(), key=lambda x: (-x['completed'], -x['total'], x['name'])),
    }


def _load_rows(d_from, d_to, category_id=None):
    q = _apply_range(_scoped_query(), d_from, d_to)
    q = _category_filter(q, category_id)
    return q.order_by(InteractiveRequest.created_at.desc()).all()


@interactive_req_bp.route('/stats/detail', methods=['GET'])
@jwt_required()
def stats_detail():
    d_from, d_to, err = range_from_args(request.args)
    if err:
        return jsonify({'error': err}), 400
    rows = _load_rows(d_from, d_to, _category_arg(request.args))
    return jsonify(compute_stats(rows, d_from, d_to))


# =========================================================================
# EKSPORT — jadval ko'rinishida
# =========================================================================

def _period_text(d_from, d_to, tx):
    if d_from is None:
        return tx['all_time']
    if d_from == d_to:
        return d_from.strftime('%d.%m.%Y')
    return f"{d_from.strftime('%d.%m.%Y')} — {d_to.strftime('%d.%m.%Y')}"


def _pct(part, whole):
    return round(part * 100.0 / whole, 1) if whole else 0


def _status_label(tx, code):
    return tx['status'].get(code, code)


def build_tables(stats, rows, sections, tx):
    """Eksport uchun [(sarlavha, ustunlar, qatorlar)] — har bo'lim bitta jadval.
    Word va Excel bir xil jadval ma'lumotidan quriladi."""
    col = tx['col']
    tables = []
    tot = stats['totals']
    total = tot['total']

    if 'summary' in sections:
        body = [[col['total'], total, 100 if total else 0]]
        for s in STATUSES:
            body.append([_status_label(tx, s), tot['by_status'][s], _pct(tot['by_status'][s], total)])
        for src in ('public', 'walkin'):
            body.append([tx['source'][src], tot['by_source'][src], _pct(tot['by_source'][src], total)])
        body.append([col['returned_total'], tot['returned'], _pct(tot['returned'], total)])
        body.append([col['unassigned'], tot['unassigned'], _pct(tot['unassigned'], total)])
        body.append([col['avg_completion'], tot['avg_completion_hours'] if tot['avg_completion_hours'] is not None else '—', ''])
        body.append([col['avg_work'], tot['avg_work_hours'] if tot['avg_work_hours'] is not None else '—', ''])
        tables.append((tx['sec']['summary'], [col['indicator'], col['value'], col['share']], body))

    if 'timeline' in sections:
        gran = stats['period']['granularity']
        body = []
        for p in stats['timeline']:
            d = _date.fromisoformat(p['date'])
            label = d.strftime('%m.%Y') if gran == 'month' else d.strftime('%d.%m.%Y')
            body.append([label, p['received'], p['completed'], p['rejected']])
        body.append([col['total'], sum(p['received'] for p in stats['timeline']),
                     sum(p['completed'] for p in stats['timeline']),
                     sum(p['rejected'] for p in stats['timeline'])])
        tables.append((f"{tx['sec']['timeline']} ({tx['gran'][gran]})",
                       [col['date'], col['received'], col['completed'], col['rejected']], body))
        wd = [[tx['weekday'][i], n, _pct(n, total)] for i, n in enumerate(stats['by_weekday'])]
        tables.append((f"{tx['sec']['timeline']} — {col['weekday']}", [col['weekday'], col['received'], col['share']], wd))

    status_cols = [col['received'], col['completed'], col['in_progress'],
                   col['pending_review'], col['new'], col['rejected'], col['share']]

    def status_vals(b):
        return [b['total'], b['completed'], b['in_progress'], b['pending_review'],
                b['new'], b['rejected'], _pct(b['total'], total)]

    if 'categories' in sections:
        body = [[c['name'], *status_vals(c), c['returned'], c['unassigned'], c['workers'],
                 c['avg_hours'] if c['avg_hours'] is not None else '—']
                for c in stats['by_category']]
        tables.append((tx['sec']['categories'],
                       [col['category'], *status_cols, col['returned'], col['unassigned'],
                        col['worker_count'], col['avg_hours']], body))

    if 'types' in sections:
        # Toifa bo'yicha guruhlab: har toifaning turlari o'z ichida ko'p tushgani birinchi
        ordered = sorted(stats['by_type'], key=lambda t: (t['category'], -t['total'], t['name']))
        body = [[t['category'], t['name'], *status_vals(t)] for t in ordered]
        tables.append((tx['sec']['types'], [col['category'], col['type'], *status_cols], body))

    if 'workers' in sections:
        body = []
        for w in stats['by_worker']:
            body.append([w['name'], w['division'], w['total'], w['completed'], w['in_progress'],
                         w['pending_review'], w['rejected'], w['returned'],
                         w['avg_hours'] if w['avg_hours'] is not None else '—'])
        tables.append((tx['sec']['workers'],
                       [col['worker'], col['division'], col['received'], col['completed'],
                        col['in_progress'], col['pending_review'], col['rejected'],
                        col['returned'], col['avg_hours']], body))

    if 'requests' in sections:
        body = []
        for i, r in enumerate(rows, 1):
            body.append([
                i, fmt_local(r.created_at), r.tabel_num, r.full_name or '', r.position or '',
                r.division or '', r.phone_num,
                r.department.name if r.department else '',
                ', '.join(t.name for t in (r.types or [])),
                _status_label(tx, r.status),
                r.assignee.full_name if r.assignee else '',
                fmt_local(r.assigned_at), fmt_local(r.completed_at),
                tx['source'].get('walkin' if r.source == 'walkin' else 'public', ''),
                (r.result_note or r.reject_reason or r.comment or '').strip(),
            ])
        tables.append((tx['sec']['requests'],
                       [col['no'], col['date'], col['tab'], col['full_name'], col['position'],
                        col['applicant_division'], col['phone'], col['category'], col['types'],
                        col['status'], col['worker'], col['assigned_at'], col['completed_at'],
                        col['source'], col['result']], body))
    return tables


def render_xlsx(tables, meta, tx):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    head_fill = PatternFill('solid', fgColor='DDE3F0')
    used = set()
    for title, headers, body in tables:
        # Excel varaq nomi: 31 belgi, maxsus belgilar yo'q, takrorlanmasin
        name = ''.join(ch for ch in title if ch not in '[]:*?/\\')[:28] or 'Sheet'
        base, n = name, 2
        while name in used:
            name = f"{base[:25]}_{n}"
            n += 1
        used.add(name)
        ws = wb.create_sheet(name)
        ws['A1'] = meta['title']
        ws['A1'].font = Font(bold=True, size=13)
        ws['A2'] = f"{tx['period']}: {meta['period']}"
        ws['A3'] = f"{tx['by']}: {meta['by']} · {tx['generated']}: {meta['generated']}"
        ws['A4'] = title
        ws['A4'].font = Font(bold=True, size=11)
        ws.append([])
        ws.append(headers)
        hr = ws.max_row
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=hr, column=c)
            cell.font = Font(bold=True)
            cell.fill = head_fill
            cell.alignment = Alignment(wrap_text=True, vertical='center')
        if not body:
            ws.append([tx['empty']])
        for row in body:
            ws.append(row)
        ws.freeze_panes = ws.cell(row=hr + 1, column=1)
        for c, h in enumerate(headers, 1):
            longest = max([len(str(h))] + [len(str(r[c - 1])) for r in body[:300] if c - 1 < len(r)])
            ws.column_dimensions[get_column_letter(c)].width = min(max(10, longest + 2), 60)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def render_docx(tables, meta, tx):
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    for side in ('left_margin', 'right_margin', 'top_margin', 'bottom_margin'):
        setattr(section, side, Cm(1.5))
    normal = doc.styles['Normal']
    normal.font.name = 'Times New Roman'
    normal.font.size = Pt(10)

    h = doc.add_heading(meta['title'], level=1)
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for line in (f"{tx['period']}: {meta['period']}",
                 f"{tx['by']}: {meta['by']} · {tx['generated']}: {meta['generated']}"):
        p = doc.add_paragraph(line)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        p.runs[0].font.size = Pt(9)
        p.runs[0].font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    def shade(cell, hex_color):
        tc_pr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement('w:shd')
        shd.set(qn('w:val'), 'clear')
        shd.set(qn('w:color'), 'auto')
        shd.set(qn('w:fill'), hex_color)
        tc_pr.append(shd)

    def repeat_header(row):
        tr_pr = row._tr.get_or_add_trPr()
        el = OxmlElement('w:tblHeader')
        el.set(qn('w:val'), 'true')
        tr_pr.append(el)

    for title, headers, body in tables:
        doc.add_heading(title, level=2)
        if not body:
            doc.add_paragraph(tx['empty'])
            continue
        table = doc.add_table(rows=1, cols=len(headers))
        table.style = 'Table Grid'
        hdr = table.rows[0]
        repeat_header(hdr)
        small = len(headers) > 9
        for cell, text in zip(hdr.cells, headers):
            cell.text = ''
            run = cell.paragraphs[0].add_run(str(text))
            run.bold = True
            run.font.size = Pt(8 if small else 9)
            shade(cell, 'DDE3F0')
        for row in body:
            cells = table.add_row().cells
            for cell, val in zip(cells, row):
                cell.text = ''
                run = cell.paragraphs[0].add_run('' if val is None else str(val))
                run.font.size = Pt(8 if small else 9)
    buf = BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf


@interactive_req_bp.route('/stats/export', methods=['GET'])
@jwt_required()
def stats_export():
    fmt = (request.args.get('format') or 'xlsx').lower()
    if fmt not in ('xlsx', 'docx'):
        return jsonify({'error': "Format xlsx yoki docx bo'lishi kerak"}), 400
    lang = request.args.get('lang') if request.args.get('lang') in TEXTS else 'uz'
    tx = TEXTS[lang]

    d_from, d_to, err = range_from_args(request.args)
    if err:
        return jsonify({'error': err}), 400

    raw = [s.strip() for s in (request.args.get('sections') or '').split(',') if s.strip()]
    sections = [s for s in SECTIONS if s in raw] if raw else list(SECTIONS)
    if not sections:
        return jsonify({'error': "Kamida bitta bo'lim tanlanishi kerak"}), 400

    category_id = _category_arg(request.args)
    category = ServiceDepartment.query.get(category_id) if category_id else None
    rows = _load_rows(d_from, d_to, category_id)
    stats = compute_stats(rows, d_from, d_to)
    tables = build_tables(stats, rows, sections, tx)

    viewer = User.query.get(int(get_jwt_identity()))
    meta = {
        'title': tx['title'] + (f" — {category.name}" if category else ''),
        'period': _period_text(d_from, d_to, tx),
        'generated': datetime.now().strftime('%d.%m.%Y %H:%M'),
        'by': viewer.full_name if viewer else '',
    }
    if fmt == 'xlsx':
        buf = render_xlsx(tables, meta, tx)
        mimetype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    else:
        buf = render_docx(tables, meta, tx)
        mimetype = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

    if d_from is None:
        suffix = 'hammasi'
    elif d_from == d_to:
        suffix = d_from.isoformat()
    else:
        suffix = f"{d_from.isoformat()}_{d_to.isoformat()}"
    if category:
        suffix = f"toifa{category.id}_{suffix}"
    fname = f"interaktiv_arizalar_{suffix}.{fmt}"
    return send_file(buf, as_attachment=True, download_name=fname, mimetype=mimetype)

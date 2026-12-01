import { useState } from 'react'
import { TimelineChart, HBars, Donut, Legend } from '../components/Charts'

/**
 * Interaktiv arizalar — davr filtri yordamchilari, statistika paneli va
 * "Saqlash" (eksport) oynasi. Sahifaning o'zi InteractiveRequests.jsx da.
 */

export const PERIODS = ['day', 'week', 'month', 'year', 'custom', 'all']

const pad = (n) => String(n).padStart(2, '0')
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
export const todayLocal = () => iso(new Date())

/** Davr → { from, to } (mahalliy kunlar) yoki null (hammasi). */
export function periodBounds(period, anchor, range) {
  if (period === 'all') return null
  if (period === 'custom') {
    if (!range.from || !range.to) return null
    return range.from <= range.to ? { from: range.from, to: range.to } : { from: range.to, to: range.from }
  }
  const a = new Date((anchor || todayLocal()) + 'T00:00:00')
  if (period === 'day') return { from: iso(a), to: iso(a) }
  if (period === 'week') {
    const start = new Date(a); start.setDate(a.getDate() - ((a.getDay() + 6) % 7))
    const end = new Date(start); end.setDate(start.getDate() + 6)
    return { from: iso(start), to: iso(end) }
  }
  if (period === 'month') {
    return { from: iso(new Date(a.getFullYear(), a.getMonth(), 1)), to: iso(new Date(a.getFullYear(), a.getMonth() + 1, 0)) }
  }
  return { from: `${a.getFullYear()}-01-01`, to: `${a.getFullYear()}-12-31` }
}

const STATUS_COLOR = {
  new: '#3b82f6', in_progress: '#f59e0b', pending_review: '#8b5cf6',
  completed: '#10b981', rejected: '#ef4444',
}
const CAT_COLORS = ['#6366f1', '#06b6d4', '#f97316', '#ec4899', '#84cc16', '#a855f7']

function Section({ title, children, style }) {
  return (
    <div className="card" style={{ padding: 14, ...style }}>
      <div style={{ fontSize: 12, fontWeight: 700, textTransform: 'uppercase', letterSpacing: 0.5,
        color: 'var(--text-muted)', marginBottom: 10 }}>{title}</div>
      {children}
    </div>
  )
}

function Kpi({ label, value, color, hint }) {
  return (
    <div className="card" style={{ padding: '10px 14px', borderLeft: `3px solid ${color}` }} title={hint}>
      <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5 }}>{label}</div>
      <div style={{ fontSize: 20, fontWeight: 700, color, marginTop: 2 }}>{value}</div>
    </div>
  )
}

export function StatsPanel({ stats, loading, t, statusText }) {
  if (loading && !stats) {
    return <div className="card" style={{ padding: 20, color: 'var(--text-muted)' }}>{t('state.loading')}</div>
  }
  if (!stats) return null
  const { totals, timeline, by_category, by_type, by_worker, by_weekday, period } = stats
  const total = totals.total
  const pct = (n) => total ? `${Math.round((n / total) * 100)}%` : '0%'
  const gran = period.granularity
  const labelOf = (d) => {
    const [y, m, day] = d.date.split('-')
    return gran === 'month' ? `${m}.${y}` : `${day}.${m}`
  }
  const statusParts = (b) => [
    { value: b.completed, color: STATUS_COLOR.completed, label: statusText('completed') },
    { value: b.in_progress, color: STATUS_COLOR.in_progress, label: statusText('in_progress') },
    { value: b.pending_review, color: STATUS_COLOR.pending_review, label: statusText('pending_review') },
    { value: b.new, color: STATUS_COLOR.new, label: statusText('new') },
    { value: b.rejected, color: STATUS_COLOR.rejected, label: statusText('rejected') },
  ]
  const legend = ['completed', 'in_progress', 'pending_review', 'new', 'rejected']
    .map(k => ({ color: STATUS_COLOR[k], label: statusText(k) }))
  const weekdays = t('ir.weekday.short').split(',')
  const wmax = Math.max(1, ...by_weekday)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginBottom: 12, opacity: loading ? 0.6 : 1 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 10 }}>
        <Kpi label={t('ir.stats.kpi.total')} value={total} color="#6366f1" />
        <Kpi label={t('ir.stats.kpi.completedShare')} value={`${totals.by_status.completed} · ${pct(totals.by_status.completed)}`} color="#10b981" />
        <Kpi label={t('ir.stats.kpi.avgHours')} color="#06b6d4"
          value={totals.avg_work_hours != null ? totals.avg_work_hours : '—'} hint={t('ir.stats.kpi.avgHours.hint')} />
        <Kpi label={t('ir.stats.kpi.returned')} value={totals.returned} color="#f59e0b" />
        <Kpi label={t('ir.stats.kpi.unassigned')} value={totals.unassigned} color="#ef4444" />
      </div>

      <Section title={`${t('ir.stats.timeline')} · ${t(`ir.stats.gran.${gran}`)}`}>
        <TimelineChart data={timeline} labelOf={labelOf} series={[
          { key: 'received', label: t('ir.stats.received'), color: '#6366f1' },
          { key: 'completed', label: t('ir.stats.completed'), color: '#10b981' },
          { key: 'rejected', label: t('ir.stats.rejected'), color: '#ef4444' },
        ]} />
      </Section>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 12 }}>
        <Section title={t('ir.stats.byStatus')}>
          <Donut centerLabel={t('ir.stats.kpi.total')} parts={legend.map((l, i) => ({
            ...l, value: totals.by_status[['completed', 'in_progress', 'pending_review', 'new', 'rejected'][i]],
          }))} />
        </Section>
        <Section title={t('ir.stats.bySource')}>
          <Donut centerLabel={t('ir.stats.kpi.total')} parts={[
            { label: t('ir.stats.source.public'), value: totals.by_source.public, color: '#6366f1' },
            { label: t('ir.stats.source.walkin'), value: totals.by_source.walkin, color: '#f97316' },
          ]} />
        </Section>
        <Section title={t('ir.stats.byCategory')}>
          <Donut centerLabel={t('ir.stats.kpi.total')} parts={by_category.map((c, i) => ({
            label: c.name, value: c.total, color: CAT_COLORS[i % CAT_COLORS.length],
          }))} />
        </Section>
      </div>

      {/* Har bir toifa alohida: holatlar, ijrochilar soni, o'rtacha vaqt va
          shu toifaning xizmat turlari — "Создание учётных записей" ham o'z
          turlari (1С, EDO IJRO, Почта...) bilan ko'rinadi */}
      {by_category.map((c, i) => {
        const color = CAT_COLORS[i % CAT_COLORS.length]
        const types = by_type.filter(ty => ty.category_id === c.id)
        const done = c.total ? Math.round((c.completed / c.total) * 100) : 0
        return (
          <Section key={c.id} title={`📥 ${c.name}`} style={{ borderLeft: `3px solid ${color}` }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 18px', fontSize: 12, marginBottom: 10 }}>
              <span><strong style={{ fontSize: 16 }}>{c.total}</strong> {t('ir.stats.cat.requests')}</span>
              <span style={{ color: STATUS_COLOR.completed }}>{t('ir.stats.completed')}: <strong>{c.completed}</strong> · {done}%</span>
              <span style={{ color: STATUS_COLOR.in_progress }}>{t('ir.stats.th.inProgress')}: <strong>{c.in_progress}</strong></span>
              <span style={{ color: STATUS_COLOR.pending_review }}>{t('ir.stats.th.pending')}: <strong>{c.pending_review}</strong></span>
              <span style={{ color: STATUS_COLOR.rejected }}>{t('ir.stats.rejected')}: <strong>{c.rejected}</strong></span>
              <span>{t('ir.stats.kpi.unassigned')}: <strong>{c.unassigned}</strong></span>
              <span>{t('ir.stats.cat.workers')}: <strong>{c.workers}</strong></span>
              <span>{t('ir.stats.th.avgHours')}: <strong>{c.avg_hours != null ? c.avg_hours : '—'}</strong></span>
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>{t('ir.stats.byType')}</div>
            <HBars emptyText={t('ir.stats.empty')} rows={types.map(ty => ({
              key: ty.id, label: ty.name, total: ty.total, parts: statusParts(ty),
            }))} />
            <Legend items={legend} />
          </Section>
        )
      })}

      <Section title={t('ir.stats.byWorker')}>
        {by_worker.length === 0 ? (
          <div style={{ color: 'var(--text-muted)', fontSize: 12 }}>{t('ir.stats.empty')}</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t('ir.stats.th.worker')}</th>
                  <th>{t('ir.stats.th.received')}</th>
                  <th style={{ minWidth: 180 }}>{t('ir.stats.th.completed')}</th>
                  <th>{t('ir.stats.th.inProgress')}</th>
                  <th>{t('ir.stats.th.pending')}</th>
                  <th>{t('ir.stats.th.rejected')}</th>
                  <th>{t('ir.stats.th.returned')}</th>
                  <th>{t('ir.stats.th.avgHours')}</th>
                </tr>
              </thead>
              <tbody>
                {by_worker.map(w => {
                  const wm = Math.max(1, ...by_worker.map(x => x.total))
                  return (
                    <tr key={w.id}>
                      <td>
                        <div style={{ fontWeight: 600, fontSize: 12 }}>{w.name}</div>
                        {w.division && <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>{w.division}</div>}
                      </td>
                      <td style={{ fontWeight: 600 }}>{w.total}</td>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                          <div style={{ flex: 1, height: 10, background: 'var(--bg-input)', borderRadius: 3, overflow: 'hidden' }}>
                            <div style={{ width: `${(w.completed / wm) * 100}%`, height: '100%', background: STATUS_COLOR.completed }} />
                          </div>
                          <span style={{ fontSize: 12, fontWeight: 600, color: STATUS_COLOR.completed, minWidth: 54, textAlign: 'right' }}>
                            {w.completed} · {w.total ? Math.round((w.completed / w.total) * 100) : 0}%
                          </span>
                        </div>
                      </td>
                      <td style={{ color: STATUS_COLOR.in_progress }}>{w.in_progress}</td>
                      <td style={{ color: STATUS_COLOR.pending_review }}>{w.pending_review}</td>
                      <td style={{ color: STATUS_COLOR.rejected }}>{w.rejected}</td>
                      <td>{w.returned}</td>
                      <td>{w.avg_hours != null ? w.avg_hours : '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section title={t('ir.stats.byWeekday')}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 8, alignItems: 'end', height: 120 }}>
          {by_weekday.map((n, i) => (
            <div key={i} style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'flex-end', height: '100%' }}>
              <div style={{ fontSize: 11, fontWeight: 600, marginBottom: 3 }}>{n}</div>
              <div style={{ width: '60%', height: `${(n / wmax) * 80}%`, minHeight: n ? 3 : 0, background: '#6366f1', borderRadius: '3px 3px 0 0' }} />
              <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>{weekdays[i] || i}</div>
            </div>
          ))}
        </div>
      </Section>
    </div>
  )
}

export const EXPORT_SECTIONS = ['summary', 'timeline', 'categories', 'types', 'workers', 'requests']

export function ExportModal({ open, onClose, onDownload, downloading, t }) {
  const [format, setFormat] = useState('xlsx')
  const [sections, setSections] = useState(() => new Set(EXPORT_SECTIONS))
  if (!open) return null
  const toggle = (k) => setSections(prev => {
    const n = new Set(prev)
    if (n.has(k)) n.delete(k); else n.add(k)
    return n
  })
  const submit = () => {
    if (sections.size === 0) { alert(t('ir.export.needSection')); return }
    onDownload(format, EXPORT_SECTIONS.filter(s => sections.has(s)))
  }
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 480 }}>
        <h3 style={{ marginTop: 0 }}>💾 {t('ir.export.title')}</h3>

        <div className="form-group">
          <label>{t('ir.export.format')}</label>
          <div style={{ display: 'flex', gap: 8 }}>
            {['xlsx', 'docx'].map(f => (
              <button key={f} type="button"
                className={'btn ' + (format === f ? 'btn-primary' : 'btn-outline')}
                onClick={() => setFormat(f)}>
                {t(`ir.export.${f}`)}
              </button>
            ))}
          </div>
        </div>

        <div className="form-group">
          <label>{t('ir.export.sections')}</label>
          <p style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 8 }}>{t('ir.export.sections.hint')}</p>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {EXPORT_SECTIONS.map(s => (
              <label key={s} className={'role-option' + (sections.has(s) ? ' role-option--on' : '')}
                style={{ display: 'flex', gap: 10, alignItems: 'center', cursor: 'pointer' }}>
                <input type="checkbox" checked={sections.has(s)} onChange={() => toggle(s)} />
                <div>
                  <div className="role-option__title">{t(`ir.export.sec.${s}`)}</div>
                  <div className="role-option__desc">{t(`ir.export.sec.${s}.hint`)}</div>
                </div>
              </label>
            ))}
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
          <button className="btn btn-outline" onClick={onClose}>{t('btn.cancel')}</button>
          <button className="btn btn-primary" disabled={!!downloading} onClick={submit}>
            {downloading ? t('ir.export.downloading') : t('ir.export.download')}
          </button>
        </div>
      </div>
    </div>
  )
}

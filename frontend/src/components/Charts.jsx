/**
 * Kutubxonasiz engil chartlar (SVG / div) — mavzu ranglari CSS
 * o'zgaruvchilaridan, shuning uchun qorong'u va yorug' rejimda bir xil o'qiladi.
 *
 *   TimelineChart — vaqt kesimida guruhlangan ustunlar (bir nechta seriya)
 *   HBars         — gorizontal (qatlamli) chiziqlar: toifa / tur / xodim
 *   Donut         — ulushlar (holatlar, manbalar)
 */

const W = 800
const H = 240
const PAD = { top: 14, right: 12, bottom: 34, left: 40 }

function niceMax(v) {
  if (v <= 5) return 5
  const p = Math.pow(10, Math.floor(Math.log10(v)))
  const n = v / p
  const m = n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10
  return m * p
}

export function TimelineChart({ data, series, labelOf }) {
  if (!data || data.length === 0) return null
  const max = niceMax(Math.max(1, ...data.flatMap(d => series.map(s => d[s.key] || 0))))
  const innerW = W - PAD.left - PAD.right
  const innerH = H - PAD.top - PAD.bottom
  const slot = innerW / data.length
  const gap = Math.min(6, slot * 0.2)
  const barW = Math.max(1, (slot - gap) / series.length)
  const ticks = 4
  // X yozuvlari: ko'p bucket bo'lsa siyraklashtiramiz
  const every = Math.ceil(data.length / 12)
  const fs = data.length > 40 ? 9 : 10

  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: 'block', overflow: 'visible' }}>
      {Array.from({ length: ticks + 1 }, (_, i) => {
        const y = PAD.top + innerH - (innerH * i) / ticks
        const v = Math.round((max * i) / ticks)
        return (
          <g key={i}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y} y2={y}
              stroke="var(--border)" strokeDasharray={i === 0 ? '' : '3 3'} />
            <text x={PAD.left - 6} y={y + 3} fontSize="10" textAnchor="end" fill="var(--text-muted)">{v}</text>
          </g>
        )
      })}
      {data.map((d, i) => {
        const x0 = PAD.left + i * slot + gap / 2
        return (
          <g key={d.date || i}>
            {series.map((s, j) => {
              const v = d[s.key] || 0
              const h = (innerH * v) / max
              return (
                <rect key={s.key} x={x0 + j * barW} y={PAD.top + innerH - h}
                  width={barW} height={h} fill={s.color} rx={barW > 4 ? 2 : 0}>
                  <title>{`${labelOf(d)} — ${s.label}: ${v}`}</title>
                </rect>
              )
            })}
            {i % every === 0 && (
              <text x={x0 + (slot - gap) / 2} y={H - PAD.bottom + 14} fontSize={fs}
                textAnchor="middle" fill="var(--text-muted)">{labelOf(d)}</text>
            )}
          </g>
        )
      })}
      {series.map((s, j) => (
        <g key={s.key} transform={`translate(${PAD.left + j * 130}, ${H - 6})`}>
          <rect width="10" height="10" fill={s.color} rx="2" />
          <text x="14" y="9" fontSize="10" fill="var(--text-secondary)">{s.label}</text>
        </g>
      ))}
    </svg>
  )
}

/**
 * rows: [{ label, sub?, total, parts: [{ value, color, label }] }]
 * Barcha qatorlar bitta maksimumga nisbatan chiziladi. `gap` — bo'laklar orasi (px).
 */
export function HBars({ rows, max, emptyText, gap = 0 }) {
  if (!rows || rows.length === 0) {
    return <div style={{ color: 'var(--text-muted)', fontSize: 12, padding: 8 }}>{emptyText}</div>
  }
  const m = Math.max(1, max ?? Math.max(...rows.map(r => r.total)))
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
      {rows.map((r, i) => (
        <div key={r.key ?? i} style={{ display: 'grid', gridTemplateColumns: 'minmax(120px, 34%) 1fr 44px', gap: 8, alignItems: 'center' }}>
          <div style={{ fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.label}>
            {r.label}
            {r.sub && <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>{r.sub}</div>}
          </div>
          <div style={{ display: 'flex', gap, height: 14, background: 'var(--bg-input)', borderRadius: 3, overflow: 'hidden' }}>
            {r.parts.filter(p => p.value > 0).map((p, j) => (
              <div key={j} title={`${p.label}: ${p.value}`}
                style={{ width: `${(p.value / m) * 100}%`, background: p.color, minWidth: 2 }} />
            ))}
          </div>
          <div style={{ fontSize: 12, fontWeight: 600, textAlign: 'right' }}>{r.total}</div>
        </div>
      ))}
    </div>
  )
}

export function Legend({ items }) {
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 12px', fontSize: 11, color: 'var(--text-secondary)', marginTop: 8 }}>
      {items.map((it, i) => (
        <span key={i} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <span style={{ width: 10, height: 10, borderRadius: 2, background: it.color, display: 'inline-block' }} />
          {it.label}{it.value != null && <strong style={{ marginLeft: 2 }}>{it.value}</strong>}
        </span>
      ))}
    </div>
  )
}

export function Donut({ parts, size = 150, centerLabel }) {
  const total = parts.reduce((s, p) => s + (p.value || 0), 0)
  const r = 42
  const c = 2 * Math.PI * r
  let offset = 0
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
      <svg viewBox="0 0 120 120" width={size} height={size} style={{ flexShrink: 0 }}>
        <circle cx="60" cy="60" r={r} fill="none" stroke="var(--bg-input)" strokeWidth="16" />
        {total > 0 && parts.filter(p => p.value > 0).map((p, i) => {
          const len = (p.value / total) * c
          const el = (
            <circle key={i} cx="60" cy="60" r={r} fill="none" stroke={p.color} strokeWidth="16"
              strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-offset}
              transform="rotate(-90 60 60)">
              <title>{`${p.label}: ${p.value} (${Math.round((p.value / total) * 100)}%)`}</title>
            </circle>
          )
          offset += len
          return el
        })}
        <text x="60" y="57" textAnchor="middle" fontSize="20" fontWeight="700" fill="var(--text-primary)">{total}</text>
        {centerLabel && <text x="60" y="72" textAnchor="middle" fontSize="9" fill="var(--text-muted)">{centerLabel}</text>}
      </svg>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12 }}>
        {parts.map((p, i) => (
          <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <span style={{ width: 10, height: 10, borderRadius: 2, background: p.color, display: 'inline-block' }} />
            <span style={{ color: 'var(--text-secondary)' }}>{p.label}</span>
            <strong>{p.value}</strong>
            <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>
              {total ? `${Math.round((p.value / total) * 100)}%` : ''}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

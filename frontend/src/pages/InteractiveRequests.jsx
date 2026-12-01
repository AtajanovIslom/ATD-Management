import { useCallback, useEffect, useMemo, useState } from 'react'
import api from '../api/axios'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import { StatsPanel, ExportModal, PERIODS, periodBounds, todayLocal } from './InteractiveStats'

/**
 * Interaktiv arizalar boshqaruv sahifasi.
 *
 * Ariza oqimi:
 *   new → in_progress → pending_review → completed
 *                  ↑          │
 *                  └── return ┘
 *   * → rejected  (istalgan paytda)
 */

// Matnlari `ir.status.*` kalitlaridan olinadi
const STATUS = {
  new:            { color: '#3b82f6', bg: 'rgba(59,130,246,0.15)', icon: '🆕' },
  in_progress:    { color: '#f59e0b', bg: 'rgba(245,158,11,0.15)', icon: '⚙️' },
  pending_review: { color: '#8b5cf6', bg: 'rgba(139,92,246,0.15)', icon: '⏳' },
  completed:      { color: '#10b981', bg: 'rgba(16,185,129,0.15)', icon: '✅' },
  rejected:       { color: '#ef4444', bg: 'rgba(239,68,68,0.15)',  icon: '❌' },
}

// Ariza statusi matni — tarjima topilmasa kodning o'zi ko'rsatiladi
const statusText = (t, code) => {
  const key = `ir.status.${code}`
  return t(key) === key ? code : t(key)
}

export default function InteractiveRequests() {
  const { user, isAnyAdmin, isAdmin } = useAuth()
  const { t, formatDateTime, lang } = useI18n()
  const fmt = (iso) => formatDateTime(iso) || '—'

  const [items, setItems] = useState([])
  const [summary, setSummary] = useState({ total: 0, by_status: {} })
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState('')
  const [selected, setSelected] = useState(null)
  const [workers, setWorkers] = useState([])
  // Xodim ishlaydigan toifalar — "Ariza yaratish" faqat telefon orqali
  // qabul qilinadigan toifalarda (allow_walkin) chiqadi
  const [myCats, setMyCats] = useState([])
  const walkinCats = myCats.filter(c => c.allow_walkin !== false)

  const [modal, setModal] = useState(null) // { type, req }
  const [modalData, setModalData] = useState({})
  const [busy, setBusy] = useState(false)

  const [walkinOpen, setWalkinOpen] = useState(false)
  const [editReq, setEditReq] = useState(null)

  // Davr filtri (ariza tushgan sana bo'yicha) — ro'yxat, kartalar va statistika
  // shu davrga qaraydi. Tanlov brauzerda eslab qolinadi.
  const savedFilter = (() => {
    try { return JSON.parse(localStorage.getItem('interactive_filter') || '{}') } catch { return {} }
  })()
  const [period, setPeriod] = useState(PERIODS.includes(savedFilter.period) ? savedFilter.period : 'month')
  const [anchor, setAnchor] = useState(todayLocal())
  const [range, setRange] = useState({ from: todayLocal().slice(0, 8) + '01', to: todayLocal() })
  const bounds = useMemo(() => periodBounds(period, anchor, range), [period, anchor, range])
  const rangeQuery = bounds ? `from=${bounds.from}&to=${bounds.to}` : ''
  // Toifa filtri ("Заявка для ДИТ" / "Создание учётных записей" / hammasi) —
  // ro'yxat, kartalar, statistika va eksport shu toifaga qaraydi
  const [category, setCategory] = useState(savedFilter.category ? String(savedFilter.category) : '')
  const scopeQuery = [rangeQuery, category ? `category=${category}` : ''].filter(Boolean).join('&')
  useEffect(() => {
    try { localStorage.setItem('interactive_filter', JSON.stringify({ period, category })) } catch { /* xotira yopiq */ }
  }, [period, category])

  const [statsOpen, setStatsOpen] = useState(false)
  const [stats, setStats] = useState(null)
  const [statsLoading, setStatsLoading] = useState(false)
  const [exportOpen, setExportOpen] = useState(false)
  const [downloading, setDownloading] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const qs = [filter ? `status=${filter}` : '', scopeQuery].filter(Boolean).join('&')
      const params = qs ? '?' + qs : ''
      // Ketma-ket: ro'yxat so'rovi navbatdagi arizalarni yagona ijrochiga
      // o'tkazadi, statistika shundan keyingi holatni ko'rsatsin
      const rRes = await api.get('/interactive-requests' + params)
      const sRes = await api.get('/interactive-requests/stats/summary' + (scopeQuery ? '?' + scopeQuery : ''))
      setItems(rRes.data)
      setSummary(sRes.data)
    } finally {
      setLoading(false)
    }
  }, [filter, scopeQuery])

  useEffect(() => { load() }, [load])

  // Batafsil statistika — panel ochiq bo'lsa, davr o'zgarganda qayta
  useEffect(() => {
    if (!statsOpen) return
    let alive = true
    setStatsLoading(true)
    api.get('/interactive-requests/stats/detail' + (scopeQuery ? '?' + scopeQuery : ''))
      .then(r => { if (alive) setStats(r.data) })
      .catch(() => { if (alive) setStats(null) })
      .finally(() => { if (alive) setStatsLoading(false) })
    return () => { alive = false }
  }, [statsOpen, scopeQuery])

  // Tanlangan toifa ko'rinish doirasidan chiqib ketsa (rol o'zgargan) — hammasi
  const categories = summary.categories || []
  useEffect(() => {
    if (category && categories.length && !categories.some(c => String(c.id) === category)) setCategory('')
  }, [category, categories])

  // Statistikani jadval ko'rinishida saqlash (Excel / Word), tanlangan bo'limlar bilan
  const download = async (format, sections) => {
    setExportOpen(false)
    setDownloading(format)
    try {
      const p = new URLSearchParams({ format, lang, sections: sections.join(',') })
      if (bounds) { p.set('from', bounds.from); p.set('to', bounds.to) }
      if (category) p.set('category', category)
      const res = await api.get('/interactive-requests/stats/export?' + p.toString(), { responseType: 'blob' })
      const disposition = res.headers['content-disposition'] || ''
      const match = disposition.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i)
      const name = match ? decodeURIComponent(match[1]) : `interaktiv_arizalar.${format}`
      const url = URL.createObjectURL(res.data)
      const a = document.createElement('a')
      a.href = url
      a.download = name
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (err) {
      let msg = t('ir.export.error')
      try {
        const text = await err.response?.data?.text?.()
        msg = JSON.parse(text).error || msg
      } catch { /* matn JSON emas */ }
      alert(msg)
    } finally {
      setDownloading('')
    }
  }

  useEffect(() => {
    api.get('/interactive-requests/my-categories').then(r => setMyCats(r.data)).catch(() => setMyCats([]))
  }, [])

  // Yuklash oynasi ochilganda — shu ariza toifasidagi va ko'lamdagi xodimlar
  // (bo'lim rahbari — o'z bo'limi, xodim — hamkasblari; backend aniqlaydi)
  const openAction = (type, req) => {
    setModal({ type, req }); setModalData({})
    if (type === 'assign') {
      setWorkers([])
      api.get('/interactive-requests/assignable-workers', { params: { request_id: req.id } })
        .then(r => setWorkers(r.data)).catch(() => setWorkers([]))
    }
  }

  const openReq = async (r) => {
    try {
      const res = await api.get(`/interactive-requests/${r.id}`)
      setSelected(res.data)
    } catch (err) {
      alert(err.response?.data?.error || t('state.error'))
    }
  }

  const submitModal = async () => {
    if (!modal) return
    setBusy(true)
    try {
      const { type, req } = modal
      if (type === 'assign') {
        if (!modalData.user_id) { alert(t('ir.err.pickWorker')); setBusy(false); return }
        await api.post(`/interactive-requests/${req.id}/assign`, { user_id: modalData.user_id })
      } else if (type === 'submit_review') {
        await api.post(`/interactive-requests/${req.id}/submit-review`, { result_note: modalData.result_note || '' })
      } else if (type === 'return') {
        if (!modalData.return_reason?.trim()) { alert(t('ir.err.needReason')); setBusy(false); return }
        await api.post(`/interactive-requests/${req.id}/return`, { return_reason: modalData.return_reason })
      } else if (type === 'reject') {
        if (!modalData.reject_reason?.trim()) { alert(t('ir.err.needReason')); setBusy(false); return }
        await api.post(`/interactive-requests/${req.id}/reject`, { reject_reason: modalData.reject_reason })
      } else if (type === 'approve') {
        await api.post(`/interactive-requests/${req.id}/approve`)
      }
      setModal(null); setModalData({})
      await load()
      if (selected?.id === req.id) openReq(selected)
    } catch (err) {
      alert(err.response?.data?.error || t('state.error'))
    } finally {
      setBusy(false)
    }
  }

  const isMine = (r) => r.assigned_to === user?.id
  // Sahifa ruxsati bor rahbar barcha arizalarni ko'radi, lekin amal faqat
  // o'z ish doirasidagi (toifa/ko'lam) arizada — backend `can_act` beradi
  const canAct = (r) => r.can_act !== false
  // Navbatdagi ariza — hali hech kimga biriktirilmagan, kim birinchi olsa
  const isQueued = (r) => r.status === 'new' && !r.assigned_to && canAct(r)

  // "Qabul qilish" — arizani bajarishni o'ziga olish
  const acceptReq = async (req) => {
    setBusy(true)
    try {
      await api.post(`/interactive-requests/${req.id}/assign`, { user_id: user.id })
      await load()
      if (selected?.id === req.id) openReq(req)
    } catch (err) {
      alert(err.response?.data?.error || t('state.error'))
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (req) => {
    if (!window.confirm(t('ir.delete.confirm', { id: req.id }))) return
    try {
      await api.delete(`/interactive-requests/${req.id}`)
      if (selected?.id === req.id) setSelected(null)
      await load()
    } catch (err) {
      alert(err.response?.data?.error || t('state.error'))
    }
  }

  if (loading) return <div className="loading">{t('state.loading')}</div>

  return (
    <div>
      <div className="page-header">
        <h1 style={{ margin: 0 }}>📥 {t('ir.title')}</h1>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button className={'btn ' + (statsOpen ? 'btn-primary' : 'btn-outline')}
            onClick={() => setStatsOpen(o => !o)}>
            📊 {statsOpen ? t('ir.stats.hide') : t('ir.stats')}
          </button>
          <button className="btn btn-outline" disabled={!!downloading} onClick={() => setExportOpen(true)}>
            {downloading ? t('ir.export.downloading') : `💾 ${t('ir.export')}`}
          </button>
          {walkinCats.length > 0 && (
            <button className="btn btn-primary" onClick={() => setWalkinOpen(true)}>
              {t('ir.create')}
            </button>
          )}
        </div>
      </div>

      {/* Davr filtri: kun / hafta / oy / yil / oraliq / hammasi */}
      <div className="card" style={{ padding: 12, marginBottom: 12 }}>
        <div style={{ display: 'flex', gap: 12, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div className="status-tabs" style={{ marginBottom: 0 }}>
            {PERIODS.map(p => (
              <button key={p} type="button"
                className={'status-tab' + (period === p ? ' status-tab-active' : '')}
                onClick={() => setPeriod(p)}>
                {t(`ir.period.${p}`)}
              </button>
            ))}
          </div>
          {period === 'custom' && (
            <>
              <div>
                <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>{t('ir.from')}</label>
                <input type="date" className="form-input" value={range.from}
                  onChange={e => setRange(r => ({ ...r, from: e.target.value }))} />
              </div>
              <div>
                <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>{t('ir.to')}</label>
                <input type="date" className="form-input" value={range.to}
                  onChange={e => setRange(r => ({ ...r, to: e.target.value }))} />
              </div>
            </>
          )}
          {['day', 'week', 'month', 'year'].includes(period) && (
            <div>
              <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>{t(`ir.anchor.${period}`)}</label>
              <input type="date" className="form-input" value={anchor}
                onChange={e => setAnchor(e.target.value || todayLocal())} />
            </div>
          )}
          {bounds && (
            <span className="badge badge-on_hold" style={{ marginBottom: 6 }}>
              📅 {bounds.from === bounds.to ? bounds.from : `${bounds.from} — ${bounds.to}`}
            </span>
          )}
        </div>
        {/* Toifa filtri — bir nechta toifa ko'rinadigan bo'lsa */}
        {categories.length > 1 && (
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginTop: 10 }}>
            <span style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5 }}>
              {t('ir.category')}
            </span>
            <div className="status-tabs" style={{ marginBottom: 0 }}>
              <button type="button"
                className={'status-tab' + (!category ? ' status-tab-active' : '')}
                onClick={() => setCategory('')}>
                {t('ir.category.all')}
              </button>
              {categories.map(c => (
                <button key={c.id} type="button"
                  className={'status-tab' + (category === String(c.id) ? ' status-tab-active' : '')}
                  onClick={() => setCategory(String(c.id))}>
                  📥 {c.name}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Statistika kartalari */}
      <div style={{
        display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
        gap: 10, marginBottom: 12,
      }}>
        <StatCard label={t('ir.stat.total')} value={summary.total} color="#6366f1"
          onClick={() => setFilter('')} active={!filter} />
        {Object.entries(STATUS).map(([k, s]) => (
          <StatCard key={k}
            label={statusText(t, k)} value={summary.by_status[k] || 0} color={s.color}
            onClick={() => setFilter(filter === k ? '' : k)} active={filter === k}
          />
        ))}
      </div>

      {statsOpen && (
        <StatsPanel stats={stats} loading={statsLoading} t={t} statusText={(k) => statusText(t, k)} />
      )}

      <ExportModal open={exportOpen} onClose={() => setExportOpen(false)}
        onDownload={download} downloading={downloading} t={t} />

      <div style={{ display: 'grid', gridTemplateColumns: selected ? '1fr 1fr' : '1fr', gap: 12 }}>
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t('ir.th.date')}</th>
                  <th>{t('ir.th.tab')}</th>
                  <th>{t('ir.th.phone')}</th>
                  <th>{t('ir.th.serviceTypes')}</th>
                  <th>{t('field.status')}</th>
                  <th>{t('ir.th.executor')}</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {items.length === 0 ? (
                  <tr><td colSpan={7} style={{ textAlign: 'center', padding: 30, color: 'var(--text-muted)' }}>
                    {t('ir.empty')}
                  </td></tr>
                ) : items.map(r => (
                  <tr key={r.id}
                    onClick={() => openReq(r)}
                    style={{
                      cursor: 'pointer',
                      background: selected?.id === r.id ? 'rgba(99,102,241,0.05)' : (isMine(r) ? 'rgba(16,185,129,0.03)' : undefined),
                    }}
                  >
                    <td style={{ fontSize: 12, whiteSpace: 'nowrap' }}>{fmt(r.created_at)}</td>
                    <td>
                      <strong>{r.tabel_num}</strong>
                      {r.full_name && (
                        <div style={{ fontSize: 11, fontWeight: 500, marginTop: 1 }}>{r.full_name}</div>
                      )}
                      {r.position && (
                        <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>{r.position}</div>
                      )}
                      {r.source === 'walkin' && (
                        <div style={{ fontSize: 10, color: '#f59e0b', fontWeight: 600, marginTop: 2 }}>WALK-IN</div>
                      )}
                    </td>
                    <td style={{ fontSize: 12 }}>
                      {r.phone_num}
                      {r.division && (
                        <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>{r.division}</div>
                      )}
                    </td>
                    <td>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                        {(r.types || []).map(type => (
                          <span key={type.id} style={{
                            fontSize: 11, padding: '1px 6px', borderRadius: 3,
                            background: 'rgba(99,102,241,0.1)', color: '#6366f1',
                          }}>{type.name}</span>
                        ))}
                      </div>
                      <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>{r.department_name}</div>
                    </td>
                    <td>
                      <StatusBadge status={r.status} t={t} />
                      {(r.return_count || 0) > 0 && (
                        <div style={{ fontSize: 10, color: '#ef4444', fontWeight: 600, marginTop: 2 }}>
                          {t('ir.returnedTimes', { n: r.return_count })}
                        </div>
                      )}
                    </td>
                    <td style={{ fontSize: 12 }}>{r.assignee_name || '—'}</td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      {isQueued(r) && (
                        <button className="btn btn-primary btn-sm" disabled={busy} style={{ marginRight: 6 }}
                          onClick={e => { e.stopPropagation(); acceptReq(r) }}>
                          {t('ir.action.accept')}
                        </button>
                      )}
                      <button className="btn btn-outline btn-sm" onClick={e => { e.stopPropagation(); openReq(r) }}>
                        {t('ir.open')}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {selected && (
          <RequestDetail
            r={selected}
            isMine={isMine(selected)}
            isAnyAdmin={isAnyAdmin}
            isAdmin={isAdmin}
            onClose={() => setSelected(null)}
            onAction={openAction}
            onAccept={acceptReq}
            busy={busy}
            userId={user?.id}
            onApprove={(req) => submitModalWith(req, 'approve')}
            onEdit={(req) => setEditReq(req)}
            onDelete={handleDelete}
            t={t}
            fmt={fmt}
          />
        )}
      </div>

      {/* Modal — assign/submit_review/return/reject */}
      {modal && (
        <ActionModal
          modal={modal}
          workers={workers}
          userId={user?.id}
          modalData={modalData}
          setModalData={setModalData}
          onClose={() => setModal(null)}
          onSubmit={submitModal}
          busy={busy}
          t={t}
        />
      )}

      {/* Walk-in yaratish modal */}
      {walkinOpen && (
        <WalkinModal
          t={t}
          depts={walkinCats}
          userId={user?.id}
          onClose={() => setWalkinOpen(false)}
          onCreated={async () => { setWalkinOpen(false); await load() }}
        />
      )}

      {/* Ariza tahrirlash modal */}
      {editReq && (
        <EditModal
          t={t}
          req={editReq}
          onClose={() => setEditReq(null)}
          onSaved={async (updated) => {
            setEditReq(null)
            await load()
            if (selected?.id === updated.id) setSelected(updated)
          }}
        />
      )}
    </div>
  )

  async function submitModalWith(req, type) {
    setBusy(true)
    try {
      await api.post(`/interactive-requests/${req.id}/${type}`)
      await load()
      if (selected?.id === req.id) openReq(selected)
    } catch (err) {
      alert(err.response?.data?.error || t('state.error'))
    } finally {
      setBusy(false)
    }
  }
}


/* -------------------------- Ariza tafsilotlari -------------------------- */

function RequestDetail({ r, isMine, isAnyAdmin, isAdmin, userId, onClose, onAction, onAccept, busy, onApprove, onEdit, onDelete, t, fmt }) {
  // Ish doirasidan tashqaridagi ariza faqat ko'riladi (backend `can_act`)
  const canAct = r.can_act !== false
  const canEdit = canAct && isAnyAdmin && r.status !== 'completed' && r.status !== 'rejected'
  // Rahbar har qanday ochiq arizani, xodim — navbatdagi yoki o'zinikini
  // (o'zi olishi yoki hamkasbiga berishi uchun) yuklay oladi
  const canAssign = canAct && r.status !== 'completed' && r.status !== 'rejected' && (
    isAnyAdmin || (['new', 'in_progress'].includes(r.status) && (!r.assigned_to || r.assigned_to === userId))
  )
  // Tarixdan oxirgi "uzatish" yozuvini topamiz — ariza sizga peer bo'lim
  // rahbaridan uzatilgan bo'lsa banner ko'rsatish uchun.
  const lastTransfer = (r.history || []).slice().reverse().find(h => (h.note || '').startsWith('🔄'))
  const isTransferredToMe = isMine && r.status === 'new' && !!lastTransfer
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 10 }}>
        <div>
          <StatusBadge status={r.status} t={t} />
          <h2 style={{ fontSize: 15, margin: '6px 0 2px' }}>
            {r.types?.map(type => type.name).join(', ') || '—'}
          </h2>
          <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
            {r.department_name} · Tracking: <code>{r.tracking_id}</code>
          </div>
        </div>
        <button className="btn btn-outline btn-sm" onClick={onClose}>✕</button>
      </div>

      {!canAct && (
        <div style={{
          padding: 10, marginBottom: 12,
          background: 'rgba(245,158,11,0.08)',
          border: '1px solid #f59e0b', borderRadius: 6,
          fontSize: 13,
        }}>
          👁 <strong>{t('ir.viewOnly')}</strong>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>
            {t('ir.viewOnly.hint')}
          </div>
        </div>
      )}

      {isTransferredToMe && (
        <div style={{
          padding: 10, marginBottom: 12,
          background: 'rgba(59,130,246,0.08)',
          border: '1px solid #3b82f6', borderRadius: 6,
          fontSize: 13,
        }}>
          🔄 <strong>{t('ir.transferredToYou')}</strong> {lastTransfer.note}
          <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>
            {t('ir.transferredToYou.hint')}
          </div>
        </div>
      )}

      <Section title={t('ir.section.applicant')}>
        <Row label={t('ir.row.tab')}>{r.tabel_num}</Row>
        {r.full_name && <Row label={t('ir.row.fullName')}>{r.full_name}</Row>}
        {r.position && <Row label={t('ir.row.position')}>{r.position}</Row>}
        {r.division && <Row label={t('ir.row.division')}>{r.division}</Row>}
        <Row label={t('ir.row.phone')}>{r.phone_num}</Row>
        <Row label={t('ir.row.source')}>
          {r.source === 'walkin' ? t('ir.source.walkin') : t('ir.source.mobile')}
        </Row>
        {r.comment && (
          <div style={{
            padding: 10, background: 'var(--bg-input, rgba(255,255,255,0.03))',
            border: '1px solid var(--border)', borderRadius: 6,
            fontSize: 13, whiteSpace: 'pre-wrap', marginTop: 4,
          }}>{r.comment}</div>
        )}
      </Section>

      <Section title={t('ir.section.process')}>
        {r.assignee_name && <Row label={t('ir.row.executor')}>{r.assignee_name}</Row>}
        {r.assigner_name && <Row label={t('ir.row.assigner')}>{r.assigner_name}</Row>}
        {r.reviewer_name && <Row label={t('ir.row.reviewer')}>{r.reviewer_name}</Row>}
        {r.assigned_at && <Row label={t('ir.row.assignedAt')}>{fmt(r.assigned_at)}</Row>}
        {r.submitted_review_at && <Row label={t('ir.row.submittedAt')}>{fmt(r.submitted_review_at)}</Row>}
        {r.completed_at && <Row label={t('ir.row.completedAt')}>{fmt(r.completed_at)}</Row>}
        {(r.return_count || 0) > 0 && (
          <Row label={t('ir.row.returned')}>
            <span style={{ color: '#ef4444', fontWeight: 600 }}>{t('ir.returnedCount', { n: r.return_count })}</span>
          </Row>
        )}
        {r.result_note && (
          <div style={{
            padding: 10, background: 'rgba(16,185,129,0.08)',
            border: '1px solid #10b981', borderRadius: 6,
            fontSize: 13, whiteSpace: 'pre-wrap', marginTop: 4,
          }}><strong>{t('ir.resultNote')}</strong> {r.result_note}</div>
        )}
        {r.reject_reason && (
          <div style={{
            padding: 10, background: 'rgba(239,68,68,0.08)',
            border: '1px solid #ef4444', borderRadius: 6,
            fontSize: 13, whiteSpace: 'pre-wrap', marginTop: 4,
          }}><strong>{t('ir.rejectReason')}</strong> {r.reject_reason}</div>
        )}
      </Section>

      {r.history?.length > 0 && (
        <Section title={t('ir.section.history')}>
          <div style={{ borderLeft: '2px solid var(--border)', paddingLeft: 12, marginLeft: 4 }}>
            {r.history.map((h, i) => {
              const s = STATUS[h.status]
              return (
                <div key={i} style={{ position: 'relative', paddingBottom: 10 }}>
                  <div style={{
                    position: 'absolute', left: -18, top: 3,
                    width: 10, height: 10, borderRadius: 5,
                    background: s?.color || 'var(--text-muted)',
                  }} />
                  <div style={{ fontSize: 13, fontWeight: 600, color: s?.color }}>
                    {s?.icon} {statusText(t, h.status)}
                  </div>
                  {h.note && <div style={{ fontSize: 12, marginTop: 2 }}>{h.note}</div>}
                  <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                    {h.actor_name || '—'} · {fmt(h.created_at)}
                  </div>
                </div>
              )
            })}
          </div>
        </Section>
      )}

      {/* Amallar */}
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 14 }}>
        {canEdit && (
          <button className="btn btn-outline" onClick={() => onEdit(r)}>
            ✏️ {t('btn.edit')}
          </button>
        )}
        {canAssign && r.status === 'new' && !r.assigned_to && (
          <button className="btn btn-primary" disabled={busy} onClick={() => onAccept(r)}>
            {t('ir.action.accept')}
          </button>
        )}
        {canAssign && r.status === 'new' && (
          <button className={r.assigned_to ? 'btn btn-primary' : 'btn btn-outline'}
            onClick={() => onAction('assign', r)}>
            {t('ir.action.assign')}
          </button>
        )}
        {canAssign && r.status === 'in_progress' && (
          <button className="btn btn-outline" onClick={() => onAction('assign', r)}>
            {t('ir.action.reassign')}
          </button>
        )}

        {canAct && (isMine || isAnyAdmin) && r.status === 'in_progress' && (
          <button className="btn btn-primary" onClick={() => onAction('submit_review', r)}>
            {t('ir.action.done')}
          </button>
        )}

        {canAct && isAnyAdmin && r.status === 'pending_review' && (
          <>
            <button className="btn btn-primary" onClick={() => onApprove(r)}>
              {t('ir.action.approve')}
            </button>
            <button className="btn btn-outline" onClick={() => onAction('return', r)}>
              {t('ir.action.return')}
            </button>
          </>
        )}

        {canAct && (isAnyAdmin
          ? r.status !== 'completed' && r.status !== 'rejected'
          : isMine && ['new', 'in_progress'].includes(r.status)) && (
          <button className="btn btn-danger" onClick={() => onAction('reject', r)}>
            {t('ir.action.reject')}
          </button>
        )}
        {canAct && isAdmin && (
          <button className="btn btn-danger" onClick={() => onDelete(r)}
            title={t('ir.action.delete.title')}>
            {t('ir.action.delete')}
          </button>
        )}
      </div>
    </div>
  )
}


/* -------------------------- Action modal ------------------------------- */

/**
 * Xodim tanlash — qidiruvli ro'yxat.
 *
 * Oddiy <select> o'rniga: xodim ko'p bo'lganda ism bo'yicha qidirish kerak.
 * Ochilib-yopiladigan dropdown emas, doim ko'rinadigan ro'yxat — modal ichida
 * u ancha barqaror ishlaydi (fokus/blur bilan bog'liq nosozliklar yo'q).
 */
function WorkerPicker({ groups, value, onChange, t }) {
  const [query, setQuery] = useState('')
  const q = query.trim().toLowerCase()

  const matches = (w) => !q || [w.full_name, w.position, w.division_name]
    .some(v => (v || '').toLowerCase().includes(q))

  const visible = groups
    .map(g => ({ ...g, items: g.items.filter(matches) }))
    .filter(g => g.items.length > 0)

  const total = visible.reduce((s, g) => s + g.items.length, 0)

  return (
    <div>
      <input
        className="form-input"
        placeholder={t('ir.assign.search')}
        value={query}
        onChange={e => setQuery(e.target.value)}
        style={{ marginBottom: 8 }}
      />

      <div style={{
        maxHeight: 260, overflowY: 'auto',
        border: '1px solid var(--border)', borderRadius: 8,
      }}>
        {total === 0 && (
          <div style={{ padding: 16, textAlign: 'center', fontSize: 13, color: 'var(--text-muted)' }}>
            {t('ir.assign.noMatch')}
          </div>
        )}

        {visible.map(g => (
          <div key={g.key}>
            <div style={{
              padding: '6px 10px', fontSize: 11, fontWeight: 700,
              textTransform: 'uppercase', letterSpacing: 0.5,
              color: 'var(--text-muted)', background: 'var(--bg-input, rgba(255,255,255,0.03))',
              position: 'sticky', top: 0,
            }}>
              {g.label} ({g.items.length})
            </div>
            {g.items.map(w => {
              const active = String(value) === String(w.id)
              return (
                <button
                  key={w.id}
                  type="button"
                  onClick={() => onChange(String(w.id))}
                  style={{
                    display: 'block', width: '100%', textAlign: 'left',
                    padding: '8px 10px', cursor: 'pointer',
                    border: 'none', borderBottom: '1px solid var(--border)',
                    background: active ? 'var(--accent-soft, rgba(99,102,241,0.14))' : 'transparent',
                    color: 'inherit', font: 'inherit',
                  }}
                >
                  <div style={{ fontSize: 13, fontWeight: active ? 700 : 500 }}>
                    {active ? '✓ ' : ''}{w.full_name}
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                    {[w.position, w.division_name].filter(Boolean).join(' · ') || '—'}
                  </div>
                </button>
              )
            })}
          </div>
        ))}
      </div>
    </div>
  )
}


function ActionModal({ modal, workers, userId, modalData, setModalData, onClose, onSubmit, busy, t }) {
  const kind = modal.type

  // Ro'yxatni backend ariza toifasi va ko'lami bo'yicha beradi — bu yerda
  // faqat bo'limlar bo'yicha guruhlaymiz, o'zingiz eng tepada
  const self = workers.filter(w => w.id === userId)
  const byDiv = {}
  workers.filter(w => w.id !== userId).forEach(w => {
    const key = w.division_name || t('users.unassignedDiv')
    if (!byDiv[key]) byDiv[key] = []
    byDiv[key].push(w)
  })
  const groups = [
    { key: 'self', label: t('ir.assign.self'), items: self },
    ...Object.entries(byDiv).map(([name, items]) => ({ key: 'div-' + name, label: name, items })),
  ]

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <h2>{t(`ir.modal.${kind}`)}</h2>

        {kind === 'assign' && (
          <div className="form-group">
            <label>{t('ir.assign.label')}</label>
            <WorkerPicker
              groups={groups}
              value={modalData.user_id || ''}
              onChange={id => setModalData({ user_id: id })}
              t={t}
            />
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>
              {t('ir.assign.hint')}
            </div>
          </div>
        )}

        {kind === 'submit_review' && (
          <div className="form-group">
            <label>{t('ir.result.label')}</label>
            <textarea className="form-input" rows={4}
              value={modalData.result_note || ''}
              onChange={e => setModalData({ ...modalData, result_note: e.target.value })}
              placeholder={t('ir.result.placeholder')}
            />
          </div>
        )}

        {kind === 'return' && (
          <div className="form-group">
            <label>{t('ir.return.label')}</label>
            <textarea className="form-input" rows={4}
              value={modalData.return_reason || ''}
              onChange={e => setModalData({ ...modalData, return_reason: e.target.value })}
              placeholder={t('ir.return.placeholder')}
            />
          </div>
        )}

        {kind === 'reject' && (
          <div className="form-group">
            <label>{t('ir.reject.label')}</label>
            <textarea className="form-input" rows={4}
              value={modalData.reject_reason || ''}
              onChange={e => setModalData({ ...modalData, reject_reason: e.target.value })}
              placeholder={t('ir.reject.placeholder')}
            />
          </div>
        )}

        <div className="modal-actions">
          <button className="btn btn-outline" onClick={onClose}>{t('btn.cancel')}</button>
          <button
            className={kind === 'reject' ? 'btn btn-danger' : 'btn btn-primary'}
            disabled={busy}
            onClick={onSubmit}>
            {busy ? t('btn.saving') : t('btn.confirm')}
          </button>
        </div>
      </div>
    </div>
  )
}


/* -------------------------- Walk-in yaratish --------------------------- */

function WalkinModal({ depts, userId, onClose, onCreated, t }) {
  const [types, setTypes] = useState([])
  const [form, setForm] = useState({
    phone_num: '', tabel_num: '', department_id: depts.length === 1 ? String(depts[0].id) : '',
    type_ids: [], comment: '', assigned_to: '',
  })
  // Mas'ul xodim — tanlangan toifada ishlaydigan hamkasblar (bo'sh = o'zim)
  const [assignees, setAssignees] = useState([])
  const [emp, setEmp] = useState({ full_name: '', position: '', division: '' })
  const [empLoading, setEmpLoading] = useState(false)
  const [empError, setEmpError] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setForm(f => (f.assigned_to ? { ...f, assigned_to: '' } : f))
    if (!form.department_id) { setTypes([]); setAssignees([]); return }
    api.get(`/public/interactive/departments/${form.department_id}/types`)
      .then(r => setTypes(r.data))
      .catch(() => setTypes([]))
    api.get('/interactive-requests/assignable-workers', { params: { department_id: form.department_id } })
      .then(r => setAssignees(r.data.filter(w => w.id !== userId)))
      .catch(() => setAssignees([]))
  }, [form.department_id, userId])

  // Tabel raqami kiritilganda ISUP dan xodim ma'lumotlarini avtomatik olib kelish (debounce bilan)
  useEffect(() => {
    const tab = form.tabel_num.trim()
    if (!tab) {
      setEmp({ full_name: '', position: '', division: '' })
      setEmpError('')
      return
    }
    setEmpLoading(true)
    setEmpError('')
    let cancelled = false
    const timer = setTimeout(async () => {
      try {
        const res = await api.get(`/public/interactive/employee/${encodeURIComponent(tab)}`)
        if (cancelled) return
        setEmp({
          full_name: res.data.full_name || '',
          position: res.data.position || '',
          division: res.data.division || '',
        })
        // Telefon bo'sh bo'lsa ISUP dagi telefonni avtomatik qo'yamiz
        if (res.data.phone && !form.phone_num.trim()) {
          setForm(f => ({ ...f, phone_num: '+' + res.data.phone.replace(/^\+/, '') }))
        }
      } catch (err) {
        if (cancelled) return
        setEmp({ full_name: '', position: '', division: '' })
        setEmpError(err.response?.data?.error || t('ir.emp.notFound'))
      } finally {
        if (!cancelled) setEmpLoading(false)
      }
    }, 500)  // 500ms debounce
    return () => { cancelled = true; clearTimeout(timer) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [form.tabel_num])

  const currentDept = depts.find(d => d.id === parseInt(form.department_id))
  const isMulti = currentDept?.multi_type

  const toggleType = (id) => {
    setForm(f => {
      if (isMulti) {
        return { ...f, type_ids: f.type_ids.includes(id) ? f.type_ids.filter(x => x !== id) : [...f.type_ids, id] }
      }
      return { ...f, type_ids: [id] }
    })
  }

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (!form.phone_num || !form.tabel_num || !form.department_id) {
      setError(t('ir.err.requiredFields')); return
    }
    if (form.type_ids.length === 0) {
      setError(t('ir.err.pickType')); return
    }
    setBusy(true)
    try {
      await api.post('/interactive-requests/walkin', {
        phone_num: form.phone_num.trim(),
        tabel_num: form.tabel_num.trim(),
        department_id: parseInt(form.department_id),
        type_ids: form.type_ids,
        comment: form.comment.trim(),
        ...(form.assigned_to ? { assigned_to: parseInt(form.assigned_to) } : {}),
      })
      onCreated()
    } catch (err) {
      setError(err.response?.data?.error || t('state.error'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 560 }} onClick={e => e.stopPropagation()}>
        <h2>{t('ir.walkin.title')}</h2>
        <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
          {t('ir.walkin.hint')}
        </p>
        {error && <div className="alert alert-error" style={{ marginBottom: 10 }}>{error}</div>}

        <form onSubmit={submit}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <div className="form-group">
              <label>{t('ir.field.tabNumber')}</label>
              <input className="form-input" value={form.tabel_num}
                onChange={e => setForm({ ...form, tabel_num: e.target.value.replace(/\D/g, '') })}
                placeholder="104074" required />
              {empLoading && (
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 3 }}>
                  {t('ir.emp.loading')}
                </div>
              )}
              {empError && (
                <div style={{ fontSize: 11, color: '#ef4444', marginTop: 3 }}>
                  ⚠ {empError}
                </div>
              )}
              {emp.full_name && !empLoading && (
                <div style={{ fontSize: 11, color: '#10b981', marginTop: 3 }}>
                  {t('ir.emp.found')}
                </div>
              )}
            </div>
            <div className="form-group">
              <label>{t('ir.field.phone')}</label>
              <input className="form-input" value={form.phone_num}
                onChange={e => setForm({ ...form, phone_num: e.target.value })}
                placeholder="+998..." required />
            </div>
          </div>

          {/* ISUP dan avtomatik keladigan 3 ta maydon (o'zgartirib bo'lmaydi) */}
          <div style={{
            background: emp.full_name ? 'rgba(16,185,129,0.05)' : 'var(--bg-input, rgba(255,255,255,0.02))',
            border: `1px solid ${emp.full_name ? 'rgba(16,185,129,0.3)' : 'var(--border)'}`,
            borderRadius: 8, padding: 12, marginBottom: 12,
          }}>
            <div style={{
              fontSize: 11, fontWeight: 700, color: 'var(--text-muted)',
              textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 8,
            }}>
              {t('ir.emp.block')}
            </div>
            <div className="form-group" style={{ marginBottom: 8 }}>
              <label style={{ fontSize: 11 }}>{t('ir.emp.fullName')}</label>
              <input className="form-input" value={emp.full_name} readOnly disabled
                placeholder={t('ir.emp.fullName.placeholder')} />
            </div>
            <div className="form-group" style={{ marginBottom: 8 }}>
              <label style={{ fontSize: 11 }}>{t('ir.emp.position')}</label>
              <input className="form-input" value={emp.position} readOnly disabled
                placeholder="—" />
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label style={{ fontSize: 11 }}>{t('ir.emp.division')}</label>
              <input className="form-input" value={emp.division} readOnly disabled
                placeholder="—" />
            </div>
          </div>

          <div className="form-group">
            <label>{t('ir.field.category')}</label>
            <select className="form-input" value={form.department_id}
              onChange={e => setForm({ ...form, department_id: e.target.value, type_ids: [] })}>
              <option value="">{t('users.select')}</option>
              {depts.map(d => (
                <option key={d.id} value={d.id}>
                  {d.name} {d.multi_type ? t('ir.multiHint') : ''}
                </option>
              ))}
            </select>
            {depts.length === 0 && (
              <div style={{ fontSize: 11, color: '#ef4444', marginTop: 4 }}>
                {t('ir.noCategories')}
              </div>
            )}
          </div>

          {form.department_id && (
            <div className="form-group">
              <label>{t('ir.field.serviceType')} {isMulti ? t('ir.field.serviceType.multi') : ''}</label>
              <div style={{
                border: '1px solid var(--border)', borderRadius: 6,
                maxHeight: 220, overflowY: 'auto', padding: 4,
              }}>
                {types.length === 0 ? (
                  <p style={{ padding: 10, textAlign: 'center', color: 'var(--text-muted)', fontSize: 12 }}>
                    {t('ir.noTypes')}
                  </p>
                ) : types.map(type => (
                  <label key={type.id} style={{
                    display: 'flex', alignItems: 'center', gap: 8,
                    padding: '6px 10px', cursor: 'pointer', borderRadius: 4,
                    background: form.type_ids.includes(type.id) ? 'rgba(99,102,241,0.1)' : 'transparent',
                  }}>
                    <input
                      type={isMulti ? 'checkbox' : 'radio'} name="type"
                      checked={form.type_ids.includes(type.id)}
                      onChange={() => toggleType(type.id)}
                    />
                    <span style={{ fontSize: 13 }}>{type.name}</span>
                  </label>
                ))}
              </div>
            </div>
          )}

          {form.department_id && assignees.length > 0 && (
            <div className="form-group">
              <label>{t('ir.field.assignee')}</label>
              <select className="form-input" value={form.assigned_to}
                onChange={e => setForm({ ...form, assigned_to: e.target.value })}>
                <option value="">{t('ir.field.assignee.self')}</option>
                {assignees.map(w => (
                  <option key={w.id} value={w.id}>
                    {w.full_name}{w.position ? ` — ${w.position}` : ''}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="form-group">
            <label>{t('ir.field.comment')}</label>
            <textarea className="form-input" rows={3}
              value={form.comment}
              onChange={e => setForm({ ...form, comment: e.target.value })}
              placeholder={t('ir.field.comment.placeholder')}
            />
          </div>

          <div className="modal-actions">
            <button type="button" className="btn btn-outline" onClick={onClose}>{t('btn.cancel')}</button>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? t('ir.walkin.submitting') : t('ir.walkin.submit')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}


/* -------------------------- Ariza tahrirlash --------------------------- */

function EditModal({ req, onClose, onSaved, t }) {
  const [depts, setDepts] = useState([])
  const [types, setTypes] = useState([])
  const [form, setForm] = useState({
    phone_num: req.phone_num || '',
    tabel_num: req.tabel_num || '',
    department_id: String(req.department_id || ''),
    type_ids: (req.types || []).map(type => type.id),
    comment: req.comment || '',
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get('/public/interactive/departments')
      .then(r => setDepts(r.data))
      .catch(() => setDepts([]))
  }, [])

  useEffect(() => {
    if (!form.department_id) { setTypes([]); return }
    api.get(`/public/interactive/departments/${form.department_id}/types`)
      .then(r => setTypes(r.data))
      .catch(() => setTypes([]))
  }, [form.department_id])

  const currentDept = depts.find(d => d.id === parseInt(form.department_id))
  const isMulti = currentDept?.multi_type

  const toggleType = (id) => {
    setForm(f => {
      if (isMulti) {
        return { ...f, type_ids: f.type_ids.includes(id) ? f.type_ids.filter(x => x !== id) : [...f.type_ids, id] }
      }
      return { ...f, type_ids: [id] }
    })
  }

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (!form.phone_num.trim() || !form.tabel_num.trim() || !form.department_id) {
      setError(t('ir.err.requiredFieldsShort')); return
    }
    if (form.type_ids.length === 0) {
      setError(t('ir.err.pickType')); return
    }
    setBusy(true)
    try {
      const res = await api.put(`/interactive-requests/${req.id}`, {
        phone_num: form.phone_num.trim(),
        tabel_num: form.tabel_num.trim(),
        department_id: parseInt(form.department_id),
        type_ids: form.type_ids,
        comment: form.comment.trim(),
      })
      onSaved(res.data)
    } catch (err) {
      setError(err.response?.data?.error || t('state.error'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 560 }} onClick={e => e.stopPropagation()}>
        <h2>{t('ir.edit.title')}</h2>
        <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
          Tracking: <code>{req.tracking_id}</code>
        </p>
        {error && <div className="alert alert-error" style={{ marginBottom: 10 }}>{error}</div>}

        <form onSubmit={submit}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <div className="form-group">
              <label>{t('ir.field.tabNumber')}</label>
              <input className="form-input" value={form.tabel_num}
                onChange={e => setForm({ ...form, tabel_num: e.target.value.replace(/\D/g, '') })}
                required />
            </div>
            <div className="form-group">
              <label>{t('ir.field.phone')}</label>
              <input className="form-input" value={form.phone_num}
                onChange={e => setForm({ ...form, phone_num: e.target.value })}
                required />
            </div>
          </div>

          <div className="form-group">
            <label>{t('ir.field.category')}</label>
            <select className="form-input" value={form.department_id}
              onChange={e => setForm({ ...form, department_id: e.target.value, type_ids: [] })}>
              <option value="">{t('users.select')}</option>
              {depts.map(d => (
                <option key={d.id} value={d.id}>
                  {d.name} {d.multi_type ? t('ir.multiHint') : ''}
                </option>
              ))}
            </select>
          </div>

          {form.department_id && (
            <div className="form-group">
              <label>{t('ir.field.serviceType')} {isMulti ? t('ir.field.serviceType.multi') : ''}</label>
              <div style={{
                border: '1px solid var(--border)', borderRadius: 6,
                maxHeight: 220, overflowY: 'auto', padding: 4,
              }}>
                {types.length === 0 ? (
                  <p style={{ padding: 10, textAlign: 'center', color: 'var(--text-muted)', fontSize: 12 }}>
                    {t('ir.noTypes')}
                  </p>
                ) : types.map(type => (
                  <label key={type.id} style={{
                    display: 'flex', alignItems: 'center', gap: 8,
                    padding: '6px 10px', cursor: 'pointer', borderRadius: 4,
                    background: form.type_ids.includes(type.id) ? 'rgba(99,102,241,0.1)' : 'transparent',
                  }}>
                    <input
                      type={isMulti ? 'checkbox' : 'radio'} name="type"
                      checked={form.type_ids.includes(type.id)}
                      onChange={() => toggleType(type.id)}
                    />
                    <span style={{ fontSize: 13 }}>{type.name}</span>
                  </label>
                ))}
              </div>
            </div>
          )}

          <div className="form-group">
            <label>{t('ir.field.comment')}</label>
            <textarea className="form-input" rows={3}
              value={form.comment}
              onChange={e => setForm({ ...form, comment: e.target.value })}
              placeholder={t('ir.field.comment.placeholder')}
            />
          </div>

          <div className="modal-actions">
            <button type="button" className="btn btn-outline" onClick={onClose}>{t('btn.cancel')}</button>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? t('btn.saving') : t('btn.save')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}


/* -------------------------- Kichik komponentlar ------------------------ */

function StatCard({ label, value, color, onClick, active }) {
  return (
    <div className="card" onClick={onClick}
      style={{
        cursor: 'pointer', borderLeft: `3px solid ${color}`,
        padding: '10px 14px',
        background: active ? `${color}10` : undefined,
      }}>
      <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5 }}>
        {label}
      </div>
      <div style={{ fontSize: 22, fontWeight: 700, color, marginTop: 2 }}>{value}</div>
    </div>
  )
}

function StatusBadge({ status, t }) {
  const s = STATUS[status]
  if (!s) return <span>{status}</span>
  return (
    <span style={{
      display: 'inline-block', fontSize: 11, fontWeight: 600,
      padding: '3px 8px', borderRadius: 4,
      background: s.bg, color: s.color, whiteSpace: 'nowrap',
    }}>
      {s.icon} {statusText(t, status)}
    </span>
  )
}

function Section({ title, children }) {
  return (
    <div style={{ marginBottom: 10 }}>
      <div style={{
        fontSize: 11, fontWeight: 700, color: 'var(--text-muted)',
        textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 6,
      }}>{title}</div>
      {children}
    </div>
  )
}

function Row({ label, children }) {
  return (
    <div style={{ display: 'flex', gap: 8, fontSize: 13, padding: '2px 0' }}>
      <span style={{ minWidth: 130, color: 'var(--text-muted)' }}>{label}:</span>
      <span style={{ flex: 1 }}>{children}</span>
    </div>
  )
}

import { useState, useEffect, useCallback, useRef } from 'react'
import api from '../api/axios'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import TaskCard from './TaskCard'
import StatusTabs from './StatusTabs'
import Pagination from './Pagination'
import useListTab from './useListTab'
import useTaskPeriod, { ALL_YEARS, RECENT } from './useTaskPeriod'

const PER_PAGE = 12

const EMPTY_FILTER = { q: '', from: '', to: '', group: 'none', page: 1 }

const TABS = ['review', 'active', 'overdue', 'completed', 'cancelled']

/**
 * "Vazifalar" sahifasidagi ro'yxat.
 *
 * Har bir vazifa faqat bitta oynada: Tekshiruvda, Faol (muddati o'tmagan
 * ishlar), Kechikkan, Tugallangan yoki Bekor qilingan. Ro'yxat va sonlar
 * tanlangan davrda yaratilgan vazifalarniki (standart — joriy yil; bugun,
 * oxirgi hafta yoki istalgan oyni tanlash mumkin). Har oynada 12 tadan sahifalash, boshqarma yoki guruh kesimida saralash mumkin.
 */
export default function TasksPanel() {
  const { isDeptAdmin } = useAuth()
  const { t } = useI18n()
  const [tab, setTab] = useListTab(TABS)
  const { year, years, period, query, setYear, setPeriod } = useTaskPeriod()
  const [filter, setFilter] = useState(EMPTY_FILTER)
  const [data, setData] = useState({ total: 0, tasks: [], groups: null, pages: 1, page: 1 })
  const [counts, setCounts] = useState({})
  const [expanded, setExpanded] = useState({})
  const [loading, setLoading] = useState(true)

  // Filtr tez almashsa eski so'rov javobi keyin kelishi mumkin — faqat eng
  // oxirgi so'rovning javobi ro'yxatga chiqadi
  const lastLoad = useRef(0)
  const load = useCallback(async () => {
    const id = ++lastLoad.current
    setLoading(true)
    const params = new URLSearchParams(query)
    params.set('bucket', tab)
    params.set('per_page', PER_PAGE)
    Object.entries(filter).forEach(([k, v]) => {
      if (v !== '' && v != null) params.set(k, v)
    })
    try {
      const r = await api.get('/tasks/browse?' + params.toString())
      if (id !== lastLoad.current) return
      setData({ groups: null, tasks: [], pages: 1, page: 1, ...r.data })
    } catch {
      if (id !== lastLoad.current) return
      setData({ total: 0, tasks: [], groups: null, pages: 1, page: 1 })
    } finally {
      if (id === lastLoad.current) setLoading(false)
    }
  }, [tab, query, filter])

  useEffect(() => { load() }, [load])

  const lastCounts = useRef(0)
  const loadCounts = useCallback(() => {
    const id = ++lastCounts.current
    const apply = (value) => { if (id === lastCounts.current) setCounts(value) }
    api.get(`/tasks/counts?${query}`)
      .then(r => apply({ ...r.data.buckets, returned: r.data.returned }))
      .catch(() => apply({}))
  }, [query])

  useEffect(() => { loadCounts() }, [loadCounts, tab])

  const setF = (patch) => setFilter(prev => ({ ...prev, ...patch, page: patch.page ?? 1 }))

  const changeTab = (value) => {
    setTab(value)
    setFilter(EMPTY_FILTER)
    setExpanded({})
  }

  // Davr o'zgarsa ro'yxat birinchi sahifadan boshlanadi
  const firstPage = () => setFilter(f => ({ ...f, page: 1 }))
  const changeYear = (value) => { setYear(value); firstPage() }
  const changePeriod = (value) => { setPeriod(value); firstPage() }

  const handleDelete = async (e, task) => {
    e.stopPropagation()
    if (!window.confirm(t('dash.deleteTask.confirm', { name: task.name }))) return
    try {
      await api.delete(`/tasks/${task.id}`)
    } catch (err) {
      // 404 — boshqa rahbar allaqachon o'chirgan: ro'yxatni baribir yangilaymiz
      if (err.response?.status !== 404) {
        alert(err.response?.data?.error || t('state.error'))
        return
      }
    }
    load()
    loadCounts()
  }

  const tabs = [
    { value: 'review', label: t('status.review'), count: counts.review },
    { value: 'active', label: t('status.active'), count: counts.active },
    { value: 'overdue', label: t('dash.count.overdue'), count: counts.overdue, danger: counts.overdue > 0 },
    { value: 'completed', label: t('status.completed'), count: counts.completed },
    { value: 'cancelled', label: t('status.cancelled'), count: counts.cancelled },
  ]

  const hasFilter = filter.q || filter.from || filter.to || filter.group !== 'none' || period

  return (
    <div className="card">
      <StatusTabs tabs={tabs} value={tab} onChange={changeTab} />

      <div className="panel-filters">
        <input type="text" className="form-input" placeholder={t('dash.searchPlaceholder')}
          value={filter.q} onChange={e => setF({ q: e.target.value })}
          style={{ maxWidth: 260, padding: '5px 10px', fontSize: 12, flex: '0 1 260px' }} />
        <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{t('dash.dateLabel')}</span>
        <input type="date" className="form-input" value={filter.from} title={t('dash.dateFrom')}
          onChange={e => setF({ from: e.target.value })}
          style={{ maxWidth: 140, padding: '4px 8px', fontSize: 12 }} />
        <input type="date" className="form-input" value={filter.to} title={t('dash.dateTo')}
          onChange={e => setF({ to: e.target.value })}
          style={{ maxWidth: 140, padding: '4px 8px', fontSize: 12 }} />
        <select className="form-input" value={filter.group}
          onChange={e => setF({ group: e.target.value })}
          style={{ maxWidth: 190, padding: '4px 8px', fontSize: 12 }}>
          <option value="none">{t('dash.group.none')}</option>
          <option value="department">{t('dash.group.department')}</option>
          <option value="team">{t('dash.group.team')}</option>
        </select>
        <span className="panel-head__meta">{t('dash.total', { n: data.total })}</span>
        <select className="form-input" value={year} title={t('tasks.year')} aria-label={t('tasks.year')}
          disabled={RECENT.includes(period)}
          onChange={e => changeYear(e.target.value)}
          style={{ width: 'auto', padding: '4px 8px', fontSize: 12 }}>
          {years.map(y => <option key={y} value={y}>{t('tasks.yearOption', { y })}</option>)}
          <option value={ALL_YEARS}>{t('tasks.allYears')}</option>
        </select>
        <select className="form-input" value={RECENT.includes(period) ? '' : period}
          title={t('tasks.period.months')} aria-label={t('tasks.period.months')}
          onChange={e => changePeriod(e.target.value)}
          style={{ width: 'auto', padding: '4px 8px', fontSize: 12 }}>
          <option value="">{t('tasks.period.all')}</option>
          {t('cal.months').split(',').map((name, i) => (
            <option key={name} value={String(i + 1)}>{name}</option>
          ))}
        </select>
        {/* Qayta bosilsa filtr o'chadi */}
        {RECENT.map(key => (
          <button key={key} type="button" aria-pressed={period === key} title={t(`tasks.period.${key}.hint`)}
            className={`btn btn-sm ${period === key ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => changePeriod(period === key ? '' : key)}>
            {t(`tasks.period.${key}`)}
          </button>
        ))}
        {counts.returned > 0 && (
          <span className="panel-head__meta">
            {t('dash.count.returned')}: <strong>{counts.returned}</strong>
          </span>
        )}
        {hasFilter && (
          <button className="btn btn-outline btn-sm" style={{ padding: '3px 10px', fontSize: 11 }}
            onClick={() => { setFilter(EMPTY_FILTER); if (period) setPeriod('') }}>{t('btn.reset')}</button>
        )}
      </div>

      {loading ? (
        <div className="empty-state"><p>{t('state.loading')}</p></div>
      ) : data.total === 0 ? (
        <div className="empty-state"><p>{t('dash.noTasksFound')}</p></div>
      ) : data.groups ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {data.groups.map(g => {
            const open = expanded[g.key] !== false  // default ochiq
            return (
              <div key={g.key} style={{ border: '1px solid var(--border)', borderRadius: 8 }}>
                <button type="button" className="panel-group-toggle"
                  onClick={() => setExpanded({ ...expanded, [g.key]: !open })}>
                  <span>{filter.group === 'team' ? '👥' : '🏢'} {g.label}</span>
                  <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                    {t('dash.groupCount', { n: g.count })} {open ? '▲' : '▼'}
                  </span>
                </button>
                {open && (
                  <div className="project-grid" style={{ padding: 10, borderTop: '1px solid var(--border)' }}>
                    {g.tasks.map((task, i) => (
                      <TaskCard key={task.id} task={task} index={i}
                        onDelete={isDeptAdmin ? handleDelete : undefined} />
                    ))}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      ) : (
        <>
          <div className="project-grid">
            {data.tasks.map((task, i) => (
              <TaskCard key={task.id} task={task} index={i + (data.page - 1) * PER_PAGE}
                onDelete={isDeptAdmin ? handleDelete : undefined} />
            ))}
          </div>
          <Pagination page={data.page} pages={data.pages}
            onChange={(p) => setFilter(f => ({ ...f, page: p }))} />
        </>
      )}
    </div>
  )
}

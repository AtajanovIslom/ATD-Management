import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import api from '../api/axios'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import { HBars, Legend } from '../components/Charts'

const COLORS = {
  active: 'var(--chart-active)',
  completed: 'var(--chart-done)',
  review: 'var(--chart-review)',
  overdue: 'var(--chart-late)',
}

/**
 * Asosiy sahifa — eng muhim ko'rsatkichlar bitta ekranda.
 *
 * Rahbar (bo'lim rahbari va yuqori) o'z ko'lamidagi, oddiy xodim faqat o'ziga
 * tegishli statistikani ko'radi — kimga nima berilishini backend hal qiladi
 * (/stats/home). Ro'yxatlarning o'zi "Loyihalar" va "Vazifalar" sahifalarida.
 */
export default function Home() {
  const { canSeeProjects, canSeeTasks } = useAuth()
  const { t, formatDate } = useI18n()
  const [data, setData] = useState(null)
  const [failed, setFailed] = useState(false)

  const load = useCallback(() => {
    setFailed(false)
    api.get('/stats/home').then(r => setData(r.data)).catch(() => setFailed(true))
  }, [])

  useEffect(() => { load() }, [load])

  if (failed) {
    return (
      <div className="empty-state">
        <p>{t('state.error')}</p>
        <button className="btn btn-outline" style={{ marginTop: 10 }} onClick={load}>{t('home.retry')}</button>
      </div>
    )
  }
  if (!data) return <div className="empty-state"><p>{t('state.loading')}</p></div>

  const { leader, projects, tasks } = data
  const pct = (v) => (v == null ? '—' : `${v}%`)

  return (
    <div className="home">
      <div className="page-header home__header">
        <h1>{t('dash.title')}</h1>
        <span className="home__date">
          {formatDate(new Date().toISOString(), { day: '2-digit', month: '2-digit', year: 'numeric' })}
        </span>
      </div>

      <div className="home__cards">
        <SummaryCard icon="🚀" counts={projects} base={canSeeProjects ? '/projects' : null}
          title={leader ? t('home.projects') : t('home.myProjects')} />
        <SummaryCard icon="📝" counts={tasks} base={canSeeTasks ? '/tasks' : null} query="&year=all"
          note={tasks.review > 0 && t('home.inclReview', { n: tasks.review })}
          title={leader ? t('home.tasks') : t('home.myTasks')} />
      </div>

      <div className="home__tiles">
        <Tile label={t('home.review')} value={tasks.review} to={canSeeTasks ? '/tasks?tab=review&year=all' : null}
          sub={t('home.review.sub', { n: projects.review })} />
        <Tile label={t('home.dueSoon')} value={data.due_soon} sub={t('home.dueSoon.sub', { n: data.due_days })} />
        <Tile label={t('home.month')} value={data.completed_month}
          sub={t('home.month.sub', { n: data.completed_prev_month })} />
        <Tile label={t('home.onTime')} value={pct(data.on_time_rate)} sub={t('home.onTime.sub')} />
        {leader
          ? <Tile label={t('home.employees')} value={data.employees.busy}
              sub={t('home.employees.sub', { n: data.employees.total })} />
          : <Tile label={t('home.rate')} value={pct(data.completion_rate)} sub={t('home.rate.sub')} />}
      </div>

      <div className="home__panels">
        <section className="home-panel">
          <h2>{t('home.dynamics')}</h2>
          <MonthChart months={data.months} />
          <Legend items={[
            { color: COLORS.active, label: t('home.created') },
            { color: COLORS.completed, label: t('home.completed') },
          ]} />
        </section>

        {leader ? <Workload rows={data.workload} /> : <MyWork work={data.my_work} />}

        <Attention items={data.attention} total={data.attention_total} />
      </div>
    </div>
  )
}

/** Havola bo'lsa Link, sahifa yopiq bo'lsa oddiy blok */
function MaybeLink({ to, className, children }) {
  return to
    ? <Link to={to} className={className}>{children}</Link>
    : <div className={className}>{children}</div>
}

/** Chapda jami son, o'ngda ustma-ust: faol / bajarilgan / kechikkan.
 *  Sonlar barcha yillarniki, shuning uchun vazifalar havolasi ham `year=all`. */
function SummaryCard({ icon, title, counts, base, query = '', note }) {
  const { t } = useI18n()
  return (
    <div className="summary-card">
      <MaybeLink to={base && `${base}?tab=active${query}`} className="summary-card__total">
        <span className="summary-card__number">{counts.total}</span>
        <span className="summary-card__title">{icon} {title}</span>
        {note && <span className="summary-card__note">{note}</span>}
      </MaybeLink>
      <div className="summary-card__rows">
        {['active', 'completed', 'overdue'].map(key => (
          <MaybeLink key={key} to={base && `${base}?tab=${key}${query}`} className="summary-card__row">
            <span className="summary-card__dot" style={{ background: COLORS[key] }} />
            <span>{t(`home.${key}`)}</span>
            <strong>{counts[key]}</strong>
          </MaybeLink>
        ))}
      </div>
    </div>
  )
}

function Tile({ label, value, sub, to }) {
  return (
    <MaybeLink to={to} className="home-tile">
      <span className="home-tile__label">{label}</span>
      <span className="home-tile__value">{value}</span>
      <span className="home-tile__sub" title={sub}>{sub}</span>
    </MaybeLink>
  )
}

/** Oylar kesimida yaratilgan va bajarilgan vazifalar (son ustun ustida) */
function MonthChart({ months }) {
  const { t, formatDate } = useI18n()
  const max = Math.max(1, ...months.flatMap(m => [m.created, m.completed]))
  const series = [
    { key: 'created', color: COLORS.active, label: t('home.created') },
    { key: 'completed', color: COLORS.completed, label: t('home.completed') },
  ]
  return (
    <div className="month-chart">
      {months.map(m => {
        const label = formatDate(`${m.month}-01`, { month: '2-digit', year: 'numeric' })
        return (
          <div key={m.month} className="month-chart__col">
            <div className="month-chart__bars">
              {series.map(s => (
                <div key={s.key} className="month-chart__slot" title={`${label} — ${s.label}: ${m[s.key]}`}>
                  <span>{m[s.key]}</span>
                  <div style={{ flexGrow: m[s.key] / max, background: s.color }} />
                </div>
              ))}
            </div>
            <div className="month-chart__label">{label}</div>
          </div>
        )
      })}
    </div>
  )
}

function Workload({ rows }) {
  const { t } = useI18n()
  return (
    <section className="home-panel">
      <h2>{t('home.workload')}</h2>
      <div className="home-panel__body">
        <HBars gap={2} emptyText={t('home.workload.empty')} rows={rows.map(r => ({
          key: r.user_id, label: r.name, total: r.active + r.overdue,
          parts: ['active', 'overdue'].map(k => ({ value: r[k], color: COLORS[k], label: t(`home.${k}`) })),
        }))} />
      </div>
      <Legend items={['active', 'overdue'].map(k => ({ color: COLORS[k], label: t(`home.${k}`) }))} />
    </section>
  )
}

function MyWork({ work }) {
  const { t } = useI18n()
  // Bo'laklar tartibi muhim: yonma-yon ranglar bir-biridan ajralib tursin
  const keys = ['completed', 'review', 'active', 'overdue']
  const rows = ['tasks', 'stages', 'requests']
    .map(kind => ({
      key: kind, label: t(`home.myWork.${kind}`),
      total: keys.reduce((s, k) => s + work[kind][k], 0),
      parts: keys.map(k => ({ value: work[kind][k], color: COLORS[k], label: t(`home.${k}`) })),
    }))
    // Interaktiv ariza bilan ishlamaydigan xodimga bo'sh qator chiqmasin
    .filter(r => r.key !== 'requests' || r.total > 0)
  return (
    <section className="home-panel">
      <h2>{t('home.myWork')}</h2>
      <div className="home-panel__body"><HBars gap={2} rows={rows} /></div>
      <Legend items={keys.map(k => ({ color: COLORS[k], label: t(`home.${k}`) }))} />
    </section>
  )
}

function Attention({ items, total }) {
  const { t, formatDate } = useI18n()
  return (
    <section className="home-panel">
      <h2>
        {t('home.attention')}
        {total > items.length && <small>{t('home.attention.more', { n: total - items.length })}</small>}
      </h2>
      <div className="home-panel__body">
        {items.length === 0 && <p className="home-panel__empty">✅ {t('home.attention.empty')}</p>}
        {items.map(a => (
          <Link key={`${a.type}-${a.id}`} className="attention-row"
            to={a.type === 'project' ? `/projects/${a.id}` : `/tasks/${a.id}`}>
            <span className="attention-row__name" title={a.name}>
              {a.type === 'project' ? '🚀' : '📝'} {a.name}
              {a.who && <small>{a.who}</small>}
            </span>
            <span className={`attention-row__meta attention-row__meta--${a.reason}`}>
              {t(`home.reason.${a.reason}`)}
              <small>{formatDate(a.deadline) || '—'}</small>
            </span>
          </Link>
        ))}
      </div>
    </section>
  )
}

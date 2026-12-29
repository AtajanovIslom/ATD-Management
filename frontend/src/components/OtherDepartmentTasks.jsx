import { useState, useEffect } from 'react'
import api from '../api/axios'
import { useI18n } from '../i18n'
import { statusLabel } from '../i18n/labels'
import { statusClass } from './ProjectCard'
import useTaskPeriod from './useTaskPeriod'

const ACTIVE_STATUSES = ['active', 'in_progress', 'review', 'returned']

/** Boshqarmalar kesimida ishdagi vazifalar — faqat ko'rish uchun. */
export default function OtherDepartmentTasks() {
  const { t, formatDate: fmtDate } = useI18n()
  const { query } = useTaskPeriod()
  const [groups, setGroups] = useState([])
  const [expandedDept, setExpandedDept] = useState({})

  useEffect(() => {
    api.get(`/tasks/by-departments?${query}`).then(r => setGroups(r.data)).catch(() => {})
  }, [query])

  const formatDate = (iso) =>
    fmtDate(iso, { year: 'numeric', month: '2-digit', day: '2-digit' }) || '—'

  const otherDepts = groups
    .filter(g => !g.is_own)
    .map(g => ({ ...g, tasks: g.tasks.filter(x => ACTIVE_STATUSES.includes(x.status)) }))
    .filter(g => g.tasks.length > 0)

  if (otherDepts.length === 0) return null

  return (
    <div className="card">
      <div style={{ marginBottom: 12 }}>
        <h2 style={{ fontSize: 16, marginBottom: 4 }}>{t('dash.otherDepartments')}</h2>
        <p style={{ fontSize: 12, color: 'var(--text-muted)' }}>
          {t('dash.otherDepartments.hint')}
        </p>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {otherDepts.map(g => {
          const open = expandedDept[g.department_id]
          return (
            <div key={g.department_id} style={{ border: '1px solid var(--border)', borderRadius: 8 }}>
              <button type="button" className="panel-group-toggle"
                onClick={() => setExpandedDept({ ...expandedDept, [g.department_id]: !open })}>
                <span>🏢 {g.department_name}</span>
                <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  {t('dash.groupCount', { n: g.tasks.length })} {open ? '▲' : '▼'}
                </span>
              </button>
              {open && (
                <div className="table-wrap" style={{ borderTop: '1px solid var(--border)' }}>
                  <table>
                    <thead>
                      <tr>
                        <th>{t('field.name')}</th>
                        <th style={{ width: 130 }}>{t('field.status')}</th>
                        <th style={{ width: 180 }}>{t('dash.th.executor')}</th>
                        <th style={{ width: 130 }}>{t('field.deadline')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {g.tasks.map(task => (
                        <tr key={task.id}>
                          <td style={{ fontSize: 13 }}>{task.name}</td>
                          <td>
                            <span className={`badge ${statusClass(task.status)}`} style={{ fontSize: 11 }}>
                              {statusLabel(t, task.status)}
                            </span>
                          </td>
                          <td style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                            {task.assignee_name || (task.assignee_names?.join(', ')) || task.team_name || '—'}
                          </td>
                          <td style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                            {formatDate(task.deadline)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

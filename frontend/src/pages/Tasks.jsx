import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import OtherDepartmentTasks from '../components/OtherDepartmentTasks'
import TaskForm from '../components/TaskForm'
import TasksPanel from '../components/TasksPanel'
import useCreateForm from '../components/useCreateForm'

/** Vazifalar: ro'yxat (holat oynalari bilan) va "Vazifa yaratish" formasi. */
export default function Tasks() {
  const { isAdmin, canCreateTask } = useAuth()
  const { t } = useI18n()
  const form = useCreateForm(canCreateTask)

  return (
    <div>
      <div className="page-header">
        <h1>{t('tasks.title')}</h1>
        {canCreateTask && !form.open && (
          <button className="btn btn-primary" onClick={form.show}>{t('tasks.create')}</button>
        )}
      </div>

      {form.open && <TaskForm onCancel={form.hide} />}
      <TasksPanel />
      {isAdmin && <OtherDepartmentTasks />}
    </div>
  )
}

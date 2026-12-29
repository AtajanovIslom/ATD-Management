import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import ProjectForm from '../components/ProjectForm'
import ProjectsPanel from '../components/ProjectsPanel'
import useCreateForm from '../components/useCreateForm'

/** Loyihalar: ro'yxat (holat oynalari bilan) va "Loyiha yaratish" formasi. */
export default function Projects() {
  const { canCreateProject } = useAuth()
  const { t } = useI18n()
  const form = useCreateForm(canCreateProject)

  return (
    <div>
      <div className="page-header">
        <h1>{t('projects.title')}</h1>
        {canCreateProject && !form.open && (
          <button className="btn btn-primary" onClick={form.show}>{t('projects.create')}</button>
        )}
      </div>

      {form.open && <ProjectForm onCancel={form.hide} />}
      <ProjectsPanel />
    </div>
  )
}

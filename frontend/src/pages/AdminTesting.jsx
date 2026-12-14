import { NavLink, Navigate, Outlet, useOutletContext } from 'react-router-dom'
import { useI18n } from '../i18n/I18nContext.jsx'

function tabClass({ isActive }) {
  return `rounded-lg px-3 py-2 text-sm font-semibold transition ${
    isActive
      ? 'bg-crece-mint text-zinc-950'
      : 'text-crece-muted hover:bg-gray-100 dark:hover:bg-zinc-800'
  }`
}

export default function AdminTesting() {
  const context = useOutletContext() || {}
  const { user } = context
  const { t } = useI18n()

  if (!user?.is_platform_admin) return <Navigate to="/dashboard" replace />

  return (
    <div className="mx-auto w-full max-w-[1400px] space-y-5">
      <div>
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-crece-ink dark:text-zinc-100">
          {t('adminTesting.title')}
        </h1>
        <p className="text-sm text-crece-muted mt-1">{t('adminTesting.subtitle')}</p>
      </div>

      <nav
        aria-label="Secciones de Testing"
        className="flex w-fit flex-wrap gap-1 rounded-xl border border-gray-200 bg-white/80 p-1 dark:border-white/10 dark:bg-zinc-900/80"
      >
        <NavLink to="/admin/testing" end className={tabClass}>
          {t('adminTesting.tabExperiments')}
        </NavLink>
        <NavLink to="/admin/testing/ad-library" className={tabClass}>
          {t('adminTesting.tabAdLibrary')}
        </NavLink>
        <NavLink to="/admin/testing/google-maps" className={tabClass}>
          {t('adminTesting.tabGoogleMaps')}
        </NavLink>
        <NavLink to="/admin/testing/competencia" className={tabClass}>
          {t('adminTesting.tabCompetitorIntel')}
        </NavLink>
        <NavLink to="/admin/testing/cosecha" className={tabClass}>
          {t('adminTesting.tabCorpus')}
        </NavLink>
      </nav>

      <Outlet context={context} />
    </div>
  )
}

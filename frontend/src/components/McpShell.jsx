import { Link } from 'react-router-dom'
import BrandLogo from '../components/BrandLogo.jsx'
import LoginSidePanel from '../components/LoginSidePanel.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

export default function McpShell({ title, children, footer }) {
  const { t } = useI18n()
  return (
    <div className="crece-ios-safe-top crece-ios-safe-bottom min-h-screen bg-crece-bg">
      <div className="flex min-h-screen w-full flex-col lg:flex-row">
        <div className="flex min-h-0 w-full flex-1 flex-col items-center justify-center px-4 py-10 sm:px-6 sm:py-12 lg:min-h-screen lg:px-10 lg:py-14">
          <div className="mb-8 flex justify-center">
            <Link to="/" aria-label={t('mcpLanding.homeAria')}>
              <BrandLogo className="h-8 sm:h-9" />
            </Link>
          </div>
          {title ? (
            <h1 className="mb-6 text-center text-2xl font-extrabold text-crece-ink sm:text-3xl">{title}</h1>
          ) : null}
          <div className="w-full max-w-md crece-card p-8 sm:p-10">{children}</div>
          {footer}
        </div>
        <div className="flex w-full flex-1 flex-col items-center justify-center border-t border-black/[0.06] bg-zinc-100 px-5 py-12 dark:border-white/10 dark:bg-zinc-900 sm:px-10 lg:min-h-screen lg:border-l lg:border-t-0 lg:px-12 lg:py-16">
          <LoginSidePanel />
        </div>
      </div>
    </div>
  )
}

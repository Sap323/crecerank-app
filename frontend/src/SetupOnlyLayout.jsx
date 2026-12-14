import { Outlet, Link, useLocation } from 'react-router-dom'
import BrandLogo from './components/BrandLogo.jsx'
import BrandSwitcher from './components/BrandSwitcher.jsx'
import { useScanRunning } from './ScanRunningContext.jsx'
import { useI18n } from './i18n/I18nContext.jsx'
import { isFirstTimeSetupPath } from './utils/firstTimeSetupPath.js'

export default function SetupOnlyLayout({ user, simulateFirstTimeUser = false }) {
  const { t } = useI18n()
  const { pathname } = useLocation()
  const simplifyHeaderMobile = isFirstTimeSetupPath(pathname)
  const { showPeripheralScanUi } = useScanRunning()
  return (
    <div className="min-h-screen flex flex-col bg-crece-bg text-crece-ink">
      {showPeripheralScanUi ? (
        <div
          className="shrink-0 z-30 border-b border-amber-200/80 bg-amber-50 px-4 py-2 dark:border-amber-800/50 dark:bg-amber-950/40"
          role="status"
          aria-live="polite"
        >
          <p className="flex items-center gap-2 text-xs font-semibold text-amber-950 dark:text-amber-100">
            <span className="inline-flex h-2 w-2 shrink-0 rounded-full bg-crece-mint animate-pulse" aria-hidden />
            {t('layout.setupBanner')}
          </p>
          <div className="mt-1.5 h-1 max-w-md overflow-hidden rounded-full bg-amber-200/90 dark:bg-amber-900/60 relative">
            <div
              className="absolute inset-y-0 left-0 w-[40%] rounded-full bg-gradient-to-r from-transparent via-crece-mint to-transparent crece-scan-shimmer"
              aria-hidden
            />
          </div>
        </div>
      ) : null}
      <header className="crece-ios-safe-top sticky top-0 z-20 border-b border-black/5 dark:border-white/10 bg-white/95 dark:bg-zinc-900/95 backdrop-blur-md px-4 py-3 sm:px-6 flex items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0 flex-1">
          <Link to="/setup" className="inline-flex items-center shrink-0">
            <BrandLogo />
          </Link>
          <div className={simplifyHeaderMobile ? 'hidden md:block min-w-0 flex-1' : 'min-w-0 flex-1 max-w-xs sm:max-w-sm'}>
            <BrandSwitcher afterPickPath="/setup" />
          </div>
        </div>
        <nav className="flex items-center shrink-0" aria-label={t('layout.nav.aria')}>
          {user?.is_referrer ? (
            <Link
              to="/referidos"
              className="inline-flex min-h-[44px] items-center justify-center rounded-xl px-3 text-sm font-medium text-crece-muted hover:bg-gray-100 hover:text-crece-ink dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
            >
              {t('layout.nav.referrals')}
            </Link>
          ) : null}
          <Link
            to="/perfil"
            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl px-3 text-sm font-medium text-crece-muted hover:bg-gray-100 hover:text-crece-ink dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
          >
            {t('layout.nav.perfil')}
          </Link>
        </nav>
      </header>
      <main className="flex-1 min-w-0 w-full overflow-auto px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <Outlet context={{ user, simulateFirstTimeUser }} />
      </main>
    </div>
  )
}

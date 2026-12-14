import BrandLogo from './BrandLogo.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

export default function ErrorFallback({ error, onReload }) {
  const { t } = useI18n()

  return (
    <div className="min-h-screen flex flex-col items-center justify-start p-6 bg-crece-bg text-crece-ink font-sans">
      <div className="mt-12 mb-8">
        <BrandLogo />
      </div>
      <h1 className="text-xl font-bold mb-2 text-center">{t('errorBoundary.title')}</h1>
      <p className="text-sm text-crece-muted mb-5 max-w-lg text-center leading-relaxed">
        {t('errorBoundary.subtitle')}
      </p>
      <button
        type="button"
        onClick={onReload}
        className="mb-5 inline-flex min-h-[44px] items-center justify-center rounded-xl bg-crece-mint px-6 py-2.5 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 hover:bg-crece-mint-hover dark:ring-white/15"
      >
        {t('errorBoundary.reload')}
      </button>
      <pre className="w-full max-w-2xl bg-red-50 border border-red-100 text-red-900 p-4 rounded-xl overflow-auto text-sm dark:bg-red-950/30 dark:border-red-900/40 dark:text-red-200">
        {error?.message || String(error || t('common.error'))}
      </pre>
      <p className="mt-4 max-w-lg text-center text-xs leading-relaxed text-crece-muted">
        {t('errorBoundary.hint')}
      </p>
    </div>
  )
}

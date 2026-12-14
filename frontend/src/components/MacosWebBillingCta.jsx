import { useState } from 'react'
import { useI18n } from '../i18n/I18nContext.jsx'
import { getWebBillingUrl, openWebBilling } from '../utils/macosApp.js'

/**
 * Suscripción solo en la web (App Store macOS — sin checkout in-app).
 */
export default function MacosWebBillingCta({ variant = 'panel', onRefresh, busy: busyProp = false }) {
  const { t } = useI18n()
  const [refreshing, setRefreshing] = useState(false)
  const busy = busyProp || refreshing
  const billingUrl = getWebBillingUrl()
  const isPaywall = variant === 'paywall'

  const handleRefresh = async () => {
    if (!onRefresh || busy) return
    setRefreshing(true)
    try {
      await onRefresh()
    } finally {
      setRefreshing(false)
    }
  }

  return (
    <div
      className={
        isPaywall
          ? 'rounded-xl border border-white/10 bg-zinc-50 px-4 py-5 dark:bg-zinc-950/60 sm:px-5'
          : 'rounded-xl border border-black/[0.08] bg-zinc-50/90 px-4 py-5 dark:border-white/10 dark:bg-zinc-900/40 sm:px-5'
      }
    >
      <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('macosApp.billing.title')}</p>
      <p className="mt-2 text-sm leading-relaxed text-crece-muted dark:text-zinc-300">{t('macosApp.billing.body')}</p>
      <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm text-crece-muted dark:text-zinc-300">
        <li>{t('macosApp.billing.step1')}</li>
        <li>{t('macosApp.billing.step2')}</li>
      </ol>
      <div className={`mt-5 flex flex-col gap-2 sm:flex-row ${isPaywall ? 'sm:items-center' : ''}`}>
        <button
          type="button"
          disabled={busy}
          onClick={() => openWebBilling()}
          className="inline-flex items-center justify-center rounded-xl bg-crece-mint px-5 py-3 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 transition hover:bg-crece-mint-hover disabled:opacity-50 dark:ring-white/20"
        >
          {t('macosApp.billing.openWeb')}
        </button>
        {onRefresh ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleRefresh()}
            className="inline-flex items-center justify-center rounded-xl border border-black/10 bg-white px-5 py-3 text-sm font-semibold text-crece-ink transition hover:bg-zinc-50 disabled:opacity-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800"
          >
            {refreshing ? t('macosApp.billing.refreshing') : t('macosApp.billing.refresh')}
          </button>
        ) : null}
      </div>
      <p className="mt-3 text-xs text-crece-muted dark:text-zinc-400">
        {t('macosApp.billing.hint')}{' '}
        <span className="font-mono text-[11px] text-crece-ink/80 dark:text-zinc-300">{billingUrl}</span>
      </p>
    </div>
  )
}

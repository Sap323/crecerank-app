import { useEffect, useState } from 'react'
import { useI18n } from '../i18n/I18nContext.jsx'
import {
  FAST_SCAN_CHART_BAR_MS,
  fastScanChartBarPct,
  fastScanChartRemainingSec,
} from '../utils/fastScanChartBar.js'

/** Barra determinada de 45s en el hueco de la gráfica de visibilidad (fast scan). */
export default function FastScanChartLoadingBar({ startedAt, durationMs = FAST_SCAN_CHART_BAR_MS, heightPx }) {
  const { t } = useI18n()
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const tick = () => setNow(Date.now())
    tick()
    const id = window.setInterval(tick, 80)
    return () => window.clearInterval(id)
  }, [startedAt, durationMs])

  const pct = fastScanChartBarPct(startedAt, now, durationMs)
  const remainingSec = fastScanChartRemainingSec(startedAt, now, durationMs)
  const pctLabel = t('dashboard.fastScanChartPct', { n: Math.round(pct) })
  const remainingLabel =
    remainingSec === 1
      ? t('dashboard.fastScanChartRemainingOne')
      : t('dashboard.fastScanChartRemaining', { s: remainingSec })

  return (
    <div
      className="flex flex-col justify-center rounded-xl border border-black/[0.04] bg-gradient-to-b from-crece-mint-soft/40 to-white px-4 py-6 dark:from-emerald-950/35 dark:to-zinc-900 dark:border-white/10"
      style={heightPx != null ? { height: heightPx } : { minHeight: 200 }}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(pct)}
      aria-label={`${t('dashboard.sectionLoading')} ${pctLabel}, ${remainingLabel}`}
    >
      <p className="mb-3 text-center text-xs font-semibold uppercase tracking-wide text-crece-muted">
        {t('dashboard.sectionLoading')}
      </p>
      <div className="h-2.5 w-full overflow-hidden rounded-full bg-black/10 dark:bg-white/10">
        <div
          className="h-full rounded-full bg-crece-mint transition-[width] duration-100 ease-linear"
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="mt-2 flex items-center justify-between gap-3 text-xs font-semibold tabular-nums text-crece-muted">
        <span>{pctLabel}</span>
        <span>{remainingLabel}</span>
      </div>
    </div>
  )
}

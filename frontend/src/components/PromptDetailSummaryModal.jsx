import { useEffect } from 'react'
import { createPortal } from 'react-dom'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'
import { countryFlagEmoji } from '../countriesData.js'
import { useI18n } from '../i18n/I18nContext.jsx'

function formatDate(value, localeTag) {
  if (!value) return '—'
  try {
    const date = new Date(value)
    if (Number.isNaN(date.getTime())) return '—'
    return date.toLocaleString(localeTag, {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return '—'
  }
}

function countryName(iso, localeTag) {
  const code = String(iso || '').trim().toUpperCase()
  if (!code) return '—'
  try {
    return new Intl.DisplayNames([localeTag], { type: 'region' }).of(code) || code
  } catch {
    return code
  }
}

function formatPosition(value, localeTag) {
  const number = Number(value)
  if (value == null || Number.isNaN(number)) return '—'
  return `#${number.toLocaleString(localeTag, { maximumFractionDigits: 1 })}`
}

function KpiCard({ label, value }) {
  return (
    <div className="flex h-full min-h-[88px] flex-col justify-center rounded-xl border border-zinc-200/80 bg-zinc-50/70 px-4 py-3 dark:border-white/10 dark:bg-zinc-800/45">
      <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted">{label}</p>
      <p className="mt-1.5 text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">{value}</p>
    </div>
  )
}

export default function PromptDetailSummaryModal({
  open,
  onClose,
  promptText,
  scanStartedAt,
  countryIso,
  deleted,
  visibilityPct,
  avgPosition,
  mentionedRuns,
  totalRuns,
  sourcesCount,
  competitorRows,
}) {
  const { t, localeTag } = useI18n()

  useEffect(() => {
    if (!open) return undefined
    const onKey = (event) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = previousOverflow
    }
  }, [open, onClose])

  if (!open) return null

  const visibility =
    visibilityPct != null && !Number.isNaN(Number(visibilityPct))
      ? `${Math.round(Number(visibilityPct))}%`
      : '—'
  const mentions =
    mentionedRuns != null && totalRuns != null ? `${mentionedRuns}/${totalRuns}` : '—'
  const rankedBrands = [...(competitorRows || [])].sort(
    (a, b) => (Number(b?.visibility_pct) || 0) - (Number(a?.visibility_pct) || 0),
  )
  const topBrands = rankedBrands.slice(0, 3)
  const ownBrand = rankedBrands.find((row) => row?.is_own_brand)
  if (ownBrand && !topBrands.some((row) => row === ownBrand || row?.key === ownBrand.key)) {
    topBrands.push(ownBrand)
  }

  return createPortal(
    <div
      className="fixed inset-0 z-[220] flex min-h-[100dvh] items-center justify-center overflow-y-auto bg-black/50 p-4 backdrop-blur-[2px]"
      role="presentation"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="prompt-detail-summary-title"
        className="my-auto w-full max-w-6xl overflow-hidden rounded-2xl border border-black/10 bg-white shadow-2xl dark:border-white/12 dark:bg-zinc-900"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 border-b border-black/6 px-5 py-4 dark:border-white/10 sm:px-6">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-crece-muted">
              {t('prompts.detail.summary.prompt')}
            </p>
            <h2
              id="prompt-detail-summary-title"
              className="mt-1 text-lg font-semibold leading-snug text-crece-ink dark:text-zinc-100"
            >
              {promptText}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('prompts.detail.summary.close')}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-crece-muted hover:bg-black/5 hover:text-crece-ink dark:hover:bg-white/10 dark:hover:text-zinc-100"
          >
            ✕
          </button>
        </div>

        <div className="grid grid-cols-1 border-b border-zinc-200/75 dark:border-white/10 sm:grid-cols-3">
          <div className="border-b border-zinc-200/75 px-5 py-3 dark:border-white/10 sm:border-b-0 sm:border-r">
            <p className="text-[10px] font-semibold uppercase text-crece-muted">
              {t('prompts.detail.summary.analysisDate')}
            </p>
            <p className="mt-1 text-sm font-medium text-crece-ink dark:text-zinc-100">
              {formatDate(scanStartedAt, localeTag)}
            </p>
          </div>
          <div className="border-b border-zinc-200/75 px-5 py-3 dark:border-white/10 sm:border-b-0 sm:border-r">
            <p className="text-[10px] font-semibold uppercase text-crece-muted">
              {t('prompts.detail.summary.location')}
            </p>
            <p className="mt-1 text-sm font-medium text-crece-ink dark:text-zinc-100">
              <span className="mr-1.5" aria-hidden>{countryFlagEmoji(countryIso) || '🌐'}</span>
              {countryName(countryIso, localeTag)}
            </p>
          </div>
          <div className="px-5 py-3">
            <p className="text-[10px] font-semibold uppercase text-crece-muted">
              {t('prompts.detail.summary.status')}
            </p>
            <span
              className={`mt-1 inline-flex rounded-full px-2 py-0.5 text-xs font-semibold ${
                deleted
                  ? 'bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-200'
                  : 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-200'
              }`}
            >
              {deleted ? t('prompts.detail.summary.deleted') : t('prompts.detail.summary.active')}
            </span>
          </div>
        </div>

        <div className="max-h-[min(72vh,760px)] overflow-y-auto p-5 sm:p-6">
          <p className="mb-4 text-xs text-crece-muted">{t('prompts.detail.summary.overview')}</p>
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(260px,0.85fr)_minmax(0,1.4fr)]">
            <div className="grid h-full grid-cols-2 grid-rows-2 gap-3">
              <KpiCard label={t('prompts.detail.summary.visibility')} value={visibility} />
              <KpiCard
                label={t('prompts.detail.summary.avgPosition')}
                value={formatPosition(avgPosition, localeTag)}
              />
              <KpiCard label={t('prompts.detail.summary.brandMentions')} value={mentions} />
              <KpiCard
                label={t('prompts.detail.summary.sources')}
                value={sourcesCount != null ? sourcesCount : '—'}
              />
            </div>

            <div className="overflow-hidden rounded-xl border border-zinc-200/80 dark:border-white/10">
              <div className="border-b border-zinc-200/75 px-4 py-3 dark:border-white/10">
                <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
                  {t('prompts.detail.summary.topBrands')}
                </h3>
              </div>
              {topBrands.length === 0 ? (
                <p className="px-4 py-6 text-sm text-crece-muted">{t('prompts.detail.summary.noBrands')}</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[460px] border-collapse text-sm">
                    <thead>
                      <tr className="border-b border-zinc-200/75 bg-zinc-50/85 dark:border-white/10 dark:bg-zinc-900/90">
                        <th className="w-10 px-3 py-2.5 text-left text-[10px] font-semibold uppercase text-crece-muted">#</th>
                        <th className="px-3 py-2.5 text-left text-[10px] font-semibold uppercase text-crece-muted">
                          {t('competidores.table.brand')}
                        </th>
                        <th className="w-28 px-3 py-2.5 text-right text-[10px] font-semibold uppercase text-crece-muted">
                          {t('competidores.table.visibility')}
                        </th>
                        <th className="w-28 px-3 py-2.5 text-right text-[10px] font-semibold uppercase text-crece-muted">
                          {t('competidores.table.avgPos')}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {topBrands.map((row, index) => (
                        <tr
                          key={row.key || `${row.name}-${index}`}
                          className={`border-b border-zinc-200/70 last:border-0 dark:border-white/10 ${
                            row.is_own_brand
                              ? 'bg-crece-mint-soft/70 ring-1 ring-inset ring-crece-mint/25 dark:bg-emerald-950/50 dark:ring-emerald-500/35'
                              : ''
                          }`}
                        >
                          <td className="px-3 py-3 tabular-nums text-crece-muted">{index + 1}</td>
                          <td className="px-3 py-3">
                            <div className="flex min-w-0 items-center gap-2">
                              <FaviconWithFallbacks
                                hostOrUrl={row.domain}
                                size={20}
                                className="inline-flex h-5 w-5 shrink-0 items-center justify-center overflow-hidden"
                                imgClassName="h-5 w-5 object-contain"
                                fallback={
                                  <span className="text-[10px] font-bold text-crece-muted">
                                    {(row.name || '?').slice(0, 1).toUpperCase()}
                                  </span>
                                }
                              />
                              <span className="truncate font-semibold text-crece-ink dark:text-zinc-100">{row.name}</span>
                            </div>
                          </td>
                          <td className="px-3 py-3 text-right font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
                            {row.visibility_pct != null ? `${Math.round(Number(row.visibility_pct))}%` : '—'}
                          </td>
                          <td className="px-3 py-3 text-right font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
                            {formatPosition(row.avg_position, localeTag)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  )
}

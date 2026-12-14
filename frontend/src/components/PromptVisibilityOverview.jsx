import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { providerLabels, providerQuickSummarySubtitles } from '../api'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'
import { GeoTooltip, GeoTooltipTitle } from './GeoTooltip.jsx'
import LoadingQuipRotator from './LoadingQuipRotator.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import {
  computeVisibilityVsPreviousAnalysis,
  DashboardKpiIcon,
  IconKpiBarChart,
  IconKpiTarget,
  IconKpiWave,
  providerMentionBadgeClasses,
  VisibilityDonut,
  VisibilityHistoryChart,
} from './VisibilityCharts.jsx'
import {
  computeProviderRunStats,
  formatAvgPosDisplay,
  sortedProviderEntries,
} from '../utils/promptMetrics.js'

const PROVIDER_SORT_ORDER = ['chatgpt', 'aioverview', 'gemini', 'perplexity', 'bingaimode', 'copilot', 'aimode', 'claude']

function providerOrder(a, b) {
  const ia = PROVIDER_SORT_ORDER.indexOf(a)
  const ib = PROVIDER_SORT_ORDER.indexOf(b)
  if (ia === -1 && ib === -1) return (a || '').localeCompare(b || '')
  if (ia === -1) return 1
  if (ib === -1) return -1
  return ia - ib
}

function formatShortDate(iso, localeTag) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleDateString(localeTag, { day: '2-digit', month: 'short', year: 'numeric' })
  } catch {
    return '—'
  }
}

export default function PromptVisibilityOverview({
  promptText,
  visibilityPct,
  trendPoints,
  trendLoading,
  promptAgg,
  sourcesCount,
  byProvider,
  brandDisplayName,
  brandDomain,
  currentScanId,
  scanStartedAt,
  headerAction,
}) {
  const { t, localeTag } = useI18n()
  const kpiStackRef = useRef(null)
  const [kpiStackPx, setKpiStackPx] = useState(null)

  const visibilityValue =
    visibilityPct != null && !Number.isNaN(Number(visibilityPct)) ? Number(visibilityPct) : promptAgg?.pct

  const evolutionDateLabel = scanStartedAt
    ? formatShortDate(scanStartedAt, localeTag)
    : '—'

  const visibilityVsPrevious = useMemo(() => {
    const raw = computeVisibilityVsPreviousAnalysis({
      visibilityHistory: trendPoints,
      currentPct: visibilityValue,
      currentScanId,
      scanStartedIso: scanStartedAt,
    })
    if (!raw) return null
    const fmtPct = (n) =>
      Number(n).toLocaleString(localeTag, { minimumFractionDigits: 1, maximumFractionDigits: 1 })
    return { ...raw, prevLabel: fmtPct(raw.prev), nowLabel: fmtPct(raw.now) }
  }, [trendPoints, visibilityValue, currentScanId, scanStartedAt, localeTag])

  const providerCards = useMemo(() => {
    return sortedProviderEntries(byProvider)
      .map(([prov, runs]) => [prov, computeProviderRunStats(runs)])
      .sort((a, b) => providerOrder(a[0], b[0]))
  }, [byProvider])

  const sortedTrend = useMemo(() => {
    if (!trendPoints?.length) return []
    return [...trendPoints].sort((a, b) => new Date(a.started_at || 0) - new Date(b.started_at || 0))
  }, [trendPoints])

  const seriesSubtitle = t('prompts.detail.trendSeriesLabel', {
    n: Math.min(sortedTrend.length || 1, 12),
  })

  useLayoutEffect(() => {
    const el = kpiStackRef.current
    if (!el) return undefined
    const measure = () => {
      const h = Math.round(el.getBoundingClientRect().height)
      if (h > 48) setKpiStackPx(h)
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [promptAgg?.avgPos, promptAgg?.mentionedRuns, promptAgg?.totalRuns, sourcesCount, trendLoading])

  return (
    <div className="space-y-5">
      <div className="crece-card overflow-visible p-5 sm:p-6 lg:p-7">
        <div className="flex flex-col gap-3 px-0 pb-5 sm:flex-row sm:items-start sm:justify-between sm:pb-6 border-b border-gray-100 dark:border-white/10 mb-5 sm:mb-6">
          <p className="min-w-0 text-lg sm:text-xl text-crece-ink dark:text-zinc-100 leading-relaxed">
            <span className="font-semibold text-crece-muted dark:text-zinc-400">{t('prompts.detail.promptLabel')} </span>
            <span className="font-semibold">{promptText}</span>
          </p>
          {headerAction ? <div className="shrink-0">{headerAction}</div> : null}
        </div>

        <div className="grid grid-cols-1 gap-6 lg:gap-8 xl:grid-cols-[190px_minmax(0,1fr)] xl:items-start">
          <div className="flex flex-col items-center xl:items-start">
            <h2 className="flex flex-wrap items-center justify-center xl:justify-start gap-x-2 gap-y-2 text-xs font-semibold uppercase tracking-wide text-crece-muted">
              <GeoTooltip
                label={`${t('common.readExplanation')} — ${t('dashboard.visibilityHelpTitle')}`}
                triggerContent={t('prompts.detail.kpiVisibilityLabel')}
                buttonClassName="shrink-0 text-xs font-semibold uppercase tracking-wide text-crece-muted"
              >
                <GeoTooltipTitle>{t('dashboard.visibilityHelpTitle')}</GeoTooltipTitle>
                <p>{t('dashboard.visibilityHelpP1')}</p>
                <p>{t('dashboard.visibilityHelpP2')}</p>
              </GeoTooltip>
            </h2>
            <div className="mt-2">
              <VisibilityDonut
                value={visibilityValue}
                brandName={brandDisplayName || t('dashboard.yourBrand')}
              />
            </div>
            {visibilityVsPrevious ? (
              <p
                className={`text-xs sm:text-sm text-center xl:text-left mt-3 max-w-[240px] leading-snug ${visibilityVsPrevious.colorClass}`}
              >
                <span className="font-semibold">
                  {t('dashboard.vsPreviousAnalysisLine', { delta: visibilityVsPrevious.deltaLabel })}
                </span>
                <span className="block text-[11px] text-crece-muted font-normal mt-0.5">
                  {t('dashboard.vsPreviousAnalysisSub', {
                    prev: visibilityVsPrevious.prevLabel,
                    now: visibilityVsPrevious.nowLabel,
                  })}
                </span>
              </p>
            ) : null}
          </div>

          <div className="flex min-w-0 flex-col gap-6 sm:flex-row sm:items-start lg:gap-8">
            <div className="min-w-0 flex-1 overflow-visible">
              {trendLoading ? (
                <div className="rounded-xl bg-gradient-to-b from-crece-mint-soft/40 to-white p-6 min-h-[200px] flex items-center justify-center border border-black/[0.04] dark:from-emerald-950/35 dark:to-zinc-900 dark:border-white/10">
                  <LoadingQuipRotator className="text-center max-w-sm text-sm text-crece-muted" intervalMs={3000} />
                </div>
              ) : (
                <VisibilityHistoryChart
                  points={trendPoints}
                  fallbackPct={visibilityValue}
                  fallbackDateLabel={evolutionDateLabel}
                  brandDisplayName={brandDisplayName || t('dashboard.yourBrand')}
                  brandDomain={brandDomain}
                  metricsStackHeightPx={kpiStackPx}
                  seriesSubtitle={seriesSubtitle}
                />
              )}
            </div>

            <div
              ref={kpiStackRef}
              className="grid w-full shrink-0 grid-cols-1 gap-2 content-start sm:w-[13.75rem]"
            >
              <div className="flex flex-col justify-between gap-1.5 rounded-xl border border-gray-100 bg-gray-50/70 px-3.5 py-3 dark:border-white/10 dark:bg-zinc-800/40">
                <div className="flex items-start justify-between gap-2">
                  <p className="min-w-0 flex-1 text-[10px] font-semibold uppercase leading-tight tracking-wide text-crece-muted">
                    {t('dashboard.avgPosition')}
                  </p>
                  <DashboardKpiIcon>
                    <IconKpiBarChart />
                  </DashboardKpiIcon>
                </div>
                <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
                  {formatAvgPosDisplay(promptAgg?.avgPos)}
                </p>
              </div>
              <div className="flex flex-col justify-between gap-1.5 rounded-xl border border-gray-100 bg-gray-50/70 px-3.5 py-3 dark:border-white/10 dark:bg-zinc-800/40">
                <div className="flex items-start justify-between gap-2">
                  <p className="min-w-0 flex-1 text-[10px] font-semibold uppercase leading-tight tracking-wide text-crece-muted">
                    {t('prompts.detail.kpiWithBrandLabel')}
                  </p>
                  <DashboardKpiIcon>
                    <IconKpiWave />
                  </DashboardKpiIcon>
                </div>
                <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
                  {promptAgg ? `${promptAgg.mentionedRuns}` : '—'}
                  {promptAgg?.totalRuns != null ? (
                    <span className="text-sm font-semibold text-crece-muted">/{promptAgg.totalRuns}</span>
                  ) : null}
                </p>
              </div>
              <div className="flex flex-col justify-between gap-1.5 rounded-xl border border-gray-100 bg-gray-50/70 px-3.5 py-3 dark:border-white/10 dark:bg-zinc-800/40">
                <div className="flex items-start justify-between gap-2">
                  <p className="min-w-0 flex-1 text-[10px] font-semibold uppercase leading-tight tracking-wide text-crece-muted">
                    {t('dashboard.sourcesNamingBrand')}
                  </p>
                  <DashboardKpiIcon>
                    <IconKpiTarget />
                  </DashboardKpiIcon>
                </div>
                <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
                  {sourcesCount != null ? sourcesCount : '—'}
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>

      {providerCards.length > 0 ? (
        <div className="crece-card p-4 sm:p-5">
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
            {providerCards.map(([prov, stats]) => (
              <div
                key={prov}
                className="rounded-xl border border-gray-100 bg-white px-3 py-3 shadow-sm dark:bg-zinc-900/60 dark:border-zinc-700/60"
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0 flex items-center gap-2.5">
                    <LlmProviderIcon provider={prov} size="sm" />
                    <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100 truncate">
                      {providerLabels[prov] || prov}
                    </p>
                  </div>
                  <span className={providerMentionBadgeClasses(stats.mentioned, stats.total)}>
                    {stats.mentioned}/{stats.total}
                  </span>
                </div>
                <p className="text-[11px] text-crece-muted mt-2 leading-snug">
                  {(() => {
                    const subKey = `dashboard.providerSubtitles.${prov}`
                    const tr = t(subKey)
                    return tr !== subKey ? tr : providerQuickSummarySubtitles[prov] || t('dashboard.mentions')
                  })()}
                </p>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  )
}

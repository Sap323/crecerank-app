import { useState, useLayoutEffect, useMemo } from 'react'
import { Link, useSearchParams, useOutletContext } from 'react-router-dom'
import { getPanel } from '../api'
import CompetitorsTable from '../components/CompetitorsTable.jsx'
import FaviconWithFallbacks from '../components/FaviconWithFallbacks.jsx'
import { GeoTooltip, GeoTooltipTitle } from '../components/GeoTooltip.jsx'
import { buildCompetitorRows, domainFromBrandUrl } from '../utils/competitors.js'
import { readScanBundle, writeScanBundlePatch } from '../utils/scanBundleCache.js'
import {
  useAnalysisProviderCacheKey,
  useEffectiveViewProviders,
} from '../hooks/useAnalysisProviderCacheKey.js'
import { useI18n } from '../i18n/I18nContext.jsx'
import PageLoadingSplash from '../components/PageLoadingSplash.jsx'
import { usePromptSet } from '../context/PromptSetContext.jsx'
import { searchParamsKeepingPromptSet } from '../utils/promptSetStorage.js'

function formatScanOptionLabel(startedAt, visibilityPct, localeTag, noDateLabel) {
  let dateStr = noDateLabel
  if (startedAt) {
    try {
      dateStr = new Date(startedAt).toLocaleString(localeTag, {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    } catch {
      /* ignore */
    }
  }
  const v =
    visibilityPct != null && !Number.isNaN(Number(visibilityPct))
      ? `${Number(visibilityPct) % 1 === 0 ? Math.round(Number(visibilityPct)) : Number(visibilityPct).toFixed(1)}%`
      : '—'
  return `${dateStr} · ${v}`
}

function OwnBrandSummaryTable({ row, localeTag, t }) {
  const visibility =
    row?.visibility_pct != null && !Number.isNaN(Number(row.visibility_pct))
      ? `${Math.round(Number(row.visibility_pct))}%`
      : '—'
  const averagePosition =
    row?.avg_position != null && !Number.isNaN(Number(row.avg_position))
      ? `#${Number(row.avg_position).toLocaleString(localeTag, { maximumFractionDigits: 1 })}`
      : '—'
  return (
    <div className="overflow-x-auto rounded-xl border border-zinc-200/80 dark:border-white/10">
      <table className="w-full min-w-[520px] border-collapse text-sm">
        <thead>
          <tr className="border-b border-zinc-200/75 bg-zinc-50/85 dark:border-white/10 dark:bg-zinc-900/90">
            <th className="w-12 px-3 py-3 text-left text-[11px] font-medium uppercase text-crece-muted">#</th>
            <th className="px-3 py-3 text-left text-[11px] font-medium uppercase text-crece-muted">
              {t('competidores.table.brand')}
            </th>
            <th className="w-36 px-4 py-3 text-right text-[11px] font-medium uppercase text-crece-muted">
              {t('competidores.table.visibility').toLocaleUpperCase(localeTag)}
            </th>
            <th className="w-40 px-4 py-3 text-right text-[11px] font-medium uppercase text-crece-muted">
              {t('competidores.table.avgPos')}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr className="bg-crece-mint-soft/70 ring-1 ring-inset ring-crece-mint/25 dark:bg-emerald-950/50 dark:ring-emerald-500/35">
            <td className="px-3 py-4 tabular-nums text-crece-muted">1</td>
            <td className="px-3 py-4">
              <div className="flex min-w-0 items-center gap-2.5">
                <FaviconWithFallbacks
                  hostOrUrl={row?.domain}
                  size={24}
                  className="inline-flex h-6 w-6 shrink-0 items-center justify-center overflow-hidden"
                  imgClassName="h-6 w-6 object-contain"
                  fallback={
                    <span className="text-xs font-bold text-crece-muted">
                      {(row?.name || '?').slice(0, 1).toUpperCase()}
                    </span>
                  }
                />
                <span className="truncate font-semibold text-crece-ink dark:text-zinc-100">{row?.name || '—'}</span>
              </div>
            </td>
            <td className="px-4 py-4 text-right font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
              {visibility}
            </td>
            <td className="px-4 py-4 text-right font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
              {averagePosition}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  )
}

export default function Competidores() {
  const { user } = useOutletContext() || {}
  const { t, localeTag } = useI18n()
  const [data, setData] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [sortBy, setSortBy] = useState('visibility')
  const [sortDesc, setSortDesc] = useState(true)
  const [showOwnBrandOnly, setShowOwnBrandOnly] = useState(false)
  const [searchParams, setSearchParams] = useSearchParams()
  const selectedScanId = searchParams.get('scan_id')?.trim() || null
  const { promptSet } = usePromptSet()
  const providerCacheKey = useAnalysisProviderCacheKey(selectedScanId)
  const effectiveViewProviders = useEffectiveViewProviders(selectedScanId)
  const panelViewProviders = effectiveViewProviders.length > 0 ? effectiveViewProviders : null

  const onScanSelectChange = (scanId) => {
    setSearchParams(searchParamsKeepingPromptSet(searchParams, { scanId: scanId || '' }), { replace: true })
  }

  // Misma caché en memoria que Dashboard/Prompts: al volver desde otra ruta no repetimos splash si el panel ya está guardado.
  useLayoutEffect(() => {
    let cancelled = false
    const timeout = setTimeout(() => {
      if (!cancelled) setLoading(false)
    }, 30000)

    const cached = readScanBundle(selectedScanId, providerCacheKey)
    if (cached?.panel) {
      setData(cached.panel)
      setLoadError(null)
      setLoading(false)
    } else {
      setLoading(true)
      setData(null)
    }

    setLoadError(null)
    getPanel(selectedScanId, panelViewProviders)
      .then((d) => {
        if (!cancelled) {
          setLoadError(null)
          setData(d || null)
          writeScanBundlePatch(selectedScanId, { panel: d }, providerCacheKey)
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setData(null)
          setLoadError(e?.message || t('competidores.loadError'))
        }
      })
      .finally(() => {
        clearTimeout(timeout)
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
      clearTimeout(timeout)
    }
  }, [selectedScanId, providerCacheKey, panelViewProviders, promptSet, t])

  const toggleSort = (key) => {
    if (sortBy === key) setSortDesc((d) => !d)
    else setSortBy(key)
  }

  const competitorRows = useMemo(() => buildCompetitorRows(data, sortBy, sortDesc), [data, sortBy, sortDesc])
  const ownBrandRow =
    competitorRows.find(
      (row) =>
        row.is_own_brand ||
        row.name === 'Tu marca' ||
        (data?.brand_display_name && row.name === data.brand_display_name),
    ) || {
      name: data?.brand_display_name || t('dashboard.yourBrand'),
      domain: domainFromBrandUrl(data?.brand_url || data?.summary?.brand_url),
      visibility_pct: data?.visibility_pct ?? null,
      avg_position: data?.summary?.avg_position ?? null,
      is_own_brand: true,
    }

  if (loading) {
    return (
      <PageLoadingSplash
        ariaLabel={t('competidores.loadingAria')}
        title={t('competidores.loadingTitle')}
      />
    )
  }
  if (!data && loadError) {
    return (
      <div className="max-w-xl mx-auto py-8 px-4 space-y-3">
        <p className="text-crece-ink dark:text-zinc-100 font-semibold">{t('competidores.loadErrorTitle')}</p>
        <p className="text-sm text-crece-muted whitespace-pre-wrap break-words">{loadError}</p>
        <Link to="/dashboard" className="inline-block text-sm font-semibold text-crece-ink underline">
          {t('competidores.backDashboard')}
        </Link>
      </div>
    )
  }
  if (!data) {
    return (
      <div className="text-crece-muted py-8">
        {t('dashboard.noData')}
      </div>
    )
  }

  const scanOptions = Array.isArray(data.completed_scans_select) ? data.completed_scans_select : []
  const selectValue =
    selectedScanId && scanOptions.some((s) => s.scan_id === selectedScanId) ? selectedScanId : ''

  return (
    <div className="w-full max-w-[1400px] mx-auto space-y-6 sm:space-y-8 text-crece-ink">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 flex-1">
          <h1 className="text-xl sm:text-2xl font-bold text-crece-ink tracking-tight mb-1">{t('competidores.title')}</h1>
          <p className="text-crece-muted text-sm sm:text-base max-w-2xl">{t('competidores.subtitle')}</p>
          {selectedScanId && data.scan_id && data.scan_id !== selectedScanId ? (
            <p className="mt-2 text-sm text-amber-800 bg-amber-50 border border-amber-200/80 rounded-xl px-3 py-2 inline-block">
              {t('dashboard.scanNotFound')}
            </p>
          ) : null}
          {selectedScanId && data.scan_id === selectedScanId ? (
            <p className="mt-2 text-sm text-crece-muted">
              {t('dashboard.viewingOldPrefix')}{' '}
              <strong className="text-crece-ink">{t('dashboard.viewingOldStrong')}</strong>
              {t('dashboard.viewingOldSuffix')}{' '}
              <Link to="/competidores" className="font-semibold text-crece-ink underline-offset-2 hover:underline">
                {t('dashboard.viewLatest')}
              </Link>
            </p>
          ) : null}
        </div>
        {scanOptions.length > 0 ? (
          <div className="flex w-full shrink-0 flex-col gap-2 sm:w-auto sm:min-w-[min(100%,20rem)] lg:items-end">
            <label
              htmlFor="competidores-scan-filter"
              className="text-xs font-semibold text-crece-muted dark:text-zinc-400 lg:text-right"
            >
              {t('prompts.scanLabel')}
            </label>
            <select
              id="competidores-scan-filter"
              value={selectValue}
              onChange={(e) => onScanSelectChange(e.target.value)}
              className="w-full max-w-md rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15 dark:text-zinc-100 lg:ml-auto"
            >
              <option value="">{t('prompts.scanDefault')}</option>
              {scanOptions.map((s) => (
                <option key={s.scan_id} value={s.scan_id}>
                  {formatScanOptionLabel(s.started_at, s.visibility_pct, localeTag, t('dashboard.noDate'))}
                </option>
              ))}
            </select>
          </div>
        ) : null}
      </div>

      <div className="crece-card p-6 sm:p-8 min-h-[320px] flex flex-col">
        <div className="flex flex-wrap items-start justify-between gap-4 mb-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="flex flex-wrap items-center gap-2 text-lg font-semibold text-crece-ink">
              {t('competidores.sectionTitle')}
              <GeoTooltip label={t('competidores.tooltipLabel')}>
                <GeoTooltipTitle>{t('competidores.tooltipTitle')}</GeoTooltipTitle>
                <p>{t('competidores.tooltipP1')}</p>
                <p>{t('competidores.tooltipP2')}</p>
              </GeoTooltip>
            </h2>
            {user?.is_platform_admin ? (
              <button
                type="button"
                onClick={() => setShowOwnBrandOnly((current) => !current)}
                aria-pressed={showOwnBrandOnly}
                className={`rounded-lg border px-3 py-1.5 text-xs font-semibold shadow-sm transition-colors ${
                  showOwnBrandOnly
                    ? 'border-crece-mint bg-crece-mint-soft text-crece-ink dark:border-crece-mint/60 dark:bg-emerald-950/60 dark:text-emerald-100'
                    : 'border-zinc-200 bg-white text-crece-ink hover:border-crece-mint hover:bg-crece-mint-soft dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:border-crece-mint/60 dark:hover:bg-emerald-950/50'
                }`}
              >
                {showOwnBrandOnly ? t('competidores.viewCompetitors') : t('competidores.viewOwnBrandOnly')}
              </button>
            ) : null}
          </div>
          <Link
            to="/dashboard"
            className="shrink-0 text-sm font-semibold text-crece-ink underline-offset-2 hover:underline"
          >
            {t('competidores.backLink')}
          </Link>
        </div>
        {showOwnBrandOnly ? (
          <OwnBrandSummaryTable row={ownBrandRow} localeTag={localeTag} t={t} />
        ) : competitorRows.length === 0 ? (
          <p className="text-sm text-crece-muted">{t('competidores.empty')}</p>
        ) : (
          <CompetitorsTable
            rows={competitorRows}
            sortBy={sortBy}
            sortDesc={sortDesc}
            onToggleSort={toggleSort}
            brandDisplayName={data?.brand_display_name}
          />
        )}
        {!showOwnBrandOnly ? <p className="text-xs text-crece-muted mt-4">{t('competidores.footnote')}</p> : null}
      </div>
    </div>
  )
}

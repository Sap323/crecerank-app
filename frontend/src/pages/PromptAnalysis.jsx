import { useState, useEffect, useLayoutEffect, useMemo } from 'react'
import { Link, useOutletContext, useParams, useSearchParams } from 'react-router-dom'
import {
  adminRecalculatePromptBrandMentions,
  getPromptsRaw,
  getSources,
  getPanel,
  getPromptVisibilityHistory,
} from '../api'
import PageLoadingSplash from '../components/PageLoadingSplash.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import { GeoTooltip, GeoTooltipTitle } from '../components/GeoTooltip.jsx'
import CompetitorsTable from '../components/CompetitorsTable.jsx'
import { DashboardTopRelevantSources } from '../components/PromptInsightCards.jsx'
import PromptVisibilityOverview from '../components/PromptVisibilityOverview.jsx'
import PromptDetailExtrasCards from '../components/PromptDetailExtrasCards.jsx'
import { PromptRunDetailModal } from '../components/PromptRunDetailModal.jsx'
import { PromptRunsTable } from '../components/PromptRunsTable.jsx'
import PromptDetailSummaryModal from '../components/PromptDetailSummaryModal.jsx'
import ArrowLink from '../components/ArrowLink.jsx'
import {
  computePromptAggregateStats,
} from '../utils/promptMetrics.js'
import { buildCompetitorRows, domainFromBrandUrl } from '../utils/competitors.js'
import { readScanBundle, writeScanBundlePatch } from '../utils/scanBundleCache.js'
import { useAnalysisProviderCacheKey, useEffectiveViewProviders } from '../hooks/useAnalysisProviderCacheKey.js'
import { usePromptSet } from '../context/PromptSetContext.jsx'
import { searchParamsKeepingPromptSet } from '../utils/promptSetStorage.js'

function formatScanOptionLabel(startedAt, visibilityPct, localeTag, noDateLabel, { live = false, liveLabel = '' } = {}) {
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
  const suffix = live && liveLabel ? ` · ${liveLabel}` : ''
  return `${dateStr} · ${v}${suffix}`
}

export default function PromptAnalysis() {
  const { t, localeTag } = useI18n()
  const { user } = useOutletContext() || {}
  const { promptId } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const scanId = searchParams.get('scan_id')?.trim() || null
  const providerCacheKey = useAnalysisProviderCacheKey(scanId)
  const effectiveViewProviders = useEffectiveViewProviders(scanId)
  const panelViewProviders = effectiveViewProviders.length > 0 ? effectiveViewProviders : null
  const { promptSet } = usePromptSet()

  const onScanSelectChange = (nextScanId) => {
    setSearchParams(searchParamsKeepingPromptSet(searchParams, { scanId: nextScanId || '' }), { replace: true })
  }

  const [promptsData, setPromptsData] = useState(null)
  const [sourcesPayload, setSourcesPayload] = useState(null)
  const [panelData, setPanelData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const [detail, setDetail] = useState(null)
  const [trendData, setTrendData] = useState(null)
  const [trendLoading, setTrendLoading] = useState(true)
  const [compSortBy, setCompSortBy] = useState('visibility')
  const [compSortDesc, setCompSortDesc] = useState(true)
  const [adminRecalcBusy, setAdminRecalcBusy] = useState(false)
  const [adminRecalcMsg, setAdminRecalcMsg] = useState(null)
  const [adminRecalcErr, setAdminRecalcErr] = useState(false)
  const [summaryOpen, setSummaryOpen] = useState(false)

  useLayoutEffect(() => {
    let cancelled = false
    setLoadError(null)
    const cached = readScanBundle(scanId, providerCacheKey)
    const cacheMatches =
      cached?.panel &&
      cached?.sources != null &&
      cached?.promptsRaw != null &&
      (!scanId || !cached.panel.scan_id || cached.panel.scan_id === scanId)
    if (cacheMatches) {
      setPromptsData(cached.promptsRaw)
      setSourcesPayload(cached.sources)
      setPanelData(cached.panel)
      setLoading(false)
    } else {
      setLoading(true)
    }

    Promise.all([
      getPromptsRaw(scanId, panelViewProviders),
      getSources(scanId, providerCacheKey).catch(() => ({
        scan_id: scanId,
        sources: [],
        by_prompt: [],
      })),
      getPanel(scanId, panelViewProviders),
    ])
      .then(([p, src, pan]) => {
        if (cancelled) return
        setPromptsData(p)
        setSourcesPayload(src)
        setPanelData(pan)
        writeScanBundlePatch(scanId, { promptsRaw: p, sources: src, panel: pan }, providerCacheKey)
      })
      .catch((e) => {
        if (!cancelled) {
          setLoadError(e?.message || t('prompts.detail.loadErrorGeneric'))
          setPromptsData(null)
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scanId, providerCacheKey, panelViewProviders, promptSet, t])

  useEffect(() => {
    const live = Boolean(panelData?.scan_live || promptsData?.scan_live)
    if (!live) return undefined
    const id = window.setInterval(() => {
      if (document.visibilityState === 'hidden') return
      Promise.all([
        getPromptsRaw(scanId, panelViewProviders),
        getSources(scanId, providerCacheKey).catch(() => null),
        getPanel(scanId, panelViewProviders),
      ])
        .then(([p, src, pan]) => {
          setPromptsData(p)
          if (src) setSourcesPayload(src)
          setPanelData(pan)
          writeScanBundlePatch(scanId, { promptsRaw: p, sources: src || undefined, panel: pan }, providerCacheKey)
        })
        .catch(() => {})
    }, 2500)
    return () => window.clearInterval(id)
  }, [panelData?.scan_live, promptsData?.scan_live, scanId, providerCacheKey, panelViewProviders])

  /** Variaciones y panel pueden cambiar en Perfil u otra pestaña: refrescar sin bloquear la UI. */
  useEffect(() => {
    const reload = () => {
      Promise.all([
        getPromptsRaw(scanId, panelViewProviders),
        getSources(scanId, providerCacheKey).catch(() => null),
        getPanel(scanId, panelViewProviders),
      ])
        .then(([p, src, pan]) => {
          setPromptsData(p)
          if (src) setSourcesPayload(src)
          setPanelData(pan)
          setLoadError(null)
          writeScanBundlePatch(scanId, { promptsRaw: p, sources: src || undefined, panel: pan }, providerCacheKey)
        })
        .catch(() => {
          /* conservar datos previos si falla el refresco en segundo plano */
        })
    }
    const onVis = () => {
      if (document.visibilityState === 'visible') reload()
    }
    const onBrandCfg = () => reload()
    document.addEventListener('visibilitychange', onVis)
    window.addEventListener('crece-brand-config-changed', onBrandCfg)
    window.addEventListener('crece-analysis-provider-changed', onBrandCfg)
    return () => {
      document.removeEventListener('visibilitychange', onVis)
      window.removeEventListener('crece-brand-config-changed', onBrandCfg)
      window.removeEventListener('crece-analysis-provider-changed', onBrandCfg)
    }
  }, [scanId, providerCacheKey, panelViewProviders])

  useEffect(() => {
    if (!promptId) return undefined
    let cancelled = false
    setTrendLoading(true)
    getPromptVisibilityHistory(promptId, { limit: 36 })
      .then((d) => {
        if (!cancelled) setTrendData(d)
      })
      .catch(() => {
        if (!cancelled) setTrendData(null)
      })
      .finally(() => {
        if (!cancelled) setTrendLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [promptId, scanId, providerCacheKey])

  const panelRow = useMemo(() => {
    const rows = panelData?.results_by_prompt || []
    return rows.find((r) => r.prompt_id === promptId) || null
  }, [panelData, promptId])

  const block = useMemo(() => {
    const list = promptsData?.prompts || []
    const found = list.find((b) => b.prompt_id === promptId) || null
    if (found) return found
    if (!panelRow) return null
    return {
      prompt_id: promptId,
      prompt_text: panelRow.prompt_text || '',
      by_provider: {},
    }
  }, [promptsData, promptId, panelRow])

  const variations = useMemo(() => promptsData?.variations || [], [promptsData?.variations])
  const countryIso = promptsData?.country_iso || ''

  const sourcesForPrompt = useMemo(() => {
    const blocks = sourcesPayload?.by_prompt || []
    const b = blocks.find((x) => x.prompt_id === promptId)
    return Array.isArray(b?.sources) ? b.sources : []
  }, [sourcesPayload, promptId])

  const promptAgg = useMemo(
    () => (block ? computePromptAggregateStats(block.by_provider) : null),
    [block],
  )

  const brandDomain = domainFromBrandUrl(panelData?.brand_url)
  const scanStartedAt = panelData?.scan_started_at || promptsData?.scan_started_at

  const toggleCompSort = (key) => {
    if (compSortBy === key) setCompSortDesc((d) => !d)
    else setCompSortBy(key)
  }

  const competitorPanelInput = useMemo(() => {
    const base = panelData || {}
    const per = panelRow?.competitors
    if (Array.isArray(per) && per.length > 0) {
      return {
        ...base,
        competitors: per,
        visibility_pct: panelRow.visibility_pct ?? base.visibility_pct,
      }
    }
    return base
  }, [panelData, panelRow])

  const competitorRows = useMemo(
    () => buildCompetitorRows(competitorPanelInput, compSortBy, compSortDesc),
    [competitorPanelInput, compSortBy, compSortDesc],
  )
  const promptSummaryBrandRows = useMemo(() => {
    const brandName = panelData?.brand_display_name || t('dashboard.yourBrand')
    const ownIndex = competitorRows.findIndex(
      (row) =>
        row?.is_own_brand ||
        row?.name === 'Tu marca' ||
        (panelData?.brand_display_name && row?.name === panelData.brand_display_name),
    )
    if (ownIndex >= 0) {
      return competitorRows.map((row, index) =>
        index === ownIndex ? { ...row, is_own_brand: true } : row,
      )
    }
    return [
      ...competitorRows,
      {
        key: `own-brand-${promptId}`,
        name: brandName,
        domain: domainFromBrandUrl(panelData?.brand_url),
        visibility_pct: panelRow?.visibility_pct ?? promptAgg?.pct ?? null,
        avg_position: panelRow?.avg_position ?? promptAgg?.avgPos ?? null,
        is_own_brand: true,
      },
    ]
  }, [competitorRows, panelData?.brand_display_name, panelData?.brand_url, panelRow, promptAgg, promptId, t])
  const mentionBrands = useMemo(
    () =>
      promptSummaryBrandRows
        .filter((row) => String(row?.name || '').trim())
        .map((row) => ({
          name: row.name,
          domain: row.domain,
          isOwnBrand: row.is_own_brand,
          aliases: row.is_own_brand
            ? [...variations, panelData?.brand_display_name].filter(Boolean)
            : [row.name],
        })),
    [promptSummaryBrandRows, variations, panelData?.brand_display_name],
  )

  const previewRowCount = 5
  const completedScanOptions = Array.isArray(panelData?.completed_scans_select)
    ? panelData.completed_scans_select
    : []
  const liveScanId = panelData?.scan_live
    ? panelData.scan_id
    : promptsData?.scan_live
      ? promptsData.scan_id
      : null
  const scanOptions = useMemo(() => {
    const list = [...completedScanOptions]
    if (liveScanId && !list.some((s) => s.scan_id === liveScanId)) {
      list.unshift({
        scan_id: liveScanId,
        started_at: panelData?.scan_started_at || promptsData?.scan_started_at || null,
        visibility_pct: panelData?.visibility_pct ?? null,
        live: true,
      })
    }
    return list
  }, [
    completedScanOptions,
    liveScanId,
    panelData?.scan_started_at,
    panelData?.visibility_pct,
    promptsData?.scan_started_at,
  ])
  const loadedScanId = panelData?.scan_id || promptsData?.scan_id || null
  const scanIdIsLoaded = Boolean(scanId) && (scanId === loadedScanId || scanOptions.some((s) => s.scan_id === scanId))
  const effectiveScanId = scanIdIsLoaded ? scanId : liveScanId || loadedScanId || scanOptions[0]?.scan_id || null
  const scanSelectValue = effectiveScanId || ''
  const competitorsAllHref = effectiveScanId
    ? `/competidores?scan_id=${encodeURIComponent(effectiveScanId)}`
    : '/competidores'
  const backHref = effectiveScanId
    ? `/prompts?scan_id=${encodeURIComponent(effectiveScanId)}`
    : '/prompts'

  useEffect(() => {
    if (loading || loadError || !effectiveScanId) return
    if (scanId === effectiveScanId) return
    setSearchParams(searchParamsKeepingPromptSet(searchParams, { scanId: effectiveScanId }), { replace: true })
  }, [loading, loadError, scanId, effectiveScanId, searchParams, setSearchParams])

  if (loading) {
    return (
      <PageLoadingSplash
        ariaLabel={t('prompts.detail.loadingAria')}
        title={t('prompts.detail.loadingTitle')}
      />
    )
  }
  if (loadError) {
    return (
      <div className="max-w-lg py-8 space-y-3 px-1">
        <p className="text-crece-ink font-semibold">{t('prompts.detail.loadErrorTitle')}</p>
        <p className="text-sm text-crece-muted">{loadError}</p>
        <Link to={backHref} className="text-sm font-semibold text-crece-ink underline">
          {t('prompts.detail.backToPrompts')}
        </Link>
      </div>
    )
  }
  if (!block) {
    return (
      <div className="max-w-lg py-8 space-y-3 px-1">
        <p className="text-crece-ink font-semibold">{t('prompts.detail.notFoundTitle')}</p>
        <Link to={backHref} className="text-sm font-semibold text-crece-ink underline">
          {t('prompts.detail.backToPrompts')}
        </Link>
      </div>
    )
  }

  const visibilityFromPanel = panelRow?.visibility_pct

  const showAdminRecalc = Boolean(user?.actor_is_platform_admin)

  const runAdminRecalc = async () => {
    if (!effectiveScanId || !promptId || adminRecalcBusy) return
    setAdminRecalcBusy(true)
    setAdminRecalcMsg(null)
    setAdminRecalcErr(false)
    try {
      const out = await adminRecalculatePromptBrandMentions(effectiveScanId, promptId)
      const model = out?.openai_analytics_model ? ` (${out.openai_analytics_model})` : ''
      setAdminRecalcMsg(`${t('prompts.detail.adminRecalcBrandDone')}${model}`)
      const [p, src, pan] = await Promise.all([
        getPromptsRaw(effectiveScanId, panelViewProviders),
        getSources(effectiveScanId, providerCacheKey),
        getPanel(effectiveScanId, panelViewProviders),
      ])
      setPromptsData(p)
      setSourcesPayload(src)
      setPanelData(pan)
      writeScanBundlePatch(effectiveScanId, { promptsRaw: p, sources: src, panel: pan }, providerCacheKey)
      setTrendLoading(true)
      getPromptVisibilityHistory(promptId, { limit: 36 })
        .then((d) => setTrendData(d))
        .catch(() => setTrendData(null))
        .finally(() => setTrendLoading(false))
    } catch (e) {
      setAdminRecalcErr(true)
      setAdminRecalcMsg(e?.message || t('prompts.detail.adminRecalcBrandErr'))
    } finally {
      setAdminRecalcBusy(false)
    }
  }

  return (
    <div className="w-full max-w-[1400px] mx-auto space-y-6 pb-10">
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <Link
          to={backHref}
          className="font-semibold text-crece-muted hover:text-crece-ink underline-offset-2 hover:underline dark:text-zinc-400 dark:hover:text-zinc-100"
        >
          ← {t('prompts.detail.backToPrompts')}
        </Link>
        {showAdminRecalc ? (
          <div className="flex flex-col items-end gap-1">
            <button
              type="button"
              onClick={runAdminRecalc}
              disabled={adminRecalcBusy || !effectiveScanId || !promptId}
              className="rounded-lg border border-amber-300/80 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-950 shadow-sm hover:bg-amber-100 disabled:opacity-50 dark:border-amber-600/60 dark:bg-amber-950/50 dark:text-amber-100 dark:hover:bg-amber-900/60"
            >
              {adminRecalcBusy ? t('prompts.detail.adminRecalcBrandBusy') : t('prompts.detail.adminRecalcBrand')}
            </button>
            {adminRecalcMsg ? (
              <p
                className={`max-w-[min(100%,22rem)] text-right text-[11px] leading-snug ${adminRecalcErr ? 'text-red-600 dark:text-red-400' : 'text-crece-muted'}`}
              >
                {adminRecalcMsg}
              </p>
            ) : null}
          </div>
        ) : null}
      </div>

      <header className="space-y-6">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between lg:gap-8">
          <div className="min-w-0 max-w-2xl">
            <h1 className="flex flex-wrap items-center gap-2.5 text-xl sm:text-2xl font-bold text-crece-ink tracking-tight dark:text-zinc-100">
              <span>{t('prompts.detail.pageTitle')}</span>
              {panelRow?.deleted ? (
                <span className="inline-flex items-center rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
                  {t('prompts.table.deletedBadge')}
                </span>
              ) : null}
            </h1>
          </div>
          {scanOptions.length > 0 ? (
            <div className="flex w-full shrink-0 flex-col gap-2 sm:w-auto sm:min-w-[min(100%,20rem)] lg:items-end">
              <label
                htmlFor="prompt-analysis-scan-filter"
                className="text-xs font-semibold text-crece-muted dark:text-zinc-400 lg:text-right"
              >
                {t('dashboard.scanLabel')}
              </label>
              <select
                id="prompt-analysis-scan-filter"
                value={scanSelectValue}
                onChange={(e) => onScanSelectChange(e.target.value)}
                className="w-full max-w-md rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15 dark:text-zinc-100 lg:ml-auto"
              >
                {scanOptions.map((s) => (
                  <option key={s.scan_id} value={s.scan_id}>
                    {formatScanOptionLabel(s.started_at, s.visibility_pct, localeTag, t('dashboard.noDate'), {
                      live: Boolean(s.live) || (Boolean(panelData?.scan_live) && s.scan_id === panelData?.scan_id),
                      liveLabel: t('prompts.scanInProgress'),
                    })}
                  </option>
                ))}
              </select>
            </div>
          ) : null}
        </div>

        <PromptVisibilityOverview
          promptText={block.prompt_text}
          visibilityPct={visibilityFromPanel}
          trendPoints={trendData?.points}
          trendLoading={trendLoading}
          promptAgg={promptAgg}
          sourcesCount={sourcesForPrompt.length}
          byProvider={block.by_provider}
          brandDisplayName={panelData?.brand_display_name || t('dashboard.yourBrand')}
          brandDomain={domainFromBrandUrl(panelData?.brand_url)}
          currentScanId={promptsData?.scan_id}
          scanStartedAt={panelData?.scan_started_at || promptsData?.scan_started_at}
          headerAction={
            user?.is_platform_admin ? (
              <button
                type="button"
                onClick={() => setSummaryOpen(true)}
                className="rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-xs font-semibold text-crece-ink shadow-sm transition-colors hover:border-crece-mint hover:bg-crece-mint-soft dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:border-crece-mint/60 dark:hover:bg-emerald-950/50"
              >
                {t('prompts.detail.summary.button')}
              </button>
            ) : null
          }
        />
      </header>

      {user?.is_platform_admin ? (
        <PromptDetailSummaryModal
          open={summaryOpen}
          onClose={() => setSummaryOpen(false)}
          promptText={block.prompt_text}
          scanStartedAt={scanStartedAt}
          countryIso={countryIso}
          deleted={Boolean(panelRow?.deleted)}
          visibilityPct={visibilityFromPanel ?? promptAgg?.pct}
          avgPosition={panelRow?.avg_position ?? promptAgg?.avgPos}
          mentionedRuns={promptAgg?.mentionedRuns}
          totalRuns={promptAgg?.totalRuns}
          sourcesCount={sourcesForPrompt.length}
          competitorRows={promptSummaryBrandRows}
        />
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 lg:gap-5 items-stretch">
        <DashboardTopRelevantSources
          sources={sourcesForPrompt}
          scanId={promptsData?.scan_id}
          loading={false}
          compact
          previewRowCount={previewRowCount}
        />
        <div className="crece-card px-4 sm:px-5 pt-4 sm:pt-5 pb-2 h-full flex flex-col min-h-0">
          <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
            <div className="min-w-0">
              <h2 className="flex flex-nowrap items-center gap-2 text-lg font-semibold text-crece-ink dark:text-zinc-100">
                <GeoTooltip
                  label={`${t('common.readExplanation')} — ${t('dashboard.competitorsTitle')}`}
                  triggerContent={t('dashboard.yourCompetitors')}
                  buttonClassName="min-w-0 text-lg font-semibold leading-snug text-crece-ink dark:text-zinc-100"
                >
                  <GeoTooltipTitle>{t('dashboard.competitorsTitle')}</GeoTooltipTitle>
                  <p>{t('dashboard.competitorsP1')}</p>
                  <p>{t('dashboard.competitorsP2')}</p>
                </GeoTooltip>
              </h2>
            </div>
            <ArrowLink to={competitorsAllHref} className="shrink-0">
              {t('dashboard.seeAll')}
            </ArrowLink>
          </div>
          <div className="flex-1 flex flex-col min-h-0">
            <CompetitorsTable
              rows={competitorRows}
              sortBy={compSortBy}
              sortDesc={compSortDesc}
              onToggleSort={toggleCompSort}
              brandDisplayName={panelData?.brand_display_name}
              compact
              previewRowCount={previewRowCount}
            />
          </div>
        </div>
      </div>

      <PromptDetailExtrasCards promptId={promptId} scanId={effectiveScanId} />

      <section className="space-y-5">
        <div>
          <h2 className="text-lg font-bold text-crece-ink dark:text-zinc-100">{t('prompts.detail.llmSectionTitle')}</h2>
        </div>
        <PromptRunsTable
          byProvider={block.by_provider}
          variations={variations}
          brandDomain={brandDomain}
          scanStartedAt={scanStartedAt}
          onOpenRun={(p, run) => setDetail({ provider: p, run })}
        />
      </section>

      <PromptRunDetailModal
        open={detail != null}
        onClose={() => setDetail(null)}
        provider={detail?.provider || 'chatgpt'}
        countryIso={countryIso}
        promptText={block.prompt_text || ''}
        run={detail?.run || {}}
        variations={variations}
        brands={mentionBrands}
      />
    </div>
  )
}

import { useState, useEffect, useLayoutEffect, useMemo } from 'react'
import { Link, useSearchParams, useOutletContext } from 'react-router-dom'
import { appendPromptsToScan, getPanel, getScans, getBrand, getDeletedPrompts, updatePrompts, movePromptsToSet } from '../api'
import { PromptResultsByPromptTable } from '../components/PromptResultsByPromptTable.jsx'
import { GeoTooltip, GeoTooltipTitle } from '../components/GeoTooltip.jsx'
import { PromptSlotsInline } from '../components/PromptSlotsInline.jsx'
import SecondaryPromptsComposer from '../components/SecondaryPromptsComposer.jsx'
import FaviconWithFallbacks from '../components/FaviconWithFallbacks.jsx'
import { AnalysisProviderMultiSelect } from '../components/AnalysisProviderMultiSelect.jsx'
import DashboardPromptSummaryModal, {
  PromptSummaryActions,
} from '../components/DashboardPromptSummaryModal.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import { downloadPromptSummaryCsv, visiblePromptSummaryRows } from '../utils/promptSummaryCsv.js'
import PageLoadingSplash from '../components/PageLoadingSplash.jsx'
import { readScanBundle, writeScanBundlePatch } from '../utils/scanBundleCache.js'
import { useAnalysisProviderCacheKey, useEffectiveViewProviders } from '../hooks/useAnalysisProviderCacheKey.js'
import { useAnalysisProvider } from '../context/AnalysisProviderContext.jsx'
import { usePromptSet } from '../context/PromptSetContext.jsx'
import { searchParamsKeepingPromptSet } from '../utils/promptSetStorage.js'
import { filterPanelForViewProviders } from '../utils/filterPanelViewProviders.js'
import {
  clampViewProvidersToScan,
  readStoredViewProviders,
  writeStoredViewProviders,
} from '../utils/analysisViewProvidersStorage.js'
import { mergeAppendPending, readAppendPending, writeAppendPending } from '../utils/appendPendingStorage.js'
import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from '../constants/promptLimits.js'
import { useScanRunning } from '../ScanRunningContext.jsx'
import ArrowLink from '../components/ArrowLink.jsx'

const POLL_RECALC_MS = 3500
const POLL_APPEND_MS = 3500

function sameAppendList(a, b) {
  if (!a?.length && !b?.length) return true
  if (!a || !b || a.length !== b.length) return false
  for (let i = 0; i < a.length; i++) {
    if (String(a[i].prompt_id) !== String(b[i].prompt_id)) return false
    if ((a[i].prompt_text || '') !== (b[i].prompt_text || '')) return false
  }
  return true
}

export default function Prompts() {
  const { t, localeTag } = useI18n()
  const { user } = useOutletContext() || {}
  const { refreshScanRunning } = useScanRunning()
  const [panel, setPanel] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [scans, setScans] = useState([])
  const [brandPrompts, setBrandPrompts] = useState([])
  const [selectedPromptIds, setSelectedPromptIds] = useState([])
  const [deletingPrompts, setDeletingPrompts] = useState(false)
  const [movingPrompts, setMovingPrompts] = useState(false)
  const [promptsView, setPromptsView] = useState('active')
  const [deletedPrompts, setDeletedPrompts] = useState(null)
  const [deletedLoading, setDeletedLoading] = useState(false)
  const [deletedError, setDeletedError] = useState(null)
  const [searchParams, setSearchParams] = useSearchParams()
  const scanId = searchParams.get('scan_id')?.trim() || null
  const providerCacheKey = useAnalysisProviderCacheKey(scanId)
  const effectiveViewProviders = useEffectiveViewProviders(scanId)
  const panelViewProviders = effectiveViewProviders.length > 0 ? effectiveViewProviders : null
  const {
    enabled: analysisProviderEnabled,
    activeBrandId,
    setViewProviders,
    setScanViewProviders,
  } = useAnalysisProvider()
  const { enabled: promptSetEnabled, promptSet, setPromptSet } = usePromptSet()

  const [addModalOpen, setAddModalOpen] = useState(false)
  const [addModalText, setAddModalText] = useState('')
  const [addModalError, setAddModalError] = useState(null)
  const [addSubmitting, setAddSubmitting] = useState(false)
  const [optimisticAppends, setOptimisticAppends] = useState([])
  const [promptSummaryOpen, setPromptSummaryOpen] = useState(false)

  useEffect(() => {
    if (!activeBrandId) return
    setViewProviders(readStoredViewProviders(activeBrandId, scanId))
  }, [activeBrandId, scanId, setViewProviders])

  useEffect(() => {
    const scanProvidersFromPanel = panel?.scan_providers || panel?.providers
    if (!activeBrandId || !Array.isArray(scanProvidersFromPanel) || scanProvidersFromPanel.length === 0) {
      return
    }
    const scanList = scanProvidersFromPanel.filter(Boolean)
    setScanViewProviders(scanList)
    setViewProviders((current) => {
      const source = current.length > 0 ? current : readStoredViewProviders(activeBrandId, scanId)
      const clamped = clampViewProvidersToScan(source, scanList)
      if (clamped.length === (current.length > 0 ? current.length : 0) && clamped.every((p, i) => p === current[i])) {
        return current
      }
      if (clamped.length !== source.length || clamped.some((p, i) => p !== source[i])) {
        writeStoredViewProviders(activeBrandId, scanId, clamped)
      }
      return clamped
    })
  }, [
    activeBrandId,
    scanId,
    panel?.scan_providers,
    panel?.providers,
    panel?.scan_id,
    setScanViewProviders,
    setViewProviders,
  ])

  useEffect(() => {
    if (searchParams.get('openAdd') !== '1') return
    setAddModalOpen(true)
    const next = new URLSearchParams(searchParams)
    next.delete('openAdd')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams])

  useEffect(() => {
    let cancelled = false
    getScans()
      .then((r) => {
        if (!cancelled) setScans(Array.isArray(r?.scans) ? r.scans : [])
      })
      .catch(() => {
        if (!cancelled) setScans([])
      })
    return () => {
      cancelled = true
    }
  }, [promptSet])

  useLayoutEffect(() => {
    let cancelled = false
    setLoadError(null)
    const cached = readScanBundle(scanId, providerCacheKey)
    if (cached?.panel) {
      setPanel(cached.panel)
      setLoadError(null)
      setLoading(false)
    } else if (panelViewProviders?.length) {
      const allCached = readScanBundle(scanId, '__all__')
      const scanProv = allCached?.panel?.scan_providers || allCached?.panel?.providers || []
      if (allCached?.panel && scanProv.length > panelViewProviders.length) {
        setPanel(filterPanelForViewProviders(allCached.panel, panelViewProviders, scanProv))
        setLoadError(null)
        setLoading(false)
      } else {
        setLoading(true)
      }
    } else {
      setLoading(true)
    }

    getPanel(scanId, panelViewProviders)
      .then((d) => {
        if (!cancelled) {
          setPanel(d)
          setLoadError(null)
          writeScanBundlePatch(scanId, { panel: d }, providerCacheKey)
          if (!panelViewProviders?.length) {
            writeScanBundlePatch(scanId, { panel: d }, '__all__')
          }
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setPanel(null)
          setLoadError(e?.message || t('prompts.loadError'))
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
    if (loading || loadError || !panel?.brand_id) return
    let cancelled = false
    getBrand()
      .then((b) => {
        if (!cancelled) setBrandPrompts(Array.isArray(b?.prompts) ? b.prompts : [])
      })
      .catch(() => {
        if (!cancelled) setBrandPrompts([])
      })
    return () => {
      cancelled = true
    }
  }, [loading, loadError, panel?.brand_id, panel?.scan_id])

  useEffect(() => {
    if (!panel?.prompt_recalc_busy) return undefined
    void refreshScanRunning()
    const id = window.setInterval(() => {
      if (document.visibilityState === 'hidden') return
      getPanel(scanId, panelViewProviders)
        .then((d) => {
          setPanel(d)
          writeScanBundlePatch(scanId, { panel: d }, providerCacheKey)
          void refreshScanRunning()
          if (!d?.prompt_recalc_busy) {
            getBrand()
              .then((b) => {
                setBrandPrompts(Array.isArray(b?.prompts) ? b.prompts : [])
              })
              .catch(() => {})
            getScans()
              .then((r) => {
                setScans(Array.isArray(r?.scans) ? r.scans : [])
              })
              .catch(() => {})
          }
        })
        .catch(() => {})
    }, POLL_RECALC_MS)
    return () => clearInterval(id)
  }, [panel?.prompt_recalc_busy, scanId, panelViewProviders, providerCacheKey, refreshScanRunning])

  useEffect(() => {
    if (loading || loadError || !panel?.scan_id) return
    const sid = panel.scan_id
    const inPanel = new Set((panel.results_by_prompt || []).map((r) => String(r.prompt_id)))
    const stored = readAppendPending(sid)
    const remaining = stored.filter((s) => s?.prompt_id && !inPanel.has(String(s.prompt_id)))
    writeAppendPending(sid, remaining)
    setOptimisticAppends((prev) => (sameAppendList(prev, remaining) ? prev : remaining))
  }, [loading, loadError, panel?.scan_id, panel?.results_by_prompt])

  useEffect(() => {
    const needPoll =
      Boolean(panel?.append_prompt_busy) || optimisticAppends.length > 0 || Boolean(panel?.scan_live)
    if (!needPoll || loading || loadError || !panel?.brand_id) return undefined
    let cancelled = false
    void refreshScanRunning()
    const tick = () => {
      if (cancelled || document.visibilityState === 'hidden') return
      getPanel(scanId, panelViewProviders)
        .then((d) => {
          if (cancelled) return
          setPanel(d)
          writeScanBundlePatch(scanId, { panel: d }, providerCacheKey)
          void refreshScanRunning()
          setOptimisticAppends((prev) => {
            if (!prev.length) return prev
            const inPanel = new Set((d.results_by_prompt || []).map((r) => String(r.prompt_id)))
            const next = prev.filter((o) => !inPanel.has(String(o.prompt_id)))
            if (sameAppendList(prev, next)) return prev
            if (d.scan_id) writeAppendPending(d.scan_id, next)
            return next
          })
        })
        .catch(() => {})
    }
    const id = window.setInterval(tick, POLL_APPEND_MS)
    tick()
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [
    panel?.append_prompt_busy,
    panel?.scan_live,
    optimisticAppends.length,
    loading,
    loadError,
    panel?.brand_id,
    scanId,
    panelViewProviders,
    providerCacheKey,
    refreshScanRunning,
  ])

  useEffect(() => {
    setSelectedPromptIds([])
  }, [panel?.scan_id, panel?.results_by_prompt?.length, optimisticAppends.length])

  useEffect(() => {
    setPromptsView('active')
    setDeletedPrompts(null)
    setDeletedError(null)
  }, [panel?.brand_id])

  useEffect(() => {
    if (!panel?.brand_id) return undefined
    let cancelled = false
    setDeletedLoading(true)
    setDeletedError(null)
    getDeletedPrompts(panel.brand_id)
      .then((r) => {
        if (!cancelled) setDeletedPrompts(Array.isArray(r?.deleted_prompts) ? r.deleted_prompts : [])
      })
      .catch((e) => {
        if (!cancelled) {
          setDeletedPrompts([])
          setDeletedError(e?.message || t('prompts.deletedLoadError'))
        }
      })
      .finally(() => {
        if (!cancelled) setDeletedLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [panel?.brand_id, t])

  useEffect(() => {
    if (promptsView === 'deleted' && Array.isArray(deletedPrompts) && !deletedPrompts.length) {
      setPromptsView('active')
    }
  }, [promptsView, deletedPrompts])

  const completedScans = scans.filter((s) => s.status === 'completed')
  const liveScans = scans.filter((s) => s.status === 'running' || s.status === 'queued')
  const selectorScans = [...liveScans, ...completedScans]
  const results_by_prompt = panel?.results_by_prompt || []

  const tableResults = useMemo(() => {
    // Los prompts borrados nunca se listan en «Activos»; viven en la pestaña «Borrados».
    const otherSetIds = new Set()
    const pendingInSet = []
    if (promptSetEnabled) {
      const inScan = new Set(results_by_prompt.map((r) => String(r?.prompt_id || '')))
      for (const p of brandPrompts) {
        if (!p?.id || !String(p.text || '').trim()) continue
        const id = String(p.id)
        const set = p.prompt_set === 'secondary' ? 'secondary' : 'primary'
        if (set !== promptSet) otherSetIds.add(id)
        else if (!inScan.has(id)) {
          pendingInSet.push({
            prompt_id: id,
            prompt_text: String(p.text).trim(),
            cells: {},
            visibility_pct: null,
            notInScan: true,
          })
        }
      }
    }
    const base = results_by_prompt.filter(
      (r) => !r?.deleted && !otherSetIds.has(String(r?.prompt_id || '')),
    )
    const seen = new Set(base.map((r) => String(r.prompt_id)))
    const extras = optimisticAppends
      .filter((o) => o?.prompt_id && !seen.has(String(o.prompt_id)))
      .map((o) => ({
        prompt_id: o.prompt_id,
        prompt_text: o.prompt_text,
        cells: {},
        visibility_pct: null,
        _appending: true,
      }))
    for (const row of extras) seen.add(String(row.prompt_id))
    const missing = pendingInSet.filter((row) => !seen.has(String(row.prompt_id)))
    return [...base, ...extras, ...missing]
  }, [results_by_prompt, optimisticAppends, brandPrompts, promptSet, promptSetEnabled])
  const promptSummaryRows = useMemo(
    () => visiblePromptSummaryRows(tableResults).filter((row) => !row?.notInScan),
    [tableResults],
  )
  const providers =
    (Array.isArray(panel?.analysis_providers_active) && panel.analysis_providers_active.length > 0
      ? panel.analysis_providers_active
      : panel?.providers) || []
  const scanProviders = Array.isArray(panel?.scan_providers)
    ? panel.scan_providers.filter(Boolean)
    : Array.isArray(panel?.providers)
      ? panel.providers.filter(Boolean)
      : []
  const promptsViewSelection =
    effectiveViewProviders.length > 0 ? effectiveViewProviders : scanProviders
  const resolvedScanId = panel?.scan_id || null

  const handlePromptsViewChange = (nextProviders) => {
    const scanSet = new Set(scanProviders)
    const list = (nextProviders || []).filter((p) => scanSet.has(p))
    const clamped = clampViewProvidersToScan(list, scanProviders)
    if (activeBrandId) {
      writeStoredViewProviders(activeBrandId, scanId, clamped)
    }
    if (panel && clamped.length > 0 && clamped.length < scanProviders.length) {
      setPanel(filterPanelForViewProviders(panel, clamped, scanProviders))
    }
    setViewProviders(clamped)
  }

  const brandLabel =
    (panel?.brand_display_name && String(panel.brand_display_name).trim()) || t('dashboard.yourBrand')

  const canSelectPrompts =
    tableResults.length >= 1 && !panel?.append_prompt_busy && !panel?.prompt_recalc_busy
  const canDeleteSelected =
    canSelectPrompts && brandPrompts.length > 0 && selectedPromptIds.length > 0

  const togglePromptSelected = (pid) => {
    const id = String(pid).trim()
    if (!id) return
    setSelectedPromptIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const toggleSelectAllPrompts = (rowIds, select) => {
    if (select) setSelectedPromptIds([...rowIds])
    else setSelectedPromptIds([])
  }

  const closeAddModal = () => {
    setAddModalOpen(false)
    setAddModalError(null)
  }

  const handleSubmitAddPrompts = async (e) => {
    e.preventDefault()
    setAddModalError(null)
    const lines = addModalText
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)
    if (!lines.length) {
      setAddModalError(t('prompts.addModal.errorNoLines'))
      return
    }
    for (let i = 0; i < lines.length; i++) {
      if (lines[i].length < ANALYSIS_PROMPT_MIN_LEN) {
        setAddModalError(
          t('prompts.addModal.errorLineTooShort', {
            line: i + 1,
            min: ANALYSIS_PROMPT_MIN_LEN,
          }),
        )
        return
      }
      if (lines[i].length > ANALYSIS_PROMPT_MAX_LEN) {
        setAddModalError(
          t('prompts.addModal.errorLineTooLong', {
            line: i + 1,
            max: ANALYSIS_PROMPT_MAX_LEN,
          }),
        )
        return
      }
    }
    setAddSubmitting(true)
    try {
      const res = await appendPromptsToScan(lines)
      const ids = Array.isArray(res?.prompt_ids) ? res.prompt_ids.map(String) : []
      const nextOpt = lines.map((text, idx) => ({
        prompt_id: ids[idx] || '',
        prompt_text: text,
      })).filter((o) => o.prompt_id)
      if (nextOpt.length) {
        const sid = res?.scan_id || panel?.scan_id
        if (sid) mergeAppendPending(sid, nextOpt)
        setOptimisticAppends((prev) => {
          const seen = new Set(prev.map((p) => String(p.prompt_id)))
          const add = nextOpt.filter((o) => o.prompt_id && !seen.has(String(o.prompt_id)))
          return [...prev, ...add]
        })
      }
      setAddModalText('')
      closeAddModal()
      void refreshScanRunning()
      getPanel(scanId, panelViewProviders)
        .then((d) => {
          setPanel(d)
          writeScanBundlePatch(scanId, { panel: d }, providerCacheKey)
        })
        .catch(() => {})
    } catch (err) {
      setAddModalError(err?.message || t('prompts.addModal.submitError'))
    } finally {
      setAddSubmitting(false)
    }
  }

  const handleDeleteSelectedPrompts = async () => {
    if (!canDeleteSelected || !panel?.brand_id || !brandPrompts.length) return
    if (!window.confirm(t('prompts.deleteConfirm', { n: selectedPromptIds.length }))) return
    const sel = new Set(selectedPromptIds.map(String))
    const brandIds = brandPrompts.filter((p) => p?.id).map((p) => String(p.id))
    const tableIds = tableResults
      .map((r) => (r?.prompt_id != null ? String(r.prompt_id).trim() : ''))
      .filter(Boolean)
    const deletingAllBrand =
      brandIds.length > 0 && brandIds.every((id) => sel.has(id)) && sel.size >= brandIds.length
    const deletingAllVisible =
      tableIds.length > 0 && tableIds.every((id) => sel.has(id)) && sel.size >= tableIds.length

    let payload
    if (deletingAllBrand || deletingAllVisible) {
      const idsToDelete = new Set([...sel, ...(deletingAllBrand ? brandIds : [])])
      payload = [...idsToDelete].map((id) => ({ id, text: '', included_in_scan: true, prompt_set: 'primary' }))
    } else {
      const seen = new Set()
      payload = []
      for (const p of brandPrompts) {
        if (!p?.id) continue
        const id = String(p.id)
        seen.add(id)
        if (sel.has(id)) {
          payload.push({ id, text: '', included_in_scan: true, prompt_set: 'primary' })
        } else if (String(p.text || '').trim()) {
          payload.push({
            id,
            text: String(p.text || '').trim(),
            included_in_scan: !!p.included_in_scan,
            prompt_set: p.prompt_set === 'secondary' ? 'secondary' : 'primary',
          })
        }
      }
      for (const pid of sel) {
        if (!seen.has(pid)) {
          payload.push({ id: pid, text: '', included_in_scan: true })
        }
      }
    }
    payload.sort((a, b) => {
      const ao = brandPrompts.find((p) => String(p?.id) === String(a.id))?.order
      const bo = brandPrompts.find((p) => String(p?.id) === String(b.id))?.order
      return (Number(ao) || 0) - (Number(bo) || 0)
    })
    setDeletingPrompts(true)
    try {
      await updatePrompts(panel.brand_id, payload)
      setSelectedPromptIds([])
      setDeletedPrompts(null)
      setDeletedError(null)
      window.dispatchEvent(new Event('crece-brand-config-changed'))
      const [d, b, deletedRes] = await Promise.all([
        getPanel(scanId, panelViewProviders),
        getBrand(),
        getDeletedPrompts(panel.brand_id),
      ])
      setPanel(d)
      writeScanBundlePatch(scanId, { panel: d }, providerCacheKey)
      setBrandPrompts(Array.isArray(b?.prompts) ? b.prompts : [])
      setDeletedPrompts(Array.isArray(deletedRes?.deleted_prompts) ? deletedRes.deleted_prompts : [])
      void refreshScanRunning()
    } catch (e) {
      window.alert(e?.message || t('prompts.deleteError'))
    } finally {
      setDeletingPrompts(false)
    }
  }

  const handleMoveSelectedPrompts = async () => {
    if (!promptSetEnabled || !canDeleteSelected || !panel?.brand_id || movingPrompts) return
    const targetSet = promptSet === 'secondary' ? 'primary' : 'secondary'
    const ids = selectedPromptIds.map(String).filter(Boolean)
    if (!ids.length) return
    setMovingPrompts(true)
    try {
      await movePromptsToSet(panel.brand_id, ids, targetSet)
      setSelectedPromptIds([])
      window.dispatchEvent(new Event('crece-brand-config-changed'))
      const [d, b] = await Promise.all([
        getPanel(scanId, panelViewProviders),
        getBrand(),
      ])
      const stillOnThisSet =
        (new URLSearchParams(window.location.search).get('prompt_set') === 'secondary'
          ? 'secondary'
          : 'primary') === promptSet
      if (stillOnThisSet) {
        setPanel(d)
        writeScanBundlePatch(scanId, { panel: d }, providerCacheKey)
      }
      setBrandPrompts(Array.isArray(b?.prompts) ? b.prompts : [])
    } catch (e) {
      window.alert(e?.message || t('prompts.moveError'))
    } finally {
      setMovingPrompts(false)
    }
  }

  const scanConcreteLine = scanId ? (
    <p className="text-xs text-crece-muted mt-2">
      {t('prompts.scanConcreteHint')}{' '}
      <Link to="/prompts" className="font-semibold text-crece-ink underline">
        {t('prompts.viewLatestCompleted')}
      </Link>
    </p>
  ) : null

  const pageHeader = (
    <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between lg:gap-8">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
        <h1 className="inline-flex min-w-0 flex-wrap items-center gap-2 text-xl sm:text-2xl font-bold text-crece-ink tracking-tight">
          <GeoTooltip
            label={`${t('common.readExplanation')} — ${t('prompts.resultsHelpTitle')}`}
            triggerContent={t('prompts.pageTitleBeforeBrand')}
            buttonClassName="shrink-0 text-xl font-bold tracking-tight text-crece-ink sm:text-2xl"
            maxWidth={340}
          >
            <GeoTooltipTitle>{t('prompts.resultsHelpTitle')}</GeoTooltipTitle>
            <p>{t('prompts.resultsHelpP1')}</p>
            <p>{t('prompts.resultsHelpP2')}</p>
          </GeoTooltip>
          <span className="inline-flex max-w-[min(100%,20rem)] items-center gap-2 rounded-xl border border-gray-200/90 bg-gray-50/90 px-2.5 py-1.5 shadow-sm dark:border-white/10 dark:bg-zinc-800/60">
            <FaviconWithFallbacks
              hostOrUrl={panel?.brand_url}
              size={20}
              className="inline-flex h-5 w-5 shrink-0 items-center justify-center sm:h-6 sm:w-6"
              imgClassName="h-5 w-5 object-contain sm:h-6 sm:w-6"
              fallback={
                <span className="text-sm font-bold leading-none text-crece-muted dark:text-zinc-400">
                  {brandLabel.slice(0, 1).toUpperCase()}
                </span>
              }
            />
            <span className="min-w-0 truncate text-base font-bold tracking-tight text-crece-ink sm:text-lg dark:text-zinc-100">
              {brandLabel}
            </span>
          </span>
        </h1>
        <div className="flex flex-wrap items-center gap-2">
          {analysisProviderEnabled && scanProviders.length > 1 ? (
            <div className="hidden md:block">
              <AnalysisProviderMultiSelect
                viewOnly
                savedProviders={promptsViewSelection}
                availableProviders={scanProviders}
                onViewChange={handlePromptsViewChange}
              />
            </div>
          ) : null}
          {promptSetEnabled ? (
            <div
              className="inline-flex rounded-xl border border-gray-200 bg-white p-0.5 shadow-sm dark:border-zinc-600 dark:bg-zinc-900"
              role="group"
              aria-label={t('dashboard.promptSetAria')}
            >
              <button
                type="button"
                aria-pressed={promptSet === 'primary'}
                onClick={() => setPromptSet('primary')}
                className={`rounded-[10px] px-2.5 py-1.5 text-xs font-semibold ${
                  promptSet === 'primary'
                    ? 'bg-crece-mint text-zinc-950'
                    : 'text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100'
                }`}
              >
                {t('dashboard.promptSetPrimary')}
              </button>
              <button
                type="button"
                aria-pressed={promptSet === 'secondary'}
                onClick={() => setPromptSet('secondary')}
                className={`rounded-[10px] px-2.5 py-1.5 text-xs font-semibold ${
                  promptSet === 'secondary'
                    ? 'bg-crece-mint text-zinc-950'
                    : 'text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100'
                }`}
              >
                {t('dashboard.promptSetSecondary')}
              </button>
            </div>
          ) : null}
        </div>
        </div>
        <p className="max-w-3xl text-xs sm:text-sm text-crece-muted mt-2 leading-relaxed">{t('prompts.pageIntro')}</p>
        {scanConcreteLine}
      </div>
      <div className="flex w-full flex-col gap-2 sm:w-auto sm:min-w-[min(100%,20rem)] shrink-0 lg:items-end">
        {selectorScans.length > 0 ? (
          <>
            <label
              htmlFor="prompts-scan-filter"
              className="text-xs font-semibold text-crece-muted lg:text-right"
            >
              {t('prompts.scanLabel')}
            </label>
            <select
              id="prompts-scan-filter"
              value={scanId || (panel?.scan_live ? panel.scan_id : '') || ''}
              onChange={(e) => {
                const v = e.target.value.trim()
                setSearchParams(searchParamsKeepingPromptSet(searchParams, { scanId: v || null }), { replace: true })
              }}
              className="w-full max-w-md rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15 lg:ml-auto"
            >
              {!panel?.scan_live ? <option value="">{t('prompts.scanDefault')}</option> : null}
              {selectorScans.map((s) => {
                const label = s.started_at
                  ? new Date(s.started_at).toLocaleString(localeTag, {
                      day: '2-digit',
                      month: 'short',
                      year: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                    })
                  : s.scan_id
                const vis =
                  s.visibility_pct != null
                    ? t('prompts.visibilityShort', {
                        pct:
                          Number(s.visibility_pct) % 1 === 0
                            ? Math.round(Number(s.visibility_pct))
                            : Number(s.visibility_pct).toFixed(1),
                      })
                    : ''
                const liveMark = s.status === 'running' || s.status === 'queued' ? ` · ${t('prompts.scanInProgress')}` : ''
                const changedMark = s.prompts_changed ? '🔸 ' : ''
                return (
                  <option key={s.scan_id} value={s.scan_id}>
                    {changedMark}
                    {label}
                    {vis ? ` ${vis}` : ''}
                    {liveMark}
                  </option>
                )
              })}
            </select>
            {panel && promptsView === 'active' ? (
              <div className="flex justify-end pt-1">
                <PromptSlotsInline
                  used={panel.prompt_slots_used ?? 0}
                  max={panel.scan_max_prompts ?? 1}
                  unlimited={promptSetEnabled}
                  appendBusy={panel.append_prompt_busy}
                  recalcBusy={panel.prompt_recalc_busy}
                  onAddPrompt={() => {
                    setAddModalError(null)
                    setAddModalOpen(true)
                  }}
                />
              </div>
            ) : null}
          </>
        ) : panel && promptsView === 'active' ? (
          <div className="flex justify-end">
            <PromptSlotsInline
              used={panel.prompt_slots_used ?? 0}
              max={panel.scan_max_prompts ?? 1}
              unlimited={promptSetEnabled}
              appendBusy={panel.append_prompt_busy}
              recalcBusy={panel.prompt_recalc_busy}
              onAddPrompt={() => {
                setAddModalError(null)
                setAddModalOpen(true)
              }}
            />
          </div>
        ) : null}
      </div>
    </div>
  )

  if (loading) {
    return (
      <PageLoadingSplash
        ariaLabel={t('prompts.loadingAria')}
        title={t('prompts.loadingTitle')}
      />
    )
  }

  if (loadError) {
    const errBrand = t('dashboard.yourBrand')
    return (
      <div className="w-full max-w-[1400px] mx-auto space-y-4">
        <h1 className="flex flex-wrap items-center gap-2 text-xl sm:text-2xl font-bold text-crece-ink tracking-tight">
          <span className="shrink-0">{t('prompts.pageTitleBeforeBrand')}</span>
          <span className="inline-flex max-w-[min(100%,20rem)] items-center gap-2 rounded-xl border border-gray-200/90 bg-gray-50/90 px-2.5 py-1.5 shadow-sm dark:border-white/10 dark:bg-zinc-800/60">
            <FaviconWithFallbacks
              hostOrUrl={null}
              size={20}
              className="inline-flex h-5 w-5 shrink-0 items-center justify-center sm:h-6 sm:w-6"
              imgClassName="h-5 w-5 object-contain sm:h-6 sm:w-6"
              fallback={
                <span className="text-sm font-bold leading-none text-crece-muted dark:text-zinc-400">
                  {errBrand.slice(0, 1).toUpperCase()}
                </span>
              }
            />
            <span className="min-w-0 truncate text-base font-bold tracking-tight text-crece-ink sm:text-lg dark:text-zinc-100">
              {errBrand}
            </span>
          </span>
        </h1>
        <div className="max-w-lg py-4 space-y-3">
          <p className="text-crece-ink font-semibold">{t('prompts.loadError')}</p>
          <p className="text-sm text-crece-muted whitespace-pre-wrap break-words">{loadError}</p>
          <Link to="/dashboard" className="text-sm font-semibold text-crece-ink underline">
            {t('prompts.goDashboard')}
          </Link>
        </div>
      </div>
    )
  }

  if (!panel) {
    return null
  }

  const addPromptModal = addModalOpen ? (
    <div
      className="fixed inset-0 z-[200] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
      role="presentation"
      onClick={closeAddModal}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="add-prompts-modal-title"
        className="w-full max-w-lg rounded-2xl border border-gray-200 bg-white p-5 shadow-xl dark:border-white/10 dark:bg-zinc-900"
        onClick={(ev) => ev.stopPropagation()}
      >
        <h2
          id="add-prompts-modal-title"
          className="text-lg font-bold text-crece-ink dark:text-zinc-100 tracking-tight"
        >
          {t('prompts.addModal.title')}
        </h2>
        <p className="text-sm text-crece-muted mt-2 leading-relaxed">{t('prompts.addModal.intro')}</p>
        <form
          onSubmit={handleSubmitAddPrompts}
          className="mt-4 space-y-3"
          toolname="crecerank_append_prompts_form"
          tooldescription="Agregar prompts al último análisis de la marca activa (un prompt por línea en el textarea)."
          toolautosubmit="true"
        >
          <div>
            <label htmlFor="add-prompts-textarea" className="sr-only">
              {t('prompts.addModal.label')}
            </label>
            <textarea
              id="add-prompts-textarea"
              name="prompts_text"
              value={addModalText}
              onChange={(e) => setAddModalText(e.target.value)}
              rows={8}
              disabled={addSubmitting}
              placeholder={t('prompts.addModal.placeholder')}
              className="w-full rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm text-crece-ink placeholder:text-crece-muted focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15"
              toolparamtitle="Prompts"
              toolparamdescription="Un prompt de análisis por línea (10–300 caracteres)"
            />
            <p className="text-xs text-crece-muted mt-1.5">
              {t('prompts.addModal.hint', {
                min: ANALYSIS_PROMPT_MIN_LEN,
                max: ANALYSIS_PROMPT_MAX_LEN,
              })}
            </p>
          </div>
          {addModalError ? (
            <p className="text-sm text-red-800 dark:text-red-200 bg-red-50 dark:bg-red-950/40 border border-red-200/80 dark:border-red-900/40 rounded-xl px-3 py-2 whitespace-pre-wrap break-words">
              {addModalError}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2 justify-end pt-1">
            <button
              type="button"
              onClick={closeAddModal}
              disabled={addSubmitting}
              className="inline-flex items-center justify-center rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold text-crece-ink dark:bg-zinc-900 dark:border-white/15 disabled:opacity-50"
            >
              {t('prompts.addModal.cancel')}
            </button>
            <button
              type="submit"
              disabled={addSubmitting || !addModalText.trim()}
              className="inline-flex items-center justify-center rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 hover:bg-crece-mint-hover dark:ring-white/25 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {addSubmitting ? t('prompts.addModal.submitting') : t('prompts.addModal.submit')}
            </button>
          </div>
        </form>
      </div>
    </div>
  ) : null

  const promptSummaryModal = user?.is_platform_admin ? (
    <DashboardPromptSummaryModal
      open={promptSummaryOpen}
      onClose={() => setPromptSummaryOpen(false)}
      rows={promptSummaryRows}
      scanId={resolvedScanId}
      brandUrl={panel?.brand_url}
      brandName={brandLabel}
    />
  ) : null

  const showDeletedTabs = Array.isArray(deletedPrompts) && deletedPrompts.length > 0

  const summaryActions = user?.is_platform_admin ? (
    <PromptSummaryActions
      onOpenSummary={() => setPromptSummaryOpen(true)}
      onDownloadCsv={() => downloadPromptSummaryCsv(promptSummaryRows, { t, localeTag })}
      canDownload={promptSummaryRows.length > 0}
    />
  ) : null

  const viewTabs = showDeletedTabs ? (
    <div
      role="tablist"
      aria-label={t('prompts.tabActive')}
      className="inline-flex items-center gap-0.5 rounded-xl border border-gray-200 bg-gray-50/80 p-1 dark:border-white/10 dark:bg-zinc-800/60"
    >
      {[
        { id: 'active', label: t('prompts.tabActive') },
        { id: 'deleted', label: t('prompts.tabDeleted') },
      ].map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          aria-selected={promptsView === tab.id}
          onClick={() => setPromptsView(tab.id)}
          className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
            promptsView === tab.id
              ? 'bg-white text-crece-ink shadow-sm dark:bg-zinc-900 dark:text-zinc-100'
              : 'text-crece-muted hover:text-crece-ink dark:hover:text-zinc-200'
          }`}
        >
          {tab.label}
        </button>
      ))}
    </div>
  ) : null

  const listToolbar = showDeletedTabs || summaryActions ? (
    <div className="px-6 sm:px-8 pt-5 pb-4 border-b border-gray-100 dark:border-white/10">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {showDeletedTabs ? viewTabs : <span />}
        {summaryActions}
      </div>
    </div>
  ) : null

  const deletedSection = deletedLoading ? (
    <p className="text-sm text-crece-muted px-6 sm:px-8 py-10 text-center">
      {t('prompts.deletedLoading')}
    </p>
  ) : deletedError ? (
    <p className="text-sm text-red-800 dark:text-red-200 px-6 sm:px-8 py-10 text-center">
      {deletedError}
    </p>
  ) : !deletedPrompts?.length ? (
    <p className="text-sm text-crece-muted px-6 sm:px-8 py-10 text-center">
      {t('prompts.deletedEmpty')}
    </p>
  ) : (
    <div className="overflow-x-auto">
      <table className="w-full text-sm border-collapse">
        <colgroup>
          <col className="w-11 sm:w-12" />
          <col className="min-w-0" />
          <col className="w-[9rem] sm:w-44" />
          <col className="w-[7rem] sm:w-36" />
        </colgroup>
        <thead>
          <tr className="border-b border-zinc-200/75 dark:border-white/10 bg-zinc-50/85 dark:bg-zinc-900/90">
            <th
              scope="col"
              className="py-4 align-middle font-medium text-crece-muted dark:text-zinc-400 text-[11px] uppercase tracking-normal leading-snug px-3 sm:px-4 text-center tabular-nums"
            >
              #
            </th>
            <th
              scope="col"
              className="py-4 align-middle font-medium text-crece-muted dark:text-zinc-400 text-[11px] uppercase tracking-normal leading-snug pl-2 pr-4 sm:px-5 text-left"
            >
              {t('prompts.deletedColPrompt')}
            </th>
            <th
              scope="col"
              className="py-4 align-middle font-medium text-crece-muted dark:text-zinc-400 text-[11px] uppercase tracking-normal leading-snug px-3 sm:px-5 text-left whitespace-nowrap"
            >
              {t('prompts.deletedColDate')}
            </th>
            <th
              scope="col"
              className="py-4 align-middle font-medium text-crece-muted dark:text-zinc-400 text-[11px] uppercase tracking-normal leading-snug px-3 sm:px-5 text-center whitespace-nowrap"
            >
              {t('prompts.table.viewAnalysis')}
            </th>
          </tr>
        </thead>
        <tbody>
          {deletedPrompts.map((p, i) => {
            const dateLabel = p.deleted_at
              ? new Date(p.deleted_at).toLocaleString(localeTag, {
                  day: 'numeric',
                  month: 'short',
                  year: 'numeric',
                  hour: '2-digit',
                  minute: '2-digit',
                })
              : '—'
            const detailPath = p.last_scan_id
              ? `/prompts/p/${encodeURIComponent(p.id)}?scan_id=${encodeURIComponent(p.last_scan_id)}`
              : null
            return (
              <tr
                key={p.id}
                className="border-b border-zinc-200/75 dark:border-white/10 last:border-0 hover:bg-zinc-50/70 dark:hover:bg-zinc-800/60 transition-colors"
              >
                <td className="py-4 align-middle px-3 sm:px-4 text-center text-crece-muted tabular-nums">
                  {i + 1}
                </td>
                <td className="py-4 align-middle pl-2 pr-4 sm:px-5 leading-relaxed">
                  {detailPath ? (
                    <Link
                      to={detailPath}
                      className="block text-left text-sm font-medium text-crece-ink/90 dark:text-zinc-300 hover:text-emerald-800 dark:hover:text-crece-mint-hover underline-offset-2 hover:underline break-words"
                      title={p.text}
                    >
                      {p.text}
                    </Link>
                  ) : (
                    <span className="text-crece-ink dark:text-zinc-200">{p.text}</span>
                  )}
                </td>
                <td className="py-4 align-middle px-3 sm:px-5 text-crece-muted whitespace-nowrap">
                  {dateLabel}
                </td>
                <td className="py-4 align-middle px-3 sm:px-5 text-center whitespace-nowrap">
                  {detailPath ? (
                    <ArrowLink to={detailPath} className="text-xs">
                      {t('prompts.table.viewAnalysis')}
                    </ArrowLink>
                  ) : (
                    <span className="text-crece-muted/60">—</span>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )

  if (!brandPrompts.length) {
    return (
      <>
        <div className="w-full max-w-[1400px] mx-auto space-y-6">
          {pageHeader}
          <div className="crece-card overflow-hidden">
            {listToolbar}
            {promptsView === 'deleted' && showDeletedTabs ? (
              deletedSection
            ) : promptSet === 'secondary' ? (
              <div className="px-6 sm:px-8 py-6">
                <SecondaryPromptsComposer
                  brandId={panel.brand_id}
                  onStarted={async () => {
                    const d = await getPanel(scanId, panelViewProviders)
                    setPanel(d)
                    writeScanBundlePatch(scanId, { panel: d }, providerCacheKey)
                  }}
                />
              </div>
            ) : (
              <div className="px-6 sm:px-8 py-6 space-y-4">
                <p className="text-sm text-crece-muted leading-relaxed">{t('prompts.emptyNoPrompts')}</p>
              </div>
            )}
          </div>
        </div>
        {addPromptModal}
        {promptSummaryModal}
      </>
    )
  }

  if (!results_by_prompt.length) {
    return (
      <>
        <div className="w-full max-w-[1400px] mx-auto space-y-6">
          {pageHeader}
          {promptSet === 'secondary' ? (
            <SecondaryPromptsComposer
              brandId={panel.brand_id}
              onStarted={async () => {
                const d = await getPanel(scanId, panelViewProviders)
                setPanel(d)
                writeScanBundlePatch(scanId, { panel: d }, providerCacheKey)
              }}
            />
          ) : (
            <p className="text-crece-muted py-4">{t('prompts.empty')}</p>
          )}
        </div>
        {addPromptModal}
        {promptSummaryModal}
      </>
    )
  }

  return (
    <div className="w-full max-w-[1400px] mx-auto space-y-6 sm:space-y-8">
      {pageHeader}

      <div className="crece-card overflow-hidden min-h-[200px]">
        {showDeletedTabs ||
        summaryActions ||
        (promptsView === 'active' && canSelectPrompts && selectedPromptIds.length > 0) ? (
          <div className="px-6 sm:px-8 pt-5 pb-4 border-b border-gray-100 dark:border-white/10">
            <div className="flex flex-wrap items-center justify-between gap-3">
              {showDeletedTabs ? viewTabs : <span />}
              <div className="ml-auto flex shrink-0 flex-wrap items-center justify-end gap-3">
                {summaryActions}
                {promptsView === 'active' && promptSetEnabled && canSelectPrompts && selectedPromptIds.length > 0 ? (
                  <button
                    type="button"
                    disabled={movingPrompts || deletingPrompts}
                    onClick={handleMoveSelectedPrompts}
                    className="inline-flex items-center rounded-lg border border-gray-200/90 bg-white px-3 py-1.5 text-sm font-medium text-crece-ink shadow-sm transition-colors hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800/80"
                  >
                    {movingPrompts
                      ? t('prompts.moveBusy')
                      : promptSet === 'secondary'
                        ? t('prompts.moveToPrimary')
                        : t('prompts.moveToSecondary')}
                  </button>
                ) : null}
                {promptsView === 'active' && canSelectPrompts && selectedPromptIds.length > 0 ? (
                  <button
                    type="button"
                    disabled={!canDeleteSelected || deletingPrompts}
                    onClick={handleDeleteSelectedPrompts}
                    className="text-sm font-semibold text-rose-700 hover:underline disabled:cursor-not-allowed disabled:opacity-40 dark:text-rose-400 dark:hover:text-rose-300"
                  >
                    {deletingPrompts
                      ? t('prompts.deleteBusy')
                      : t('prompts.deletePrompts', { n: selectedPromptIds.length })}
                  </button>
                ) : null}
              </div>
            </div>
          </div>
        ) : null}
        {promptsView === 'deleted' && showDeletedTabs ? (
          deletedSection
        ) : (
          <PromptResultsByPromptTable
            results_by_prompt={tableResults}
            providers={providers}
            scanId={resolvedScanId}
            scanStartedAt={panel?.scan_started_at}
            showLastScanLine={false}
            selectionEnabled={canSelectPrompts}
            selectedPromptIds={selectedPromptIds}
            onTogglePromptSelected={togglePromptSelected}
            onToggleSelectAll={toggleSelectAllPrompts}
            runsPerLlm={panel.runs_per_llm ?? 2}
            showVisibilityChange
            scanLive={Boolean(panel?.scan_live)}
          />
        )}
      </div>

      {addPromptModal}
      {promptSummaryModal}
    </div>
  )
}

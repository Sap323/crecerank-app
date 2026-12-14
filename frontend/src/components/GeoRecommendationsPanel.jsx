import { useState, useEffect, useMemo, useCallback } from 'react'
import { getGeoRecommendations, saveGeoActionableDone } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'
import LoadingQuipRotator from './LoadingQuipRotator.jsx'
import { GeoAuditTable, GeoCrawlerTable } from './GeoAuditCrawlerTables.jsx'
import {
  ALL_DISPLAY_STATUSES,
  FILTER_CHIP_STATUSES,
  bucketByRelevance,
  countByStatus,
  sortChecks,
  statusStyles,
} from '../utils/geoActionablesShared.js'
import { localizeActionableText, localizedActionableTitle } from '../utils/geoActionableI18n.js'

function statusLabel(status, t) {
  const m = {
    pass: t('dashboard.geoActionStatusPass'),
    warn: t('dashboard.geoActionStatusWarn'),
    fail: t('dashboard.geoActionStatusFail'),
    unknown: t('dashboard.geoActionStatusUnknown'),
  }
  return m[status] || status
}

const LISTADO_PRENSA_CATS = new Set(['news_press', 'blog_listicle'])

function _sourceCategoryFromCheck(c) {
  if (typeof c?.id !== 'string' || !c.id.startsWith('src_geo_')) return null
  const s = c.sources
  if (Array.isArray(s) && s.length >= 3 && typeof s[2] === 'string') return s[2]
  return null
}

function isListadoPrensaSourceCheck(c) {
  const cat = _sourceCategoryFromCheck(c)
  if (cat) return LISTADO_PRENSA_CATS.has(cat)
  const title = c?.title || ''
  return title.includes('Listado o blog') || title.includes('Prensa / noticia')
}

function limitDashboardListadoPrensa(checks) {
  let lpShown = 0
  const out = []
  for (const c of checks) {
    if (isListadoPrensaSourceCheck(c)) {
      if (lpShown < 3) {
        out.push(c)
        lpShown += 1
      }
    } else {
      out.push(c)
    }
  }
  return out
}

function GeoActionableCard({
  c,
  doneMap,
  geoTrialLocked,
  onToggleDone,
  savingId,
  t,
  isEn,
}) {
  const done = Boolean(doneMap[c.id])
  const busy = savingId === c.id
  const displayTitle = localizedActionableTitle(c, isEn)
  const displaySummary = localizeActionableText(c.summary, isEn)

  async function onCheckChange(e) {
    e.stopPropagation()
    if (geoTrialLocked || busy) return
    const next = !done
    await onToggleDone(c.id, next)
  }

  return (
    <div
      className={`flex flex-col h-full min-h-[11rem] rounded-2xl border-2 border-black/8 dark:border-white/12 bg-white dark:bg-zinc-900/85 shadow-sm overflow-hidden transition-opacity ${
        done ? 'opacity-70' : ''
      }`}
    >
      <div className="p-4 flex flex-col flex-1 gap-2">
        <div className="flex items-start gap-3 min-w-0">
          <label className="mt-0.5 flex shrink-0 cursor-pointer select-none" title={t('dashboard.geoActionDoneHint')}>
            <input
              type="checkbox"
              checked={done}
              disabled={geoTrialLocked || busy}
              onChange={onCheckChange}
              className="h-4 w-4 rounded border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-white/20 dark:bg-zinc-800"
            />
          </label>
          <div className="min-w-0 flex-1 flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center gap-2 gap-y-1">
              <span
                className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-bold ${statusStyles(c.status)}`}
              >
                {statusLabel(c.status, t)}
              </span>
              <span className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted">
                {t('dashboard.geoActionRelevance')} {c.relevance ?? '—'}
              </span>
            </div>
            <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100 leading-snug">{displayTitle}</h3>
            <p className="text-sm text-crece-muted dark:text-zinc-400 line-clamp-4">{displaySummary}</p>
            {c.primary_url ? (
              <p className="text-xs mt-1">
                <a
                  href={c.primary_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-crece-ink dark:text-emerald-400 underline break-all hover:text-crece-mint-hover"
                >
                  {c.primary_url}
                </a>
              </p>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  )
}

/**
 * @param {{
 *   embedded?: boolean,
 *   panelGeo?: object | null,
 *   parentLoading?: boolean,
 *   scanId?: string | null,
 *   geoActionablesDone?: Record<string, boolean>,
 *   onGeoActionablesDoneChange?: (next: Record<string, boolean>) => void,
 *   geoTrialLocked?: boolean,
 * }} props
 */
export default function GeoRecommendationsPanel({
  embedded = false,
  panelGeo,
  parentLoading = false,
  scanId = null,
  geoActionablesDone = null,
  onGeoActionablesDoneChange = null,
  geoTrialLocked = false,
}) {
  const { t, locale } = useI18n()
  const isEn = String(locale || '').toLowerCase().startsWith('en')
  const [fetched, setFetched] = useState(null)
  const [error, setError] = useState(null)
  const [loadingRemote, setLoadingRemote] = useState(false)
  const [visible, setVisible] = useState(() => new Set(ALL_DISPLAY_STATUSES))
  const [savingId, setSavingId] = useState(null)
  const [actionError, setActionError] = useState(null)

  useEffect(() => {
    if (embedded) return
    let cancelled = false
    const run = async () => {
      setLoadingRemote(true)
      setError(null)
      try {
        const d = await getGeoRecommendations()
        if (!cancelled) setFetched(d)
      } catch (e) {
        if (!cancelled) setError(e.message || 'Error')
      } finally {
        if (!cancelled) setLoadingRemote(false)
      }
    }
    run()
    return () => {
      cancelled = true
    }
  }, [embedded])

  const loading = embedded ? parentLoading : loadingRemote
  const data = embedded ? panelGeo : fetched

  const doneMap = useMemo(() => {
    const fromProp = embedded && geoActionablesDone && typeof geoActionablesDone === 'object' ? geoActionablesDone : null
    const fromData = !embedded && data?.geo_actionables_done && typeof data.geo_actionables_done === 'object'
      ? data.geo_actionables_done
      : null
    return { ...(fromData || {}), ...(fromProp || {}) }
  }, [embedded, geoActionablesDone, data?.geo_actionables_done])

  const checksRaw = data?.checks || []
  const checks = useMemo(
    () => (embedded ? limitDashboardListadoPrensa(checksRaw) : checksRaw),
    [embedded, checksRaw],
  )
  const counts = useMemo(() => countByStatus(checks), [checks])
  const filtered = useMemo(() => checks.filter((c) => visible.has(c.status)), [checks, visible])
  const buckets = useMemo(() => bucketByRelevance(filtered), [filtered])

  const onToggleDone = useCallback(
    async (checkId, done) => {
      setActionError(null)
      setSavingId(checkId)
      try {
        const r = await saveGeoActionableDone(checkId, done)
        const next = r?.geo_actionables_done && typeof r.geo_actionables_done === 'object' ? r.geo_actionables_done : {}
        onGeoActionablesDoneChange?.(next)
        if (!embedded) {
          setFetched((prev) => (prev && typeof prev === 'object' ? { ...prev, geo_actionables_done: next } : prev))
        }
      } catch (e) {
        setActionError(e?.message || 'Error')
      } finally {
        setSavingId(null)
      }
    },
    [embedded, onGeoActionablesDoneChange],
  )

  function selectOnly(st) {
    setVisible(new Set([st]))
  }

  function showAllStatuses() {
    setVisible(new Set(ALL_DISPLAY_STATUSES))
  }

  const allVisible =
    visible.size === ALL_DISPLAY_STATUSES.length && ALL_DISPLAY_STATUSES.every((s) => visible.has(s))

  const relevanceSections = [
    { key: 'high', items: buckets.high, titleKey: 'dashboard.geoRelevanceBandHigh' },
    { key: 'mid', items: buckets.mid, titleKey: 'dashboard.geoRelevanceBandMid' },
    { key: 'low', items: buckets.low, titleKey: 'dashboard.geoRelevanceBandLow' },
  ]

  if (loading) {
    return (
      <div className={`space-y-3 text-crece-muted ${embedded ? 'py-2' : 'py-8 max-w-5xl'}`}>
        <p className={`font-medium text-crece-ink dark:text-zinc-100 ${embedded ? 'text-sm' : ''}`}>
          {t('dashboard.geoActionablesLoading')}
        </p>
        <LoadingQuipRotator
          className={`text-sm max-w-xl ${embedded ? '' : 'text-crece-muted'}`}
          intervalMs={3000}
        />
        {!embedded && (
          <div className="h-1.5 w-full max-w-md rounded-full bg-gray-200 dark:bg-zinc-700 overflow-hidden">
            <div className="h-full w-1/3 rounded-full bg-crece-mint animate-pulse" />
          </div>
        )}
      </div>
    )
  }

  if (error) {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900 max-w-xl dark:bg-red-950/40 dark:border-red-500/30 dark:text-red-100">
        {error}
      </div>
    )
  }

  if (embedded && !parentLoading && !scanId) {
    return <p className="text-sm text-crece-muted">{t('dashboard.geoActionablesNeedScan')}</p>
  }

  if (embedded && !parentLoading && scanId && (panelGeo === null || panelGeo === undefined)) {
    return <p className="text-sm text-crece-muted">{t('dashboard.geoActionablesOldScan')}</p>
  }

  if (data?.geo_pending && (!checks || checks.length === 0)) {
    return (
      <p className="text-sm text-crece-muted">
        {data.message || t('dashboard.geoActionablesPending')}
      </p>
    )
  }

  const showAudit = Boolean(data?.audit_summary?.pillars?.length)
  const crawlerRows = data?.ai_crawler_access

  const inner = (
    <>
      {!embedded && (
        <div className="mb-8">
          <h1 className="text-2xl font-semibold text-crece-ink dark:text-zinc-100">{t('dashboard.geoActionablesTitle')}</h1>
          <p className="text-sm text-crece-muted mt-1 max-w-2xl">{t('dashboard.geoActionablesPageIntro')}</p>
        </div>
      )}

      {data?.geo_error && (
        <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900 dark:bg-red-950/35 dark:border-red-400/30 dark:text-red-100">
          {t('dashboard.geoActionablesGeoError')} {data.geo_error}
        </div>
      )}

      {!data?.dataforseo_configured && (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950 dark:bg-amber-950/30 dark:border-amber-500/35 dark:text-amber-100">
          <strong>{t('dashboard.geoActionablesDfsMissing')}</strong>{' '}
          {t('dashboard.geoActionablesDfsMissingBody')}
        </div>
      )}

      {showAudit ? <GeoAuditTable summary={data.audit_summary} t={t} /> : null}
      {Array.isArray(crawlerRows) && crawlerRows.length > 0 ? (
        <GeoCrawlerTable rows={crawlerRows} t={t} />
      ) : null}

      {actionError ? (
        <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-900 dark:bg-red-950/35 dark:border-red-400/30 dark:text-red-100">
          {actionError}
        </div>
      ) : null}

      {checks.length > 0 && (
        <div className="space-y-3 mb-6">
          <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted">
            {t('dashboard.geoActionablesFilterStatus')}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={showAllStatuses}
              className={`rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors ${
                allVisible
                  ? 'border-crece-mint bg-crece-mint-soft text-crece-ink dark:bg-emerald-950/50 dark:text-emerald-100'
                  : 'border-gray-200 bg-white dark:bg-zinc-800 dark:border-white/10 text-crece-muted hover:border-gray-300'
              }`}
            >
              {t('dashboard.geoActionablesAll')} ({checks.length})
            </button>
            {FILTER_CHIP_STATUSES.map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => selectOnly(st)}
                className={`rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors ${
                  visible.size === 1 && visible.has(st)
                    ? `${statusStyles(st)} border-current`
                    : 'border-gray-200 bg-gray-50 dark:bg-zinc-800 dark:border-white/10 text-crece-muted hover:border-gray-300'
                }`}
              >
                {statusLabel(st, t)} ({counts[st] ?? 0})
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-8">
        {relevanceSections.map(({ key, items, titleKey }) => {
          if (items.length === 0) return null
          return (
            <div key={key}>
              <h3 className="text-sm font-bold uppercase tracking-wide text-crece-ink dark:text-zinc-200 mb-4 border-b border-black/5 dark:border-white/10 pb-2">
                {t(titleKey)}{' '}
                <span className="font-normal text-crece-muted normal-case">({items.length})</span>
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 items-stretch">
                {items.map((c) => (
                  <GeoActionableCard
                    key={c.id}
                    c={c}
                    doneMap={doneMap}
                    geoTrialLocked={geoTrialLocked}
                    onToggleDone={onToggleDone}
                    savingId={savingId}
                    t={t}
                    isEn={isEn}
                  />
                ))}
              </div>
            </div>
          )
        })}
      </div>

      {checks.length === 0 && !data?.geo_pending && (
        <p className="text-sm text-crece-muted mt-6">{t('dashboard.geoActionablesEmpty')}</p>
      )}
      {checks.length > 0 && filtered.length === 0 && (
        <p className="text-sm text-crece-muted mt-6">{t('dashboard.geoActionablesNoneFiltered')}</p>
      )}
    </>
  )

  if (embedded) {
    return <div className="min-w-0">{inner}</div>
  }

  return <div className="max-w-5xl space-y-8">{inner}</div>
}

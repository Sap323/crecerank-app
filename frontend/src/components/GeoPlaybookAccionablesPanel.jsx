import { useCallback, useEffect, useMemo, useState } from 'react'
import { fetchGeoPlaybook, generateGeoPlaybook, playbookContentBrief, saveGeoActionableDone } from '../api'
import { GEO_PLAYBOOK_REFRESH_EVENT } from './GeoGenerateActionablesPanel.jsx'
import AdminGeoPlaybookTestingMonths from './AdminGeoPlaybookTestingMonths.jsx'
import { computeFortnightProgressLive } from '../utils/geoPlaybookUtils.js'
import { readGeoActionablesCache, writeGeoActionablesCache } from '../utils/geoActionablesCache.js'
import PageLoadingSplash from './PageLoadingSplash.jsx'

export default function GeoPlaybookAccionablesPanel({ brandId = '', t, isEn = false, localeTag = 'es-AR' }) {
  const [data, setData] = useState(() => readGeoActionablesCache('playbook', brandId))
  const [loading, setLoading] = useState(() => !readGeoActionablesCache('playbook', brandId))
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const [liveDoneMap, setLiveDoneMap] = useState(() => {
    const cached = readGeoActionablesCache('playbook', brandId)
    const m = cached?.geo_actionables_done
    return m && typeof m === 'object' ? { ...m } : {}
  })
  const [savingId, setSavingId] = useState('')
  const [actionError, setActionError] = useState('')

  const applyPayload = useCallback(
    (payload) => {
      setData(payload)
      const m = payload?.geo_actionables_done
      setLiveDoneMap(m && typeof m === 'object' ? { ...m } : {})
      if (payload?.months?.length) writeGeoActionablesCache('playbook', brandId, payload)
    },
    [brandId],
  )

  const load = useCallback(async () => {
    if (!brandId) {
      setData(null)
      setLoading(false)
      return
    }
    const cached = readGeoActionablesCache('playbook', brandId)
    if (cached) {
      applyPayload(cached)
      setLoading(false)
    } else {
      setLoading(true)
    }
    setError('')
    try {
      const payload = await fetchGeoPlaybook({ brandId })
      applyPayload(payload)
    } catch {
      if (!cached) setError(t('geoPlaybook.genericError'))
    } finally {
      setLoading(false)
    }
  }, [brandId, applyPayload, t])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    const onRefresh = () => {
      void load()
    }
    window.addEventListener(GEO_PLAYBOOK_REFRESH_EVENT, onRefresh)
    return () => window.removeEventListener(GEO_PLAYBOOK_REFRESH_EVENT, onRefresh)
  }, [load])

  const onGenerate = useCallback(async () => {
    if (!brandId) return
    setGenerating(true)
    setActionError('')
    setError('')
    try {
      const payload = await generateGeoPlaybook({ brandId })
      applyPayload(payload)
    } catch {
      setActionError(t('geoPlaybook.genericError'))
    } finally {
      setGenerating(false)
    }
  }, [brandId, applyPayload, t])

  const onToggleDone = useCallback(
    async (checkId, done) => {
      if (!brandId) return
      setActionError('')
      setSavingId(checkId)
      setLiveDoneMap((prev) => ({ ...prev, [checkId]: done }))
      try {
        const r = await saveGeoActionableDone(checkId, done, { brandId })
        if (r?.geo_actionables_done && typeof r.geo_actionables_done === 'object') {
          setLiveDoneMap(r.geo_actionables_done)
          setData((prev) =>
            prev && typeof prev === 'object' ? { ...prev, geo_actionables_done: r.geo_actionables_done } : prev,
          )
        }
      } catch (e) {
        const m = data?.geo_actionables_done
        setLiveDoneMap(m && typeof m === 'object' ? { ...m } : {})
        setActionError(t('geoPlaybook.genericError'))
      } finally {
        setSavingId('')
      }
    },
    [brandId, data?.geo_actionables_done],
  )

  const liveProgramProgress = useMemo(() => {
    const months = data?.months || []
    const isTrial = data?.simulate_access === 'trial'
    let done = 0
    let total = 0
    for (const month of months) {
      for (const fn of month.fortnights || []) {
        if (isTrial && fn.blurred) continue
        const p = computeFortnightProgressLive(fn, liveDoneMap)
        done += p.done
        total += p.total
      }
    }
    return { done, total, pending: Math.max(0, total - done) }
  }, [data?.months, data?.simulate_access, liveDoneMap])

  const progressPct =
    liveProgramProgress.total > 0
      ? Math.round((liveProgramProgress.done / liveProgramProgress.total) * 100)
      : 0

  const hasMonths = Boolean(data?.months?.length)
  const hasDigest = Boolean(data?.has_digest)
  const generateLabel = generating
    ? t('geoPlaybook.generating')
    : hasMonths
      ? t('geoPlaybook.generateAgain')
      : t('geoPlaybook.generateCta')

  const generateBar = brandId ? (
    <section className="crece-card space-y-3 p-4 sm:p-6">
      <p className="text-sm text-crece-muted">{t('geoPlaybook.generateHint')}</p>
      {!hasDigest ? <p className="text-sm text-crece-muted">{t('geoPlaybook.needDigestFirst')}</p> : null}
      <button
        type="button"
        onClick={onGenerate}
        disabled={generating || !hasDigest}
        className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
      >
        {generateLabel}
      </button>
    </section>
  ) : null

  if (!brandId) {
    return <p className="text-sm text-crece-muted">{t('geoPlaybook.emptyProgram')}</p>
  }

  if (loading && !data) {
    return (
      <PageLoadingSplash
        ariaLabel={t('geoAccionables.loadingAria')}
        title={t('geoAccionables.loadingTitle')}
        showRotatingQuips
        quipIntervalMs={3000}
      />
    )
  }

  if (error) {
    return (
      <div className="space-y-4">
        {generateBar}
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900 dark:bg-red-950/40 dark:border-red-500/30 dark:text-red-100">
          {error}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {generateBar}
      {actionError ? (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-900 dark:bg-red-950/35 dark:border-red-400/30 dark:text-red-100">
          {actionError}
        </div>
      ) : null}
      {!hasMonths && !generating ? (
        <p className="text-sm text-crece-muted">{t('geoPlaybook.emptyProgram')}</p>
      ) : null}
      {hasMonths && liveProgramProgress.total > 0 ? (
        <div className="rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900/70 px-4 sm:px-5 py-4">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('geoPlaybook.progressActive')}</p>
            <p className="text-sm text-crece-muted">
              {liveProgramProgress.done}/{liveProgramProgress.total} · {progressPct}%
            </p>
          </div>
          <div className="h-2 rounded-full bg-zinc-200 dark:bg-zinc-800 overflow-hidden">
            <div
              className="h-full rounded-full bg-crece-mint transition-all duration-300"
              style={{ width: `${Math.max(0, Math.min(100, progressPct))}%` }}
            />
          </div>
        </div>
      ) : null}
      {hasMonths ? (
        <AdminGeoPlaybookTestingMonths
          months={data.months || []}
          doneMap={liveDoneMap}
          t={t}
          isEn={isEn}
          localeTag={localeTag}
          programAnchorAt={data.program_anchor_at || ''}
          readOnly={false}
          onToggleDone={onToggleDone}
          savingId={savingId}
          showLockedPlaceholder={data.simulate_access === 'trial'}
          defaultOpenMonth={null}
          learnByTaskType={data.learn_by_task_type || {}}
          brandId={brandId}
          contentBriefFn={playbookContentBrief}
          fullWidth
          excludeBlurredProgress={data.simulate_access === 'trial'}
        />
      ) : null}
    </div>
  )
}

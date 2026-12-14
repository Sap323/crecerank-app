import { useCallback, useEffect, useMemo, useState } from 'react'
import { fetchGeoPlaybook, saveGeoActionableDone } from '../api'
import GeoPlaybookMonths from './GeoPlaybookMonths.jsx'
import { computeFortnightProgressLive } from '../utils/geoPlaybookUtils.js'
import OnboardingTour from './OnboardingTour.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import { CRECE_SCAN_COMPLETED_EVENT } from '../utils/scanCompleteCelebration.js'
import { ONBOARDING_GEO_PLAYBOOK_KEY } from '../utils/onboardingStorage.js'

const PLAYBOOK_ONBOARDING_STEPS = [
  {
    selectors: '[data-onboarding="geo-playbook-program"]',
    titleKey: 'geoPlaybook.onboarding.programTitle',
    bodyKey: 'geoPlaybook.onboarding.programBody',
  },
  {
    selectors: '[data-onboarding="geo-playbook-month"]',
    titleKey: 'geoPlaybook.onboarding.monthTitle',
    bodyKey: 'geoPlaybook.onboarding.monthBody',
  },
  {
    selectors: 'input[type="checkbox"]',
    titleKey: 'geoPlaybook.onboarding.checkTitle',
    bodyKey: 'geoPlaybook.onboarding.checkBody',
  },
]

export default function GeoPlaybookView({ brandId = '' }) {
  const { t, localeTag } = useI18n()
  const isEn = String(localeTag || '').toLowerCase().startsWith('en')
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [savingId, setSavingId] = useState('')
  const [actionError, setActionError] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const payload = await fetchGeoPlaybook({ brandId })
      setData(payload)
    } catch (e) {
      setError(e.message || 'Error')
      setData(null)
    } finally {
      setLoading(false)
    }
  }, [brandId])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    const onScanDone = () => void load()
    window.addEventListener(CRECE_SCAN_COMPLETED_EVENT, onScanDone)
    return () => window.removeEventListener(CRECE_SCAN_COMPLETED_EVENT, onScanDone)
  }, [load])

  const doneMap = useMemo(() => {
    const m = data?.geo_actionables_done
    return m && typeof m === 'object' ? m : {}
  }, [data?.geo_actionables_done])

  const mergeDone = useCallback((checkId, done, apiMap) => {
    const next = apiMap && typeof apiMap === 'object' ? { ...apiMap } : { ...doneMap }
    if (done) next[checkId] = true
    else next[checkId] = false
    return next
  }, [doneMap])

  const onToggleDone = useCallback(async (checkId, done) => {
    setActionError(null)
    setSavingId(checkId)
    try {
      const r = await saveGeoActionableDone(checkId, done, { brandId })
      const next = mergeDone(checkId, done, r?.geo_actionables_done)
      setData((prev) => (prev && typeof prev === 'object' ? { ...prev, geo_actionables_done: next } : prev))
    } catch (e) {
      setActionError(e?.message || 'Error')
    } finally {
      setSavingId('')
    }
  }, [mergeDone, brandId])

  const liveProgramProgress = useMemo(() => {
    const months = data?.months || []
    const isTrial = data?.simulate_access === 'trial'
    let done = 0
    let total = 0
    for (const month of months) {
      for (const fn of month.fortnights || []) {
        if (isTrial && fn.blurred) continue
        if (!isTrial && fn.locked) continue
        const p = computeFortnightProgressLive(fn, doneMap)
        done += p.done
        total += p.total
      }
    }
    return { done, total, pending: Math.max(0, total - done) }
  }, [data?.months, data?.simulate_access, doneMap])

  const progressScope = {
    done: liveProgramProgress.done,
    total: liveProgramProgress.total,
    label:
      data?.simulate_access === 'trial' ? t('geoPlaybook.progressUnlocked') : t('geoPlaybook.progressActive'),
  }
  const progressPct =
    progressScope.total > 0 ? Math.round((progressScope.done / progressScope.total) * 100) : 0

  if (loading && !data) {
    return <p className="text-sm text-crece-muted">{t('geoPlaybook.loading')}</p>
  }

  if (error) {
    return <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
  }

  return (
    <div className="space-y-4">
      <p data-onboarding="geo-playbook-intro" className="text-sm text-crece-muted max-w-3xl">
        {t('geoPlaybook.intro')}
      </p>
      {Array.isArray(data?.warnings) && data.warnings.length > 0 ? (
        <ul className="text-xs text-amber-800 dark:text-amber-200 list-disc pl-4 max-w-3xl">
          {data.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      ) : null}
      {actionError ? (
        <p className="text-sm text-red-600 dark:text-red-400">{actionError}</p>
      ) : null}
      {progressScope.total > 0 ? (
        <div
          data-onboarding="geo-playbook-progress"
          className="rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900/70 px-4 sm:px-5 py-4 max-w-5xl"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{progressScope.label}</p>
            <p className="text-sm text-crece-muted">
              {progressScope.done}/{progressScope.total} · {progressPct}%
            </p>
          </div>
          <div className="h-2 rounded-full bg-zinc-200 dark:bg-zinc-800 overflow-hidden">
            <div
              className="h-full rounded-full bg-crece-mint transition-all duration-300"
              style={{ width: `${Math.max(0, Math.min(100, progressPct))}%` }}
            />
          </div>
          <p className="text-xs text-crece-muted mt-2">{t('geoPlaybook.progressHint')}</p>
        </div>
      ) : null}
      <GeoPlaybookMonths
        months={data?.months || []}
        doneMap={doneMap}
        t={t}
        isEn={isEn}
        localeTag={localeTag}
        programAnchorAt={data?.program_anchor_at || ''}
        onToggleDone={onToggleDone}
        readOnly={false}
        showLockedPlaceholder
        defaultOpenMonth={null}
        savingId={savingId}
      />
      <OnboardingTour storageKey={ONBOARDING_GEO_PLAYBOOK_KEY} steps={PLAYBOOK_ONBOARDING_STEPS} enabled={Boolean(data?.months?.length)} />
    </div>
  )
}

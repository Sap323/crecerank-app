import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { generateGeoDigest, getGeoDigestLatest, getGeoDigestRun } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'
import {
  CompetitorCards,
  ContentGapCards,
  DirectoryCards,
  TechnicalTable,
  UgcList,
} from '../pages/AdminGeoDigest.jsx'
import { isAppleIapApp, isIosApp } from '../utils/nativeApp.js'
import { isTrialPlanRestricted } from '../utils/planAccess.js'
import { profilePaymentsPath } from '../utils/profilePaymentsNav.js'
import { readGeoActionablesCache, writeGeoActionablesCache } from '../utils/geoActionablesCache.js'

export const GENERATE_HOLD_MS = 180000
export const GEO_PLAYBOOK_REFRESH_EVENT = 'crece-geo-playbook-refresh'
const POLL_MS = 3000
const TRIAL_UNLOCKED_SECTIONS = 4
const MEASUREMENT_CHECKS = new Set(['ga4', 'ga4_connected', 'gsc', 'bing_webmaster'])
const CREDIBILITY_ROWS = [
  ['about_page', 'Página “Sobre nosotros”'],
  ['privacy_page', 'Política de privacidad'],
  ['blog_authors', 'Autor visible en los artículos'],
  ['blog_toc', 'Índice del artículo'],
  ['blog_tldr', 'Resumen al inicio (TL;DR)'],
  ['blog_faq', 'Preguntas frecuentes (FAQ)'],
  ['blog_headings', 'Jerarquía H1/H2/H3'],
  ['blog_urls', 'URLs limpias'],
  ['blog_speed', 'Velocidad de carga'],
]
const CREDIBILITY_CHECKS = new Set(CREDIBILITY_ROWS.map(([id]) => id))

function credibilityChecklist(stored) {
  const byId = new Map((stored || []).map((item) => [checkId(item), item]))
  return CREDIBILITY_ROWS.map(([id, title]) => {
    const found = byId.get(id)
    if (found) return found
    return {
      id: `technical:${id}`,
      kind: 'technical',
      title,
      ok: false,
      payload: { check_id: id, title, status: 'unknown', summary: 'No data' },
    }
  })
}
const MEASUREMENT_LIVE = new Set(['ga4_connected'])

function checkId(item) {
  return item?.payload?.check_id || ''
}

function splitTechnicalItems(items) {
  const technical = []
  const measurement = []
  const credibility = []
  for (const item of items || []) {
    const id = checkId(item)
    if (MEASUREMENT_CHECKS.has(id)) measurement.push(item)
    else if (CREDIBILITY_CHECKS.has(id)) credibility.push(item)
    else technical.push(item)
  }
  return { technical, measurement, credibility }
}

function countOk(items) {
  return (items || []).filter((it) => it.ok || it.done || it.payload?.status === 'pass').length
}

const DIGEST_STEP_KEYS = {
  queued: 'stepQueued',
  technical: 'stepTechnical',
  credibility: 'stepCredibility',
  ugc: 'stepUgc',
  'content:expand': 'stepTopics',
  'content:intents': 'stepIntents',
  'content:volume': 'stepVolume',
  'content:difficulty': 'stepDifficulty',
  'content:sitemap': 'stepSitemap',
  'content:serp': 'stepSerp',
  'content:headlines': 'stepHeadlines',
  directories: 'stepDirectories',
  'content:directories': 'stepDirectories',
  competitors: 'stepCompetitors',
  'content:competitors': 'stepCompetitors',
  persist: 'stepPersist',
  done: 'stepDone',
}

function digestStepLabel(step, tx) {
  if (!step) return ''
  return tx(DIGEST_STEP_KEYS[step] || 'stepWorking')
}

function fmtDate(iso, localeTag) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(localeTag || undefined, { dateStyle: 'medium', timeStyle: 'short' })
  } catch {
    return String(iso)
  }
}

function Chevron({ open }) {
  return (
    <svg
      viewBox="0 0 20 20"
      className={`h-5 w-5 shrink-0 text-crece-muted transition-transform ${open ? 'rotate-180' : ''}`}
      aria-hidden
    >
      <path
        fill="currentColor"
        d="M5.23 7.21a.75.75 0 0 1 1.06.02L10 11.17l3.71-3.94a.75.75 0 1 1 1.08 1.04l-4.25 4.5a.75.75 0 0 1-1.08 0l-4.25-4.5a.75.75 0 0 1 .02-1.06z"
      />
    </svg>
  )
}

function DigestAccordion({ n, title, summary, hint, open, onToggle, locked = false, children }) {
  const { t } = useI18n()
  const panelId = `geo-digest-section-${n}`
  return (
    <section
      className={`crece-card overflow-hidden ${
        locked ? 'border-zinc-200/80 dark:border-zinc-700/80 bg-zinc-50/50 dark:bg-zinc-900/40' : ''
      }`}
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={onToggle}
        className="flex w-full items-start gap-3 px-4 py-4 text-left sm:px-6 sm:py-5"
      >
        <span className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-crece-mint/40 text-sm font-bold text-zinc-950">
          {n}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-base font-semibold text-crece-ink dark:text-zinc-100">
            {title}
            {locked ? (
              <span className="ml-2 inline-flex rounded-full bg-zinc-200/80 px-2 py-0.5 text-[11px] font-bold uppercase tracking-wide text-zinc-700 dark:bg-zinc-700/80 dark:text-zinc-200">
                {t('geoPlaybook.planLockedBadge')}
              </span>
            ) : null}
          </span>
          {summary ? <span className="mt-0.5 block text-xs text-crece-muted">{summary}</span> : null}
        </span>
        <Chevron open={open} />
      </button>
      {open ? (
        locked ? (
          <div id={panelId} className="relative min-h-[12rem] border-t border-black/8 dark:border-white/10">
            <div className="pointer-events-none select-none px-4 py-4 opacity-60 blur-[6px] saturate-50 sm:px-6">
              {hint ? <p className="text-xs text-crece-muted">{hint}</p> : null}
              {children}
            </div>
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-white/55 px-6 py-10 text-center backdrop-blur-[2px] dark:bg-zinc-900/55">
              <p className="max-w-sm text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.digest.blurTitle')}</p>
              <p className="max-w-sm text-xs text-crece-muted">{t('geoAccionables.digest.blurBody')}</p>
              {isIosApp() && !isAppleIapApp() ? null : (
                <Link
                  to={profilePaymentsPath()}
                  className="inline-flex items-center rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-crece-ink hover:opacity-90"
                >
                  {t('geoPlaybook.upgradeCta')}
                </Link>
              )}
            </div>
          </div>
        ) : (
          <div id={panelId} className="space-y-3 border-t border-black/8 px-4 py-4 dark:border-white/10 sm:px-6">
            {hint ? <p className="text-xs text-crece-muted">{hint}</p> : null}
            {children}
          </div>
        )
      ) : null}
    </section>
  )
}

export default function GeoGenerateActionablesPanel({ brandId = '', holdMs = GENERATE_HOLD_MS, user = null }) {
  const { t, localeTag } = useI18n()
  const gd = useCallback((k, vars) => t(`adminTesting.geoDigest.${k}`, vars), [t])
  const tx = useCallback((k, vars) => t(`geoAccionables.digest.${k}`, vars), [t])

  const [run, setRun] = useState(() => readGeoActionablesCache('digest', brandId))
  const [loading, setLoading] = useState(() => !readGeoActionablesCache('digest', brandId))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [progress, setProgress] = useState(0)
  const [openKey, setOpenKey] = useState('')
  const holdUntilRef = useRef(0)
  const startedAtRef = useRef(0)
  const apiReadyRef = useRef(false)
  const [pollId, setPollId] = useState('')

  const loadLatest = useCallback(async () => {
    const cached = readGeoActionablesCache('digest', brandId)
    if (cached) {
      setRun(cached)
      setLoading(false)
    } else {
      setLoading(true)
    }
    setError('')
    try {
      const d = await getGeoDigestLatest()
      const latest = d?.run || null
      setRun(latest)
      if (latest?.status === 'done') writeGeoActionablesCache('digest', brandId, latest)
      if (latest?.running) {
        setPollId(latest.id || '')
        apiReadyRef.current = false
        startedAtRef.current = Date.now()
        holdUntilRef.current = 0
        setGenerating(true)
        setProgress(12)
      } else {
        setPollId('')
        setGenerating(false)
      }
    } catch {
      if (!cached) {
        setError(tx('genericError'))
        setRun(null)
      }
    } finally {
      setLoading(false)
    }
  }, [tx, brandId])

  useEffect(() => {
    void loadLatest()
  }, [loadLatest, brandId])

  useEffect(() => {
    if (!generating) return undefined
    const tick = setInterval(() => {
      const elapsed = Date.now() - (startedAtRef.current || Date.now())
      const holdUntil = holdUntilRef.current || 0
      const ready = apiReadyRef.current
      const raw = holdMs > 0 ? Math.min(1, elapsed / holdMs) : 1
      const eased = 1 - (1 - raw) ** 1.35
      if (ready && Date.now() >= holdUntil) {
        setProgress(100)
        setGenerating(false)
        setBusy(false)
        return
      }
      setProgress(Math.round(Math.min(ready ? 97 : 92, Math.max(6, eased * 100))))
    }, 200)
    return () => clearInterval(tick)
  }, [generating, holdMs])

  useEffect(() => {
    if (!generating || !pollId) return undefined
    const poll = async () => {
      try {
        const d = await getGeoDigestRun(pollId)
        setRun(d)
        if (d?.error_message && !d?.running) {
          apiReadyRef.current = true
          holdUntilRef.current = 0
          setError(tx('genericError'))
          return
        }
        if (!d?.running) {
          apiReadyRef.current = true
          if (d?.status === 'done') {
            writeGeoActionablesCache('digest', brandId, d)
            window.dispatchEvent(new CustomEvent(GEO_PLAYBOOK_REFRESH_EVENT))
          }
        }
      } catch {
        /* el siguiente poll reintenta */
      }
    }
    void poll()
    const timer = setInterval(poll, POLL_MS)
    return () => clearInterval(timer)
  }, [generating, pollId, brandId, tx])

  const onGenerate = async () => {
    setBusy(true)
    setError('')
    setOpenKey('')
    setProgress(4)
    apiReadyRef.current = false
    startedAtRef.current = Date.now()
    holdUntilRef.current = Date.now() + Math.max(0, Number(holdMs) || 0)
    setGenerating(true)
    try {
      const d = await generateGeoDigest()
      setPollId(d?.id || '')
      setRun(d)
      if (!d?.running && d?.status && d.status !== 'running') {
        apiReadyRef.current = true
      }
    } catch {
      setError(tx('genericError'))
      setGenerating(false)
      setBusy(false)
      setProgress(0)
      setPollId('')
    }
  }

  const trialLocked = isTrialPlanRestricted(user)
  const summary = run?.summary
  const sections = run?.sections || {}
  const displayError = error || (!generating && run?.status === 'failed') ? tx('genericError') : ''
  const revealed = useMemo(() => {
    if (!run || run.running) return false
    if (generating) return false
    if (run.status === 'failed') return false
    return run.status === 'done' || Boolean(run.items || run.sections)
  }, [run, generating])

  const homeUnreachable = sections.technical?.home_ok === false
  const grouped = splitTechnicalItems(run?.items?.technical)
  const credibilityItems = credibilityChecklist(grouped.credibility)
  const measureLive = grouped.measurement.filter((it) => !homeUnreachable || MEASUREMENT_LIVE.has(checkId(it)))
  const sectionDefs = [
    {
      key: 'competitors',
      n: 1,
      title: tx('section5'),
      summary: summary ? tx('sumCompetitors', { n: summary.competitors_above ?? 0 }) : '',
      body: <CompetitorCards items={run?.items?.competitor} brand={sections.competitors?.brand} t={gd} showActions={false} />,
    },
    {
      key: 'technical',
      n: 2,
      title: tx('section1'),
      summary: homeUnreachable ? gd('noData') : grouped.technical.length ? gd('sumTech', { ok: countOk(grouped.technical), total: grouped.technical.length }) : '',
      body: <TechnicalTable items={grouped.technical} t={gd} showActions={false} showScanColumn={false} noData={homeUnreachable} />,
    },
    {
      key: 'measurement',
      n: 3,
      title: tx('section6'),
      summary: !grouped.measurement.length
        ? ''
        : homeUnreachable && !measureLive.length
          ? gd('noData')
          : gd('sumOk', {
              ok: countOk(homeUnreachable ? measureLive : grouped.measurement),
              total: grouped.measurement.length,
            }),
      body: (
        <TechnicalTable
          items={grouped.measurement}
          t={gd}
          showActions={false}
          showScanColumn={false}
          noData={homeUnreachable}
          noDataExcept={MEASUREMENT_LIVE}
        />
      ),
    },
    {
      key: 'credibility',
      n: 4,
      title: tx('section7'),
      summary: gd('sumOk', { ok: countOk(credibilityItems), total: credibilityItems.length }),
      body: <TechnicalTable items={credibilityItems} t={gd} showActions={false} showScanColumn={false} unknownAsNoData />,
    },
    {
      key: 'ugc',
      n: 5,
      title: tx('section2'),
      summary: summary ? gd('sumUgc', { n: summary.ugc_pending }) : '',
      body: <UgcList ugc={sections.ugc} t={gd} />,
    },
    {
      key: 'content',
      n: 6,
      title: tx('section3'),
      summary: summary ? gd('sumGaps', { n: summary.content_gaps, total: summary.content_total }) : '',
      body: <ContentGapCards items={run?.items?.content_gap} t={gd} showActions={false} />,
    },
    {
      key: 'directories',
      n: 7,
      title: tx('section4'),
      summary: summary ? gd('sumDirs', { n: summary.directories_missing }) : '',
      body: <DirectoryCards items={run?.items?.directory} t={gd} showActions={false} listedAsChips />,
    },
  ]

  return (
    <div className="space-y-5">
      <section className="crece-card space-y-4 p-4 sm:p-6">
        <p className="text-sm text-crece-muted">{tx('intro')}</p>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={onGenerate}
            disabled={busy || generating}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
          >
            {revealed ? tx('ctaAgain') : tx('cta')}
          </button>
          {revealed && run?.created_at ? (
            <span className="text-xs text-crece-muted">
              {gd('digestOf', { date: fmtDate(run.created_at, localeTag) })}
              {run.visibility_pct != null ? ` · ${gd('visibility')}: ${Math.round(run.visibility_pct)}%` : ''}
            </span>
          ) : null}
        </div>
        {displayError ? <p className="text-sm text-red-600 dark:text-red-300">{displayError}</p> : null}

        {generating ? (
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-3 text-sm">
              <p className="font-medium text-crece-ink dark:text-zinc-100">{tx('generating')}</p>
              <span className="tabular-nums text-xs text-crece-muted">{progress}%</span>
            </div>
            <div
              className="h-2.5 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-700"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={progress}
              aria-label={tx('generating')}
            >
              <div
                className="h-full rounded-full bg-crece-mint transition-[width] duration-200 ease-out"
                style={{ width: `${progress}%` }}
              />
            </div>
            <p className="text-xs text-crece-muted">
              {tx('generatingHint')}{' '}
              {digestStepLabel(run?.step_progress?.step, tx)}
            </p>
          </div>
        ) : null}
      </section>

      {loading && !generating ? (
        <p className="text-sm text-crece-muted">{tx('loading')}</p>
      ) : null}

      {!loading && !generating && !revealed && !displayError ? <p className="text-sm text-crece-muted">{tx('empty')}</p> : null}

      {revealed ? (
        <div className="space-y-3">
          {sectionDefs.map((sec) => (
            <DigestAccordion
              key={sec.key}
              n={sec.n}
              title={sec.title}
              summary={sec.summary}
              hint={sec.hint}
              open={openKey === sec.key}
              locked={trialLocked && sec.n > TRIAL_UNLOCKED_SECTIONS}
              onToggle={() => setOpenKey((prev) => (prev === sec.key ? '' : sec.key))}
            >
              {sec.body}
            </DigestAccordion>
          ))}
        </div>
      ) : null}
    </div>
  )
}

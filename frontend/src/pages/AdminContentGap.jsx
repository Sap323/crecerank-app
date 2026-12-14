import { useCallback, useEffect, useMemo, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import {
  adminContentGapGetRun,
  adminContentGapListRuns,
  adminContentGapPatchKeywords,
  adminContentGapStep1,
  adminContentGapStep2,
  adminContentGapStep3,
  adminContentGapStep4,
  adminContentGapStop,
  listBrands,
} from '../api'
import { FALLBACK_COUNTRIES, countryFlagEmoji } from '../countriesData'
import { useI18n } from '../i18n/I18nContext.jsx'

const POLL_MS = 3000
const STEPS = ['1', '2', '3', '4']

function brandLabel(b) {
  return (b?.official_name || b?.display_name || b?.url || b?.id || '').replace(/^https?:\/\//, '')
}

function fmtNum(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  if (!Number.isFinite(v)) return '—'
  return v.toLocaleString()
}

function fmtUsd(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  if (!Number.isFinite(v)) return '—'
  return `$${v.toFixed(v >= 1 ? 2 : 4)}`
}

function fmtDuration(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0))
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  const rem = s % 60
  if (m < 60) return rem ? `${m} min ${rem}s` : `${m} min`
  const h = Math.floor(m / 60)
  return `${h} h ${m % 60} min`
}

const STEP_UNLOCK = {
  1: new Set([
    'extracted',
    'volume_running',
    'volume_done',
    'serp_running',
    'serp_done',
    'ideas_running',
    'ideas_done',
  ]),
  2: new Set(['volume_done', 'serp_running', 'serp_done', 'ideas_running', 'ideas_done']),
  3: new Set(['serp_done', 'ideas_running', 'ideas_done']),
}

const SERP_SEC_PER_KW_DEFAULT = 12

function originClass(o) {
  switch (o) {
    case 'user':
      return 'bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200'
    case 'prompt':
      return 'bg-sky-100 text-sky-900 dark:bg-sky-900/40 dark:text-sky-200'
    case 'fanout':
      return 'bg-violet-100 text-violet-900 dark:bg-violet-900/40 dark:text-violet-200'
    default:
      return 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300'
  }
}

function statusClass(s) {
  if (s === 'easy') return 'text-emerald-700 dark:text-emerald-300 font-semibold'
  if (s === 'medium') return 'text-amber-700 dark:text-amber-300 font-semibold'
  return 'text-red-700 dark:text-red-300 font-semibold'
}

export default function AdminContentGap() {
  const { t } = useI18n()
  const cg = (k, vars) => t(`adminTesting.contentGap.${k}`, vars)
  useOutletContext()

  const [brands, setBrands] = useState([])
  const [brandId, setBrandId] = useState('')
  const [country, setCountry] = useState('')
  const [seeds, setSeeds] = useState('')
  const [runs, setRuns] = useState([])
  const [run, setRun] = useState(null)
  const [step, setStep] = useState('1')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [loadError, setLoadError] = useState('')

  const keywords = run?.keywords || []
  const running = Boolean(run?.running)

  const loadBrands = useCallback(() => {
    listBrands()
      .then((d) => {
        const list = Array.isArray(d?.brands) ? d.brands : []
        setBrands(list)
        setBrandId((prev) => {
          if (prev && list.some((b) => String(b.id) === prev)) return prev
          const active = list.find((b) => b.is_active) || list[0]
          return active ? String(active.id) : ''
        })
      })
      .catch((e) => setLoadError(e.message || t('adminTesting.loadBrandsError')))
  }, [t])

  useEffect(() => {
    loadBrands()
  }, [loadBrands])

  useEffect(() => {
    const b = brands.find((x) => String(x.id) === brandId)
    if (b?.country_iso && !run) setCountry((c) => c || b.country_iso)
  }, [brandId, brands, run])

  const refreshRuns = useCallback(
    async (id = brandId) => {
      if (!id) return
      const d = await adminContentGapListRuns({ brandId: id })
      setRuns(Array.isArray(d?.runs) ? d.runs : [])
    },
    [brandId],
  )

  useEffect(() => {
    if (!brandId) return
    refreshRuns(brandId).catch((e) => setLoadError(e.message || ''))
  }, [brandId, refreshRuns])

  useEffect(() => {
    if (!run?.id || !running) return undefined
    const timer = setInterval(() => {
      adminContentGapGetRun(run.id)
        .then((d) => setRun(d))
        .catch(() => {})
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [run?.id, running])

  const approvedIds = useMemo(() => keywords.filter((k) => k.approved).map((k) => k.id), [keywords])

  const wrap = async (fn) => {
    setBusy(true)
    setError('')
    try {
      const next = await fn()
      if (next) setRun(next)
      await refreshRuns()
    } catch (e) {
      setError(e.message || cg('error'))
    } finally {
      setBusy(false)
    }
  }

  const extract = () =>
    wrap(async () => {
      setStep('1')
      return adminContentGapStep1({
        brandId,
        countryIso: country,
        extraKeywords: seeds
          .split('\n')
          .map((s) => s.trim())
          .filter(Boolean),
      })
    })

  const toggleApproved = async (id, checked) => {
    if (!run?.id || running) return
    const next = checked ? [...new Set([...approvedIds, id])] : approvedIds.filter((x) => x !== id)
    try {
      setRun(await adminContentGapPatchKeywords(run.id, { approved_ids: next }))
    } catch (e) {
      setError(e.message || cg('error'))
    }
  }

  const setAllApproved = async (on) => {
    if (!run?.id || running) return
    try {
      setRun(
        await adminContentGapPatchKeywords(run.id, {
          approved_ids: on ? keywords.map((k) => k.id) : [],
        }),
      )
    } catch (e) {
      setError(e.message || cg('error'))
    }
  }

  const cost = run?.cost_summary || {}
  const providers = run?.providers || {}
  const serpProgress = run?.step_progress?.serp || {}
  const serpTargetCount = Math.max(
    keywords.filter((k) => k.selected_for_serp).length,
    Number(serpProgress.total) || 0,
  )
  const serpSecPerKw = Number(serpProgress.sec_per_kw) > 0 ? Number(serpProgress.sec_per_kw) : SERP_SEC_PER_KW_DEFAULT
  const serpEtaSeconds =
    run?.status === 'serp_running' && serpProgress.eta_seconds != null
      ? Number(serpProgress.eta_seconds)
      : serpTargetCount * serpSecPerKw
  const hasSerpResults = keywords.some((k) => k.serp?.opportunity_status)
  const canNext = Boolean(
    run &&
      !running &&
      (STEP_UNLOCK[step]?.has(run.status) || (step === '3' && hasSerpResults)),
  )
  const stopping = Boolean(run?.stopping)
  const goNext = () => {
    const idx = STEPS.indexOf(step)
    if (idx >= 0 && idx < STEPS.length - 1) setStep(STEPS[idx + 1])
  }
  const stopRun = () => {
    if (!run?.id || !running) return
    wrap(() => adminContentGapStop(run.id))
  }

  return (
    <div className="space-y-5">
      <p className="text-sm text-crece-muted leading-relaxed">{cg('intro')}</p>

      <section className="crece-card p-4 sm:p-6 space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-sm font-medium text-crece-ink dark:text-zinc-100 space-y-1">
            <span>{cg('brand')}</span>
            <select
              className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
              value={brandId}
              onChange={(e) => {
                setBrandId(e.target.value)
                setRun(null)
                setSeeds('')
                setStep('1')
                const next = brands.find((x) => String(x.id) === e.target.value)
                if (next?.country_iso) setCountry(next.country_iso)
              }}
            >
              {brands.map((b) => (
                <option key={b.id} value={b.id}>
                  {brandLabel(b)}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm font-medium text-crece-ink dark:text-zinc-100 space-y-1">
            <span>{cg('country')}</span>
            <select
              className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
              value={country}
              onChange={(e) => setCountry(e.target.value)}
            >
              {FALLBACK_COUNTRIES.map((c) => (
                <option key={c.code} value={c.code}>
                  {countryFlagEmoji(c.code)} {c.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="block text-sm font-medium text-crece-ink dark:text-zinc-100 space-y-1">
          <span>{cg('extraSeeds')}</span>
          <textarea
            rows={3}
            className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
            placeholder={cg('extraSeedsPh')}
            value={seeds}
            onChange={(e) => setSeeds(e.target.value)}
          />
        </label>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={extract}
            disabled={busy || !brandId || running}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
          >
            {busy && step === '1' ? cg('extracting') : cg('extract')}
          </button>
        </div>
        {loadError ? <p className="text-sm text-red-600">{loadError}</p> : null}
        {error ? <p className="text-sm text-red-600">{error}</p> : null}
        {run?.error_message ? <p className="text-sm text-red-600">{run.error_message}</p> : null}

        {runs.length > 0 ? (
          <div className="text-xs text-crece-muted space-y-1">
            <p className="font-semibold uppercase tracking-wide">{cg('loadRuns')}</p>
            <div className="flex flex-wrap gap-2">
              {runs.slice(0, 8).map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() =>
                    adminContentGapGetRun(r.id)
                      .then(setRun)
                      .catch((e) => setError(e.message || ''))
                  }
                  className={`rounded-lg border px-2 py-1 ${
                    run?.id === r.id
                      ? 'border-crece-mint bg-crece-mint/20'
                      : 'border-gray-200 dark:border-white/10'
                  }`}
                >
                  {(r.created_at || '').slice(0, 16).replace('T', ' ')} · {r.status} · {r.country_iso}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <p className="text-xs text-crece-muted">{cg('noRuns')}</p>
        )}
      </section>

      {run ? (
        <section className="crece-card p-4 sm:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <nav className="flex flex-wrap gap-1 rounded-xl border border-gray-200 bg-white/80 p-1 dark:border-white/10 dark:bg-zinc-900/80">
              {STEPS.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setStep(s)}
                  className={`rounded-lg px-3 py-1.5 text-sm font-semibold ${
                    step === s ? 'bg-crece-mint text-zinc-950' : 'text-crece-muted'
                  }`}
                >
                  {cg(`step${s}`)}
                </button>
              ))}
            </nav>
            <div className="text-xs text-crece-muted space-x-3">
              <span>
                {cg('providers')}: DFS {providers.dataforseo ? cg('ok') : cg('missing')} · Ahrefs{' '}
                {providers.ahrefs ? cg('ok') : cg('missing')} · OpenAI {providers.openai ? cg('ok') : cg('missing')}
              </span>
              {running ? <span className="text-amber-700 dark:text-amber-300">{run.status}</span> : null}
              {running ? (
                <button
                  type="button"
                  onClick={stopRun}
                  disabled={stopping}
                  className="rounded-lg border border-red-300 px-2 py-1 text-xs font-semibold text-red-700 disabled:opacity-50 dark:border-red-800 dark:text-red-300"
                >
                  {stopping ? cg('stopping') : cg('stop')}
                </button>
              ) : null}
            </div>
          </div>

          <div className="rounded-xl border border-gray-200 bg-gray-50/80 px-4 py-3 text-sm dark:border-white/10 dark:bg-zinc-800/50">
            <p className="font-semibold text-crece-ink dark:text-zinc-100">{cg('costTitle')}</p>
            <p className="text-crece-muted mt-1">
              {cg('costDfs')} {fmtUsd(cost.dfseo_usd)} (vol {fmtUsd(cost.dfseo_volume_usd)} · SERP{' '}
              {fmtUsd(cost.dfseo_serp_usd)} · ranks {fmtUsd(cost.dfseo_bulk_ranks_usd)}) · {cg('costAh')}{' '}
              {fmtNum(cost.ahrefs_units)} {cg('units')} ≈ {fmtUsd(cost.ahrefs_usd_est)}
            </p>
          </div>

          {step === '1' ? (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-2 text-sm">
                <button type="button" className="underline" onClick={() => setAllApproved(true)}>
                  {cg('selectAll')}
                </button>
                <button type="button" className="underline" onClick={() => setAllApproved(false)}>
                  {cg('selectNone')}
                </button>
                <span className="text-crece-muted">
                  {cg('approved')}: {approvedIds.length}/{keywords.length}
                </span>
              </div>
              <KeywordTable
                rows={keywords}
                mode="extract"
                t={cg}
                onToggle={toggleApproved}
              />
              <button
                type="button"
                disabled={!canNext}
                onClick={goNext}
                className="rounded-xl border border-crece-mint px-4 py-2.5 text-sm font-semibold text-crece-ink disabled:opacity-40 dark:text-zinc-100"
              >
                {cg('next')}
              </button>
            </div>
          ) : null}

          {step === '2' ? (
            <div className="space-y-3">
              <p className="text-xs text-crece-muted">{cg('top50hint')}</p>
              {(run?.step_progress?.volume?.warnings || []).length ? (
                <p className="text-sm text-amber-800 dark:text-amber-200">
                  {(run.step_progress.volume.warnings || []).join(' · ')}
                </p>
              ) : null}
              <button
                type="button"
                disabled={busy || running || !approvedIds.length}
                onClick={() => wrap(() => adminContentGapStep2({ runId: run.id, keywordIds: approvedIds }))}
                className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
              >
                {running && run.status === 'volume_running' ? cg('runningVolume') : cg('runVolume')}
              </button>
              <KeywordTable rows={keywords.filter((k) => k.approved)} mode="volume" t={cg} />
              <button
                type="button"
                disabled={!canNext}
                onClick={goNext}
                className="rounded-xl border border-crece-mint px-4 py-2.5 text-sm font-semibold text-crece-ink disabled:opacity-40 dark:text-zinc-100"
              >
                {cg('next')}
              </button>
            </div>
          ) : null}

          {step === '3' ? (
            <div className="space-y-3">
              <p className="text-xs text-crece-muted">
                {run?.status === 'serp_running'
                  ? cg('serpEtaRunning', {
                      done: String(serpProgress.done || 0),
                      total: String(serpProgress.total || serpTargetCount || 0),
                      eta: fmtDuration(serpEtaSeconds),
                      per: fmtDuration(serpSecPerKw),
                    })
                  : cg('serpEta', {
                      n: String(serpTargetCount || keywords.filter((k) => k.approved).length),
                      eta: fmtDuration(
                        (serpTargetCount || keywords.filter((k) => k.approved).length) * SERP_SEC_PER_KW_DEFAULT,
                      ),
                      per: fmtDuration(SERP_SEC_PER_KW_DEFAULT),
                    })}
              </p>
              <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy || running}
                onClick={() => wrap(() => adminContentGapStep3({ runId: run.id }))}
                className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
              >
                {running && run.status === 'serp_running' ? cg('runningSerp') : cg('runSerp')}
              </button>
              {running && run.status === 'serp_running' ? (
                <button
                  type="button"
                  onClick={stopRun}
                  disabled={stopping}
                  className="rounded-xl border border-red-300 px-4 py-2.5 text-sm font-semibold text-red-700 disabled:opacity-50 dark:border-red-800 dark:text-red-300"
                >
                  {stopping ? cg('stopping') : cg('stop')}
                </button>
              ) : null}
              </div>
              <KeywordTable
                rows={keywords.filter((k) => k.selected_for_serp || k.serp)}
                mode="serp"
                t={cg}
              />
              <button
                type="button"
                disabled={!canNext}
                onClick={goNext}
                className="rounded-xl border border-crece-mint px-4 py-2.5 text-sm font-semibold text-crece-ink disabled:opacity-40 dark:text-zinc-100"
              >
                {cg('next')}
              </button>
            </div>
          ) : null}

          {step === '4' ? (
            <div className="space-y-3">
              <p className="text-xs text-crece-muted">{cg('top5hint')}</p>
              <button
                type="button"
                disabled={busy || running}
                onClick={() => wrap(() => adminContentGapStep4({ runId: run.id }))}
                className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
              >
                {running && run.status === 'ideas_running' ? cg('runningIdeas') : cg('runIdeas')}
              </button>
              <IdeasList
                rows={keywords.filter((k) => {
                  const status = k.serp?.opportunity_status
                  const ok = status === 'easy' || status === 'medium'
                  return ok && (k.idea || k.selected_for_ideas)
                })}
                t={cg}
              />
            </div>
          ) : null}
        </section>
      ) : (
        <p className="text-sm text-crece-muted">{cg('empty')}</p>
      )}
    </div>
  )
}

function KeywordTable({ rows, mode, t, onToggle }) {
  if (!rows.length) return <p className="text-sm text-crece-muted">{t('empty')}</p>
  return (
    <div className="overflow-x-auto rounded-xl border border-gray-200 dark:border-white/10">
      <table className="min-w-full text-sm">
        <thead className="bg-gray-50 text-left text-xs uppercase tracking-wide text-crece-muted dark:bg-zinc-800/80">
          <tr>
            {mode === 'extract' ? <th className="px-3 py-2" /> : null}
            <th className="px-3 py-2">{t('colKeyword')}</th>
            <th className="px-3 py-2">{t('colOrigin')}</th>
            {mode !== 'extract' ? (
              <>
                <th className="px-3 py-2">{t('colDfsVol')}</th>
                <th className="px-3 py-2">{t('colAhVol')}</th>
                <th className="px-3 py-2">{t('colDelta')}</th>
                <th className="px-3 py-2">{t('colCombined')}</th>
              </>
            ) : null}
            {mode === 'serp' ? (
              <>
                <th className="px-3 py-2">{t('colAvgDr')}</th>
                <th className="px-3 py-2">{t('colMinDr')}</th>
                <th className="px-3 py-2">{t('colWeak')}</th>
                <th className="px-3 py-2">{t('colStatus')}</th>
              </>
            ) : null}
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100 dark:divide-white/10">
          {rows.map((row) => (
            <tr key={row.id} className={row.selected_for_serp && mode === 'volume' ? 'bg-crece-mint/10' : ''}>
              {mode === 'extract' ? (
                <td className="px-3 py-2">
                  <input
                    type="checkbox"
                    checked={Boolean(row.approved)}
                    onChange={(e) => onToggle?.(row.id, e.target.checked)}
                  />
                </td>
              ) : null}
              <td className="px-3 py-2 font-medium text-crece-ink dark:text-zinc-100">{row.keyword}</td>
              <td className="px-3 py-2">
                <span className="flex flex-wrap gap-1">
                  {(row.origins || []).map((o) => (
                    <span key={o} className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${originClass(o)}`}>
                      {t(`origin${o.charAt(0).toUpperCase()}${o.slice(1)}`) || o}
                    </span>
                  ))}
                </span>
              </td>
              {mode !== 'extract' ? (
                <>
                  <td className="px-3 py-2 tabular-nums">{fmtNum(row.dfseo_volume)}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtNum(row.ahrefs_volume)}</td>
                  <td className="px-3 py-2 tabular-nums">
                    {row.volume_delta_pct == null ? '—' : `${row.volume_delta_pct}%`}
                  </td>
                  <td className="px-3 py-2 tabular-nums font-semibold">{fmtNum(row.combined_volume)}</td>
                </>
              ) : null}
              {mode === 'serp' ? (
                <>
                  <td className="px-3 py-2 tabular-nums">{fmtNum(row.serp?.avg_dr)}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtNum(row.serp?.min_dr)}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtNum(row.serp?.weak_domains_count)}</td>
                  <td className={`px-3 py-2 ${statusClass(row.serp?.opportunity_status)}`}>
                    {row.serp?.opportunity_status ? t(row.serp.opportunity_status) : '—'}
                  </td>
                </>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function currentContentYear() {
  return new Date().getFullYear()
}

function withCurrentYear(text) {
  const year = currentContentYear()
  return String(text).replace(/\b(20\d{2})\b/g, (raw) => {
    const found = Number(raw)
    if (Number.isFinite(found) && found !== year && found >= 2000 && found <= year + 1) {
      return String(year)
    }
    return raw
  })
}

function plainText(value) {
  if (value == null || value === '') return ''
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return withCurrentYear(value)
  }
  if (Array.isArray(value)) return value.map(plainText).filter(Boolean).join(', ')
  if (typeof value === 'object') {
    for (const key of ['copy', 'topic', 'h2', 'h3', 'text', 'title', 'heading', 'label', 'name']) {
      if (value[key] != null && value[key] !== '') {
        const inner = plainText(value[key])
        if (inner) return inner
      }
    }
    return Object.values(value).map(plainText).filter(Boolean).join(', ')
  }
  return ''
}

function outlineLine(item) {
  if (typeof item === 'string') return withCurrentYear(item)
  const h2 = plainText(item?.h2)
  const rawH3 = item?.h3
  const h3 = Array.isArray(rawH3) ? rawH3.map(plainText).filter(Boolean) : rawH3 ? [plainText(rawH3)] : []
  if (h3.length) return [h2, h3.join(', ')].filter(Boolean).join(' — ')
  return h2 || plainText(item)
}

function FormatPanel({ title, clickHint, children }) {
  return (
    <details className="group rounded-lg border border-gray-200 bg-gray-50/90 dark:border-white/10 dark:bg-zinc-900/60">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 [&::-webkit-details-marker]:hidden">
        <span className="text-xs font-bold uppercase tracking-wide text-crece-ink dark:text-zinc-100">{title}</span>
        <span className="ml-auto text-[11px] text-crece-muted group-open:hidden">{clickHint}</span>
        <span className="text-crece-muted transition group-open:rotate-90">▸</span>
      </summary>
      <div className="space-y-2 border-t border-gray-200 px-3 py-3 dark:border-white/10">{children}</div>
    </details>
  )
}

export function IdeasList({ rows, t }) {
  const withIdeas = rows.filter((r) => r.idea)
  if (!withIdeas.length) return <p className="text-sm text-crece-muted">{t('empty')}</p>
  return (
    <div className="space-y-4">
      {withIdeas.map((row) => {
        const idea = row.idea
        const intent = idea.blog?.intent || idea.intent || '—'
        return (
          <article key={row.id} className="rounded-xl border border-gray-200 p-4 dark:border-white/10 space-y-3">
            <header>
              <h3 className="font-semibold text-crece-ink dark:text-zinc-100">
                {t('keywordLabel', { kw: row.keyword })}
              </h3>
              <p className="text-xs text-crece-muted">
                {t('intent')}: {intent} · vol {fmtNum(row.combined_volume)}
              </p>
            </header>
            <div className="grid gap-3 lg:grid-cols-3">
              <FormatPanel title={t('blog')} clickHint={t('clickToShow')}>
                <p className="text-sm font-medium">{plainText(idea.blog?.h1)}</p>
                <ul className="list-disc pl-4 text-xs space-y-1">
                  {(idea.blog?.h2_h3 || []).map((h, i) => {
                    const line = outlineLine(h)
                    return line ? <li key={i}>{line}</li> : null
                  })}
                </ul>
              </FormatPanel>
              <FormatPanel title={t('video')} clickHint={t('clickToShow')}>
                <p className="text-sm">
                  {t('hook')}: {plainText(idea.video?.hook)}
                </p>
                <ul className="list-disc pl-4 text-xs space-y-1">
                  {(idea.video?.timestamps || []).map((s, i) => {
                    const line = [plainText(s?.t), plainText(s?.topic || s)].filter(Boolean).join(' ')
                    return line ? <li key={i}>{line}</li> : null
                  })}
                </ul>
                <p className="text-xs">
                  {t('cta')}: {plainText(idea.video?.on_screen_cta)}
                </p>
              </FormatPanel>
              <FormatPanel title={t('carousel')} clickHint={t('clickToShow')}>
                <ul className="list-decimal pl-4 text-xs space-y-1">
                  {(idea.carousel?.slides || []).map((s, i) => {
                    const line = plainText(s?.copy || s)
                    return line ? <li key={i}>{line}</li> : null
                  })}
                </ul>
                <p className="text-xs text-crece-muted">
                  {t('visual')}: {plainText(idea.carousel?.visual_concept)}
                </p>
              </FormatPanel>
            </div>
          </article>
        )
      })}
    </div>
  )
}

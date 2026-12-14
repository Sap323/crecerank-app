import { useCallback, useEffect, useRef, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import { adminGoogleMapsAnalyze, adminGoogleMapsLatest, adminGoogleMapsReject, listBrands } from '../api'
import PageLoadingSplash from '../components/PageLoadingSplash.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

function brandLabel(b) {
  return (b?.official_name || b?.display_name || b?.url || b?.id || '').replace(/^https?:\/\//, '')
}

function fmtNum(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  return Number.isFinite(v) ? v.toLocaleString() : '—'
}

function fmtRating(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  return Number.isFinite(v) ? v.toLocaleString(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) : '—'
}

function scoreClass(score) {
  if (score >= 80) return 'text-emerald-700 dark:text-emerald-300'
  if (score >= 50) return 'text-amber-700 dark:text-amber-300'
  return 'text-red-700 dark:text-red-300'
}

function severityClass(severity) {
  if (severity === 'high') return 'border-red-200 bg-red-50 text-red-900 dark:border-red-900/40 dark:bg-red-950/30 dark:text-red-100'
  if (severity === 'medium') return 'border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900/40 dark:bg-amber-950/30 dark:text-amber-100'
  return 'border-sky-200 bg-sky-50 text-sky-900 dark:border-sky-900/40 dark:bg-sky-950/30 dark:text-sky-100'
}

function checkIcon(ok) {
  return ok ? '✓' : '—'
}

export default function AdminGmbProfile() {
  const { t } = useI18n()
  const gm = (k, vars) => t(`adminTesting.gmbProfile.${k}`, vars)
  useOutletContext()

  const [brands, setBrands] = useState([])
  const [brandId, setBrandId] = useState('')
  const [keyword, setKeyword] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [loadingLatest, setLoadingLatest] = useState(false)
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState('')
  const [loadError, setLoadError] = useState('')
  const copyTimer = useRef(null)
  const latestSeq = useRef(0)
  const ignoreLatest = useRef(false)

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
    return () => {
      if (copyTimer.current) window.clearTimeout(copyTimer.current)
    }
  }, [])

  useEffect(() => {
    if (!brandId) return undefined
    const seq = ++latestSeq.current
    ignoreLatest.current = false
    let cancelled = false
    setLoadingLatest(true)
    setError('')
    setCopied(false)
    adminGoogleMapsLatest({ brandId })
      .then((d) => {
        if (cancelled || ignoreLatest.current || seq !== latestSeq.current) return
        setResult(d?.result || null)
      })
      .catch((e) => {
        if (cancelled || ignoreLatest.current || seq !== latestSeq.current) return
        setResult(null)
        setError(e.message || gm('error'))
      })
      .finally(() => {
        if (!cancelled && seq === latestSeq.current) setLoadingLatest(false)
      })
    return () => {
      cancelled = true
    }
  }, [brandId])

  const analyze = async () => {
    if (!brandId) return
    ignoreLatest.current = true
    latestSeq.current += 1
    setLoadingLatest(false)
    setBusy(true)
    setError('')
    setCopied(false)
    try {
      const d = await adminGoogleMapsAnalyze({ brandId, keyword })
      setResult(d)
    } catch (e) {
      setResult(null)
      setError(e.message || gm('error'))
    } finally {
      setBusy(false)
    }
  }

  const profile = result?.profile
  const completeness = profile?.completeness
  const dist = profile?.rating_distribution || {}
  const distTotal = [1, 2, 3, 4, 5].reduce((sum, star) => sum + (Number(dist[star]) || 0), 0)

  const rejectListing = async () => {
    if (!brandId || !profile?.place_id) return
    ignoreLatest.current = true
    latestSeq.current += 1
    setLoadingLatest(false)
    setBusy(true)
    setError('')
    setCopied(false)
    try {
      const d = await adminGoogleMapsReject({ brandId, placeId: profile.place_id, keyword })
      setResult(d)
    } catch (e) {
      setError(e.message || gm('error'))
    } finally {
      setBusy(false)
    }
  }

  const copyReviewLink = async () => {
    const url = profile?.review_url
    if (!url) return
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(url)
      } else {
        const el = document.createElement('textarea')
        el.value = url
        el.setAttribute('readonly', '')
        el.style.position = 'fixed'
        el.style.left = '-9999px'
        document.body.appendChild(el)
        el.select()
        document.execCommand('copy')
        document.body.removeChild(el)
      }
      setCopied(true)
      if (copyTimer.current) window.clearTimeout(copyTimer.current)
      copyTimer.current = window.setTimeout(() => setCopied(false), 2500)
    } catch {
      setError(gm('error'))
    }
  }

  return (
    <section className="crece-card space-y-5 overflow-visible p-4 sm:p-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{gm('title')}</h2>
          <p className="mt-1 max-w-3xl text-sm text-crece-muted">{gm('intro')}</p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label className="text-sm text-crece-muted">
            {gm('brand')}
            <select
              className="ml-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-100"
              value={brandId}
              onChange={(e) => {
                setResult(null)
                setBrandId(e.target.value)
              }}
            >
              {brands.map((b) => (
                <option key={b.id} value={b.id}>
                  {brandLabel(b)}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm text-crece-muted">
            {gm('keyword')}
            <input
              className="ml-2 w-56 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-100"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              placeholder={gm('keywordPlaceholder')}
            />
          </label>
          <button
            type="button"
            onClick={analyze}
            disabled={!brandId || busy}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 hover:bg-crece-mint-hover disabled:opacity-50 dark:ring-white/15"
          >
            {busy ? gm('analyzing') : gm('analyze')}
          </button>
        </div>
      </div>

      {loadError ? <p className="text-sm text-red-700 dark:text-red-300">{loadError}</p> : null}
      {error ? <p className="text-sm text-red-700 dark:text-red-300">{error}</p> : null}

      {busy ? (
        <PageLoadingSplash
          ariaLabel={gm('analyzing')}
          title={gm('analyzing')}
          quipIntervalMs={5600}
        />
      ) : null}

      {!busy && result && result.found === false ? (
        <div className="space-y-3">
          <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{gm('notFound')}</p>
          <p className="text-sm text-crece-muted">{gm('notFoundHint')}</p>
          {(result.recommendations || []).length ? (
            <ul className="space-y-2">
              {result.recommendations.map((rec) => (
                <li key={rec.id} className={`rounded-xl border px-3 py-2 text-sm ${severityClass(rec.severity)}`}>
                  {gm(`rec_${rec.id}`, rec.params || {})}
                </li>
              ))}
            </ul>
          ) : null}
          {(result.queries_tried || []).length ? (
            <p className="text-[11px] text-crece-muted">
              {gm('queriesTried')}: {result.queries_tried.join(' · ')}
            </p>
          ) : null}
        </div>
      ) : null}

      {!busy && !loadingLatest && !profile && !error && result?.found !== false ? (
        <p className="text-sm text-crece-muted">{gm('empty')}</p>
      ) : null}

      {!busy && profile ? (
        <div className="space-y-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-xl font-semibold text-crece-ink dark:text-zinc-100">{profile.title || '—'}</h3>
                <span
                  className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                    profile.is_claimed === true
                      ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200'
                      : profile.is_claimed === false
                        ? 'bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200'
                        : 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300'
                  }`}
                >
                  {profile.is_claimed === true ? gm('claimed') : profile.is_claimed === false ? gm('unclaimed') : gm('claimedUnknown')}
                </span>
              </div>
              <p className="mt-1 text-sm text-crece-muted">
                {[profile.category, profile.address].filter(Boolean).join(' · ')}
              </p>
            </div>
            <div className="flex shrink-0 flex-col items-stretch gap-2 sm:items-end">
              {profile.review_url ? (
                <button
                  type="button"
                  onClick={copyReviewLink}
                  className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 hover:bg-crece-mint-hover dark:ring-white/15"
                >
                  {gm('askReviews')}
                </button>
              ) : null}
              {profile.place_id ? (
                <button
                  type="button"
                  onClick={rejectListing}
                  className="rounded-xl border border-black/10 bg-white px-4 py-2 text-sm font-semibold text-crece-ink hover:bg-black/[0.03] dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-white/5"
                >
                  {gm('notMyBusiness')}
                </button>
              ) : null}
              {copied ? (
                <p
                  role="status"
                  className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-800 dark:border-emerald-900/40 dark:bg-emerald-950/30 dark:text-emerald-100"
                >
                  {gm('linkCopied')}
                </p>
              ) : null}
            </div>
          </div>

          <dl className="grid gap-3 sm:grid-cols-4">
            <div className="rounded-2xl border border-black/[0.08] bg-white/80 p-4 dark:border-white/10 dark:bg-zinc-900/60">
              <dt className="text-xs uppercase tracking-wide text-crece-muted">{gm('rating')}</dt>
              <dd className="mt-1 text-2xl font-semibold text-crece-ink dark:text-zinc-100">{fmtRating(profile.rating)}</dd>
            </div>
            <div className="rounded-2xl border border-black/[0.08] bg-white/80 p-4 dark:border-white/10 dark:bg-zinc-900/60">
              <dt className="text-xs uppercase tracking-wide text-crece-muted">{gm('reviews')}</dt>
              <dd className="mt-1 text-2xl font-semibold text-crece-ink dark:text-zinc-100">{fmtNum(profile.votes_count)}</dd>
            </div>
            <div className="rounded-2xl border border-black/[0.08] bg-white/80 p-4 dark:border-white/10 dark:bg-zinc-900/60">
              <dt className="text-xs uppercase tracking-wide text-crece-muted">{gm('photos')}</dt>
              <dd className="mt-1 text-2xl font-semibold text-crece-ink dark:text-zinc-100">
                {profile.photos_is_sample ? gm('photosSample', { n: fmtNum(profile.total_photos) }) : fmtNum(profile.total_photos)}
              </dd>
            </div>
            <div className="rounded-2xl border border-black/[0.08] bg-white/80 p-4 dark:border-white/10 dark:bg-zinc-900/60">
              <dt className="text-xs uppercase tracking-wide text-crece-muted">{gm('completeness')}</dt>
              <dd className={`mt-1 text-2xl font-semibold ${scoreClass(completeness?.score || 0)}`}>
                {completeness?.score ?? 0}%
              </dd>
              <p className="text-[11px] text-crece-muted">{gm('completenessHint', { done: completeness?.done ?? 0, total: completeness?.total ?? 9 })}</p>
            </div>
          </dl>

          <div className="grid gap-5 lg:grid-cols-2">
            <div>
              <h4 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{gm('stars')}</h4>
              <ul className="mt-3 space-y-2">
                {[5, 4, 3, 2, 1].map((star) => {
                  const count = Number(dist[star]) || 0
                  const pct = distTotal ? Math.round((count / distTotal) * 100) : 0
                  return (
                    <li key={star} className="flex items-center gap-2 text-sm">
                      <span className="w-8 shrink-0 text-crece-muted">{star}★</span>
                      <div className="h-2 flex-1 overflow-hidden rounded-full bg-black/10 dark:bg-white/10">
                        <div className="h-full rounded-full bg-crece-mint" style={{ width: `${pct}%` }} />
                      </div>
                      <span className="w-16 shrink-0 text-right text-crece-muted">{fmtNum(count)}</span>
                    </li>
                  )
                })}
              </ul>
            </div>
            <div>
              <h4 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{gm('checklist')}</h4>
              <ul className="mt-3 space-y-1.5 text-sm">
                {(completeness?.checks || []).map((c) => (
                  <li key={c.id} className="flex items-center gap-2">
                    <span className={c.ok ? 'font-semibold text-emerald-700 dark:text-emerald-300' : 'text-crece-muted'}>
                      {checkIcon(c.ok)}
                    </span>
                    <span className={c.ok ? 'text-crece-ink dark:text-zinc-100' : 'text-crece-muted'}>{gm(`check_${c.id}`)}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div>
            <h4 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{gm('recommendations')}</h4>
            {(profile.recommendations || []).length ? (
              <ul className="mt-3 space-y-2">
                {profile.recommendations.map((rec) => (
                  <li key={rec.id} className={`rounded-xl border px-3 py-2 text-sm ${severityClass(rec.severity)}`}>
                    {gm(`rec_${rec.id}`, rec.params || {})}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-sm text-emerald-700 dark:text-emerald-300">{gm('recommendationsEmpty')}</p>
            )}
          </div>

          {(profile.sentiment?.positive || profile.sentiment?.negative || profile.votes_count > 0) ? (
            <div>
              <h4 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{gm('sentiment')}</h4>
              {profile.sentiment?.positive || profile.sentiment?.negative ? (
                <div className="mt-3 grid gap-3 lg:grid-cols-2">
                  <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4 dark:border-emerald-900/40 dark:bg-emerald-950/20">
                    <h5 className="text-xs font-semibold uppercase tracking-wide text-emerald-800 dark:text-emerald-200">
                      {gm('sentimentPositive')}
                    </h5>
                    <p className="mt-2 text-sm leading-relaxed text-crece-ink dark:text-zinc-100">
                      {profile.sentiment.positive || gm('sentimentNoPositive')}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-red-200 bg-red-50/70 p-4 dark:border-red-900/40 dark:bg-red-950/20">
                    <h5 className="text-xs font-semibold uppercase tracking-wide text-red-800 dark:text-red-200">
                      {gm('sentimentNegative')}
                    </h5>
                    <p className="mt-2 text-sm leading-relaxed text-crece-ink dark:text-zinc-100">
                      {profile.sentiment.negative || gm('sentimentNoNegative')}
                    </p>
                  </div>
                </div>
              ) : (
                <p className="mt-2 text-sm text-crece-muted">{gm('sentimentEmpty')}</p>
              )}
            </div>
          ) : null}

          {(result.candidates || []).length ? (
            <p className="text-[11px] text-crece-muted">
              {gm('otherCandidates')}: {result.candidates.map((c) => c.title).filter(Boolean).join(' · ')}
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  )
}

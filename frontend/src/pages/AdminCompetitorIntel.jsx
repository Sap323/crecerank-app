import { useCallback, useEffect, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import {
  adminCompetitorIntelAnalyze,
  adminCompetitorIntelGetRun,
  adminCompetitorIntelLatest,
  adminCompetitorIntelStop,
  listBrands,
} from '../api'
import { FALLBACK_COUNTRIES, countryFlagEmoji } from '../countriesData'
import { useI18n } from '../i18n/I18nContext.jsx'

const POLL_MS = 3000

const WHY_KEY = {
  direct_answer: 'reasonDirect',
  original_data: 'reasonData',
  comparison: 'reasonComparison',
  concrete_examples: 'reasonExamples',
  named_expert: 'reasonExpert',
  faq: 'reasonFaq',
  local_angle: 'reasonLocal',
}

const MISSING_KEY = {
  direct_answer: 'missingDirect',
  original_data: 'missingData',
  comparison: 'missingComparison',
  concrete_examples: 'missingExamples',
  named_expert: 'missingExpert',
  faq: 'missingFaq',
  local_angle: 'missingLocal',
  thin: 'reasonThin',
}

const PHASE_KEY = {
  competitors: 'phaseCompetitors',
  backlinks: 'phaseBacklinks',
  sitemaps: 'phaseSitemaps',
  gaps: 'phaseGaps',
  listings: 'phaseListings',
  done: 'phaseDone',
}

function brandLabel(b) {
  return (b?.official_name || b?.display_name || b?.url || b?.id || '').replace(/^https?:\/\//, '')
}

function fmtNum(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  return Number.isFinite(v) ? v.toLocaleString() : '—'
}

const TYPE_OF = {
  product: 'typeProductOf',
  blog: 'typeBlogOf',
  comparison: 'typeComparisonOf',
  case: 'typeCaseOf',
  docs: 'typeDocsOf',
  category: 'typeCategoryOf',
  local: 'typeLocalOf',
  other: 'typeOtherOf',
}

function typeSentence(types, ci) {
  const order = ['product', 'blog', 'comparison', 'case', 'docs', 'category', 'local', 'other']
  const parts = order
    .filter((k) => Number(types?.[k]) > 0)
    .map((k) => `${fmtNum(types[k])} ${ci(TYPE_OF[k])}`)
  if (!parts.length) return ''
  const list = parts.length === 1 ? parts[0] : `${parts.slice(0, -1).join(', ')} ${ci('and')} ${parts[parts.length - 1]}`
  return ci('typeSentence', { list })
}

function repeatedExamples(sitemap) {
  const direct = sitemap?.repeated_keywords
  if (Array.isArray(direct) && direct.length) return direct.slice(0, 15)
  const seen = new Set()
  const out = []
  for (const cl of sitemap?.clusters || []) {
    for (const k of cl.keywords || []) {
      const kw = String(k.keyword || '').trim()
      if (!kw || seen.has(kw)) continue
      seen.add(kw)
      out.push({ keyword: kw, competitors: k.competitors || [] })
    }
  }
  return out.slice(0, 15)
}

function namesFor(domains, sites) {
  const by = Object.fromEntries((sites || []).map((s) => [s.domain, s.name || s.domain]))
  return (domains || []).map((d) => by[d] || d).filter(Boolean).join(', ')
}

function overlapOf(row) {
  const n = Number(row?.overlap)
  if (Number.isFinite(n) && n > 0) return n
  return (row?.competitors || []).length
}

function backlinksByOverlap(rows) {
  return [...(rows || [])].sort((a, b) => {
    const diff = overlapOf(b) - overlapOf(a)
    if (diff) return diff
    return (Number(b.dr) || 0) - (Number(a.dr) || 0)
  })
}

function sourceLabel(row) {
  const title = String(row.example_title || '').trim()
  if (title) return title
  return String(row.example_url || '').replace(/^https?:\/\//, '')
}

export function IntelReport({ result, ci, settled = true }) {
  const data = result || {}
  const backlinks = backlinksByOverlap(data.shared_backlinks).slice(0, 10)
  const sitemap = data.sitemap || {}
  const reads = data.content_gap_reads || []
  const listings = data.listings || []
  const [copiedUrl, setCopiedUrl] = useState('')

  const copyEmail = async (row) => {
    const text = `${row.email_subject || ''}\n\n${row.email_body || ''}`.trim()
    try {
      await navigator.clipboard.writeText(text)
      setCopiedUrl(row.url)
      window.setTimeout(() => setCopiedUrl(''), 1600)
    } catch {
      setCopiedUrl('')
    }
  }

  return (
    <div className="space-y-5">
      {(data.warnings || []).length > 0 ? (
        <section className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950 dark:border-amber-900/40 dark:bg-amber-950/30 dark:text-amber-100">
          <p className="font-semibold">{ci('warnings')}</p>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            {data.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </section>
      ) : null}

      {(data.competitors || []).length > 0 ? (
        <section className="crece-card p-4 sm:p-6 space-y-3">
          <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{ci('competitors')}</h2>
          <ul className="flex flex-wrap gap-2">
            {data.competitors.map((c) => (
              <li
                key={c.domain}
                className="rounded-full bg-zinc-100 px-3 py-1 text-sm dark:bg-zinc-800"
              >
                {c.name} · {c.domain}
                {c.visibility_pct != null ? ` · ${c.visibility_pct}%` : ''}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="crece-card p-4 sm:p-6 space-y-3">
        <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{ci('backlinks')}</h2>
        <p className="text-sm text-crece-muted">{ci('backlinksHint')}</p>
        {backlinks.length === 0 ? (
          settled ? <p className="text-sm text-crece-muted">{ci('backlinksEmpty')}</p> : null
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-crece-muted">
                <tr>
                  <th className="py-2 pr-3 font-medium">{ci('domain')}</th>
                  <th className="py-2 pr-3 font-medium">{ci('dr')}</th>
                  <th className="py-2 font-medium">{ci('overlap')}</th>
                </tr>
              </thead>
              <tbody>
                {backlinks.map((row) => (
                  <tr key={row.domain} className="border-t border-gray-100 dark:border-white/10">
                    <td className="py-2 pr-3 font-medium align-top">
                      <div>{row.domain}</div>
                      {row.example_url ? (
                        <a
                          href={row.example_url}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-0.5 block max-w-xs truncate font-normal text-crece-muted underline"
                        >
                          {sourceLabel(row)}
                        </a>
                      ) : null}
                    </td>
                    <td className="py-2 pr-3 align-top">{fmtNum(row.dr)}</td>
                    <td className="py-2 align-top">
                      {overlapOf(row) ? `${overlapOf(row)} · ` : ''}
                      {(row.competitors || []).map((c) => c.name || c.domain).join(', ')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="crece-card p-4 sm:p-6 space-y-4">
        <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{ci('sitemaps')}</h2>
        <p className="text-sm text-crece-muted">{ci('sitemapsHint')}</p>
        {(sitemap.sites || []).length > 0 ? (
          <ul className="grid gap-2 sm:grid-cols-2">
            {sitemap.sites.map((site) => {
              const line = typeSentence(site.types, ci)
              return (
                <li key={site.domain} className="rounded-xl border border-gray-200 p-3 text-sm dark:border-white/10">
                  <p className="font-semibold">{site.name || site.domain}</p>
                  {line ? <p className="mt-1 text-crece-ink dark:text-zinc-100">{line}</p> : null}
                  <p className="text-crece-muted">
                    {fmtNum(site.url_count)} {ci('urls')}
                    {site.truncated ? ` · ${ci('truncated')}` : ''}
                  </p>
                </li>
              )
            })}
          </ul>
        ) : null}
        <div>
          <h3 className="text-sm font-semibold">{ci('repeatedKeywords')}</h3>
          {repeatedExamples(sitemap).length === 0 ? (
            settled ? <p className="mt-2 text-sm text-crece-muted">{ci('repeatedEmpty')}</p> : null
          ) : (
            <ul className="mt-2 space-y-1">
              {repeatedExamples(sitemap).map((row) => {
                const who = namesFor(row.competitors, sitemap.sites)
                return (
                  <li key={row.keyword} className="text-sm">
                    <span className="font-medium">{row.keyword}</span>
                    {who ? <span className="text-crece-muted"> — {who}</span> : null}
                  </li>
                )
              })}
            </ul>
          )}
        </div>
        <div>
          <h3 className="text-sm font-semibold">{ci('gaps')}</h3>
          {(sitemap.long_tail_gaps || []).length === 0 ? (
            settled ? <p className="mt-2 text-sm text-crece-muted">{ci('gapsEmpty')}</p> : null
          ) : (
            <ul className="mt-2 space-y-2">
              {sitemap.long_tail_gaps.map((cl) => (
                <li key={cl.label}>
                  <p className="text-sm font-medium">{cl.label}</p>
                  <ul className="mt-1 space-y-1">
                    {(cl.keywords || []).map((k) => (
                      <li key={k.keyword} className="text-sm text-crece-muted">
                        {k.keyword}
                        {k.search_volume != null ? ` · ${ci('volume')} ${fmtNum(k.search_volume)}` : ''}
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      <section className="crece-card p-4 sm:p-6 space-y-4">
        <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{ci('gapsWhy')}</h2>
        <p className="text-sm text-crece-muted">{ci('gapsWhyHint')}</p>
        {reads.map((row) => (
          <article key={row.keyword} className="rounded-xl border border-gray-200 p-3 dark:border-white/10">
            <h3 className="font-semibold">{row.keyword}</h3>
            <p className="text-xs text-crece-muted">
              {row.opportunity_status || '—'}
              {row.combined_volume != null ? ` · ${ci('volume')} ${fmtNum(row.combined_volume)}` : ''}
              {` · ${ci('pagesRead')} ${fmtNum(row.pages_read)}`}
            </p>
            {(row.pages || []).length > 0 ? (
              <ol className="mt-2 space-y-1 text-sm">
                <li className="font-semibold">{ci('serpPages')}</li>
                {row.pages.map((page) => (
                  <li key={page.url || page.position}>
                    <a href={page.url} target="_blank" rel="noreferrer" className="underline">
                      {page.position ? `${page.position}. ` : ''}
                      {page.title || page.domain}
                    </a>
                    {page.dr != null ? <span className="text-crece-muted"> · DR {fmtNum(page.dr)}</span> : null}
                  </li>
                ))}
              </ol>
            ) : null}
            <div className="mt-2 grid gap-3 sm:grid-cols-2">
              <div>
                <p className="text-sm font-semibold">{ci('why')}</p>
                <ul className="mt-1 list-disc pl-5 text-sm">
                  {(row.why || []).map((id) => (
                    <li key={id}>{ci(WHY_KEY[id] || id)}</li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="text-sm font-semibold">{ci('missing')}</p>
                <ul className="mt-1 list-disc pl-5 text-sm">
                  {(row.missing || []).map((id) => (
                    <li key={id}>{ci(MISSING_KEY[id] || id)}</li>
                  ))}
                </ul>
              </div>
            </div>
          </article>
        ))}
      </section>

      <section className="crece-card p-4 sm:p-6 space-y-3">
        <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{ci('listings')}</h2>
        <p className="text-sm text-crece-muted">{ci('listingsHint')}</p>
        {listings.length === 0 ? (
          settled ? <p className="text-sm text-crece-muted">{ci('listingsEmpty')}</p> : null
        ) : (
          <ul className="space-y-3">
            {listings.map((row) => (
              <li key={row.url} className="rounded-xl border border-gray-200 p-3 dark:border-white/10">
                <a href={row.url} target="_blank" rel="noreferrer" className="font-semibold text-crece-ink underline dark:text-zinc-100">
                  {row.title || row.domain}
                </a>
                <p className="text-sm text-crece-muted">
                  {row.domain}
                  {row.dr != null ? ` · DR ${fmtNum(row.dr)}` : ''}
                  {row.links_competitors ? ` · ${ci('linksCompetitors')}` : ''}
                </p>
                {row.email_subject || row.email_body ? (
                  <div className="mt-2 rounded-lg bg-gray-50 p-3 dark:bg-white/5">
                    <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted">{ci('suggestedEmail')}</p>
                    {row.email_subject ? <p className="mt-1 text-sm font-semibold">{row.email_subject}</p> : null}
                    {row.email_body ? (
                      <p className="mt-1 whitespace-pre-wrap text-sm text-crece-muted">{row.email_body}</p>
                    ) : null}
                  </div>
                ) : null}
                <button
                  type="button"
                  onClick={() => copyEmail(row)}
                  className="mt-2 rounded-lg border border-gray-200 px-3 py-1.5 text-sm font-semibold dark:border-white/10"
                >
                  {copiedUrl === row.url ? ci('copied') : ci('copyEmail')}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

export default function AdminCompetitorIntel() {
  const { t } = useI18n()
  const ci = (k, vars) => t(`adminTesting.competitorIntel.${k}`, vars)
  useOutletContext()

  const [brands, setBrands] = useState([])
  const [brandId, setBrandId] = useState('')
  const [country, setCountry] = useState('')
  const [category, setCategory] = useState('')
  const [run, setRun] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [loadError, setLoadError] = useState('')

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

  useEffect(() => {
    if (!brandId) return undefined
    let cancelled = false
    adminCompetitorIntelLatest({ brandId })
      .then((d) => {
        if (!cancelled) setRun(d?.run || null)
      })
      .catch((e) => {
        if (!cancelled) setLoadError(e.message || '')
      })
    return () => {
      cancelled = true
    }
  }, [brandId])

  useEffect(() => {
    if (!run?.id || !running) return undefined
    const timer = setInterval(() => {
      adminCompetitorIntelGetRun(run.id)
        .then((d) => setRun(d))
        .catch(() => {})
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [run?.id, running])

  const analyze = async () => {
    setBusy(true)
    setError('')
    try {
      setRun(
        await adminCompetitorIntelAnalyze({
          brandId,
          countryIso: country,
          category,
        }),
      )
    } catch (e) {
      setError(e.message || ci('error'))
    } finally {
      setBusy(false)
    }
  }

  const phase = PHASE_KEY[run?.progress?.phase] ? ci(PHASE_KEY[run.progress.phase]) : ''

  return (
    <div className="space-y-5">
      <p className="text-sm text-crece-muted leading-relaxed">{ci('intro')}</p>
      <section className="crece-card p-4 sm:p-6 space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-sm font-medium text-crece-ink dark:text-zinc-100 space-y-1">
            <span>{ci('brand')}</span>
            <select
              className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
              value={brandId}
              onChange={(e) => {
                setBrandId(e.target.value)
                setRun(null)
                setCategory('')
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
            <span>{ci('country')}</span>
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
          <span>{ci('category')}</span>
          <input
            className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
            placeholder={ci('categoryPh')}
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          />
          <span className="block text-xs font-normal text-crece-muted">{ci('categoryHint')}</span>
        </label>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={analyze}
            disabled={busy || running || !brandId}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
          >
            {busy || running ? ci('analyzing') : ci('analyze')}
          </button>
          {running ? (
            <button
              type="button"
              onClick={() => adminCompetitorIntelStop(run.id).then(setRun).catch((e) => setError(e.message || ci('error')))}
              className="rounded-xl border border-gray-200 px-4 py-2.5 text-sm font-semibold dark:border-white/10"
            >
              {ci('stop')}
            </button>
          ) : null}
        </div>
        {running && phase ? <p className="text-sm text-crece-muted">{phase}</p> : null}
        {loadError ? <p className="text-sm text-red-600">{loadError}</p> : null}
        {error ? <p className="text-sm text-red-600">{error}</p> : null}
        {run?.error_message ? <p className="text-sm text-red-600">{run.error_message}</p> : null}
      </section>

      {run?.result ? (
        <IntelReport result={run.result} ci={ci} settled={!running} />
      ) : (
        <p className="text-sm text-crece-muted">{ci('empty')}</p>
      )}
    </div>
  )
}

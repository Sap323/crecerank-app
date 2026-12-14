import { useCallback, useEffect, useMemo, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import {
  adminGeoDigestDelete,
  adminGeoDigestEmailPreview,
  adminGeoDigestGenerate,
  adminGeoDigestGetRun,
  adminGeoDigestPatchItem,
  adminGeoDigestRuns,
  adminGeoDigestSend,
  adminGeoDigestSiteAccess,
  listBrands,
} from '../api'
import PlaybookTaskIcon from '../components/PlaybookTaskIcon.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

const POLL_MS = 3000
const TOPICS = ['competitors', 'technical', 'measurement', 'credibility', 'content', 'ugc', 'directories']

const COMP_METRICS = [
  'domain_rating',
  'referring_domains',
  'backlinks',
  'organic_traffic',
  'organic_keywords',
  'pages',
  'technical_ok',
  'social_platforms',
  'pagespeed',
]

function fmtMetric(metric, m) {
  const v = m?.[metric]
  if (v == null) return '—'
  if (metric === 'technical_ok') return m?.technical_total ? `${Math.round(v)}/${Math.round(m.technical_total)}` : String(Math.round(v))
  if (metric === 'domain_rating' || metric === 'pagespeed') return `${Math.round(v)}/100`
  return fmtNum(Math.round(v))
}

function brandLabel(b) {
  return (b?.official_name || b?.display_name || b?.url || b?.id || '').replace(/^https?:\/\//, '')
}

function fmtDate(iso, localeTag) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(localeTag || undefined, { dateStyle: 'medium', timeStyle: 'short' })
  } catch {
    return String(iso)
  }
}

function fmtNum(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  return Number.isFinite(v) ? v.toLocaleString() : '—'
}

function statusPill(status) {
  const base = 'inline-flex w-max items-center whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold'
  if (status === 'pass') return `${base} bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200`
  if (status === 'warn') return `${base} bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200`
  if (status === 'fail') return `${base} bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200`
  return `${base} bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300`
}

function gapPill(status) {
  const base = 'inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold'
  if (status === 'covered') return `${base} bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200`
  if (status === 'weak') return `${base} bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200`
  return `${base} bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200`
}

const UNCONFIRMABLE = new Set(['gsc', 'bing_webmaster'])

function techStatusLabel(p, t) {
  const st = p.status || 'unknown'
  if (st === 'warn' && UNCONFIRMABLE.has(p.check_id)) return t('status_unconfirmed')
  return t(`status_${st}`)
}

export function ItemControls({ item, t, onPatch }) {
  if (!item) return null
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <label className="inline-flex items-center gap-1">
        <input type="checkbox" checked={Boolean(item.done)} onChange={() => onPatch(item, { done: !item.done })} />
        {t('done')}
      </label>
      <label className="inline-flex items-center gap-1">
        <input
          type="checkbox"
          checked={Boolean(item.include_in_email)}
          onChange={() => onPatch(item, { includeInEmail: !item.include_in_email })}
        />
        {t('inEmail')}
      </label>
      <button
        type="button"
        onClick={() => onPatch(item, { dismissed: !item.dismissed })}
        className="rounded-md border border-gray-200 px-2 py-0.5 text-crece-muted dark:border-white/10"
      >
        {item.dismissed ? t('restore') : t('dismiss')}
      </button>
    </div>
  )
}

export function TechnicalTable({ items, t, onPatch, showActions = true, showScanColumn = true, noData = false, noDataExcept = null, unknownAsNoData = false }) {
  if (!items?.length) return <p className="text-sm text-crece-muted">{t('empty')}</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs uppercase tracking-wide text-crece-muted">
          <tr>
            <th className="py-2 pr-3">{t('colCheck')}</th>
            <th className="py-2 pr-3">{t('colStatus')}</th>
            <th className="py-2 pr-3">{t('colDetail')}</th>
            {showScanColumn ? (
              <th className="py-2 pr-3" title={t('colScanHelp')}>
                {t('colScan')}
              </th>
            ) : null}
            {showActions ? <th className="py-2">{t('colActions')}</th> : null}
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100 dark:divide-white/10">
          {items.map((it) => {
            const p = it.payload || {}
            const rowNoData = (noData && !(noDataExcept && noDataExcept.has(p.check_id))) || (unknownAsNoData && p.status === 'unknown')
            return (
              <tr key={it.id} className={it.dismissed ? 'opacity-50' : ''}>
                <td className="py-2 pr-3 font-medium text-crece-ink dark:text-zinc-100">{p.title || it.title}</td>
                <td className="py-2 pr-3 whitespace-nowrap">
                  <span className={statusPill(rowNoData ? 'unknown' : it.done && p.status !== 'pass' ? 'pass' : p.status)}>
                    {rowNoData ? t('noData') : it.done && p.status !== 'pass' ? t('status_done') : techStatusLabel(p, t)}
                  </span>
                </td>
                <td className="py-2 pr-3 text-crece-muted">
                  {rowNoData ? t('noData') : p.summary}
                  {!rowNoData && p.detail ? <div className="text-xs opacity-80 mt-0.5 break-all">{p.detail}</div> : null}
                </td>
                {showScanColumn ? (
                  <td className="py-2 pr-3 text-xs text-crece-muted">
                    {rowNoData ? (
                      <span>{t('noData')}</span>
                    ) : p.scan_status ? (
                      p.changed_since_scan ? (
                        <>
                          <span className={statusPill(p.scan_status)}>{t(`status_${p.scan_status}`)}</span>
                          <div className="mt-0.5 text-amber-700 dark:text-amber-300">{t('changed')}</div>
                        </>
                      ) : (
                        <span>{t('sameAsScan')}</span>
                      )
                    ) : (
                      <span>{t('notInScan')}</span>
                    )}
                  </td>
                ) : null}
                {showActions ? (
                  <td className="py-2">
                    <ItemControls item={it} t={t} onPatch={onPatch} />
                  </td>
                ) : null}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export function ContentGapCards({ items, t, onPatch, showActions = true }) {
  if (!items?.length) return <p className="text-sm text-crece-muted">{t('emptyContent')}</p>
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {items.map((it) => {
        const p = it.payload || {}
        return (
          <article
            key={it.id}
            className={`rounded-xl border border-gray-200 p-3 space-y-2 dark:border-white/10 ${it.dismissed ? 'opacity-50' : ''}`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-base font-semibold text-crece-ink dark:text-zinc-100">{p.keyword}</h3>
              <span className={gapPill(p.status)}>{t(`gap_${p.status || 'gap'}`)}</span>
            </div>
            <p className="text-xs text-crece-muted">
              {p.intent_label}
              {p.brand_position ? ` · ${t('position')} #${p.brand_position}` : p.serp_checked ? ` · ${t('notTop10')}` : ''}
            </p>
            <div className="flex flex-wrap gap-2 text-xs">
              <span className="rounded-md bg-gray-100 px-2 py-0.5 dark:bg-zinc-800">
                {t('volume')}: {p.volume != null ? `${fmtNum(p.volume)} ${t('searches')}` : t('noVolume')}
              </span>
              {p.difficulty != null ? (
                <span className="rounded-md bg-gray-100 px-2 py-0.5 dark:bg-zinc-800">
                  {t('difficulty')}: {p.difficulty}/100{p.difficulty_label ? ` · ${p.difficulty_label}` : ''}
                </span>
              ) : null}
            </div>
            {p.action ? (
              <p className="rounded-lg bg-gray-50 px-2 py-1.5 text-sm text-crece-ink dark:bg-zinc-900 dark:text-zinc-100">
                <span className="font-semibold">{t('whatToDo')}:</span> {p.action}
              </p>
            ) : null}
            {p.recommended_page_type && p.status === 'gap' ? (
              <p className="text-xs text-crece-muted">
                {t('format')}: {p.recommended_page_type}
              </p>
            ) : null}
            {p.own_url ? (
              <p className="text-xs text-crece-muted break-all">
                {t('ownUrl')}:{' '}
                <a href={p.own_url} target="_blank" rel="noreferrer" className="underline">
                  {p.own_url}
                </a>
                {p.own_match_score != null ? ` (${t('urlMatch', { pct: Math.round(p.own_match_score * 100) })})` : ''}
              </p>
            ) : null}
            {Array.isArray(p.headlines) && p.headlines.length ? (
              <div>
                <p className="text-xs font-semibold text-crece-muted">{p.status === 'weak' ? t('headlinesWeak') : t('headlines')}</p>
                <ul className="list-disc pl-5 text-sm text-crece-ink dark:text-zinc-100">
                  {p.headlines.map((h, i) => (
                    <li key={i} className={i === 0 ? 'font-semibold' : ''}>
                      {h}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {p.why ? (
              <p className="text-xs text-crece-muted">
                {t('why')}: {p.why}
              </p>
            ) : null}
            {Array.isArray(p.competitors) && p.competitors.length ? (
              <p className="text-xs text-crece-muted">
                {t('competitors')}: {p.competitors.map((c) => c.domain).filter(Boolean).join(', ')}
              </p>
            ) : null}
            {showActions ? <ItemControls item={it} t={t} onPatch={onPatch} /> : null}
          </article>
        )
      })}
    </div>
  )
}

export function DirectoryCards({ items, t, onPatch, showActions = true, listedAsChips = false }) {
  const pending = (items || []).filter((it) => (it.payload || {}).listed !== true)
  const listed = (items || []).filter((it) => (it.payload || {}).listed === true)
  if (!pending.length && !listed.length) return <p className="text-sm text-crece-muted">{t('emptyDirectories')}</p>

  const cards = listedAsChips ? pending : items || []

  return (
    <div className="space-y-3">
      {cards.length ? (
        <div className="grid gap-3 md:grid-cols-2">
          {cards.map((it) => {
            const p = it.payload || {}
            const isListed = p.listed
            return (
              <article
                key={it.id}
                className={`rounded-xl border border-gray-200 p-3 space-y-2 dark:border-white/10 ${it.dismissed ? 'opacity-50' : ''}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
                    {p.name} <span className="text-xs font-normal text-crece-muted">{p.host}</span>
                  </h3>
                  <span className={gapPill(isListed === true ? 'covered' : isListed === false ? 'gap' : 'weak')}>
                    {isListed === true ? t('listed') : isListed === false ? t('notListed') : t('notChecked')}
                  </span>
                </div>
                <p className="text-xs text-crece-muted">
                  {t('citations')}: {fmtNum(p.citation_count)}
                  {Array.isArray(p.providers) && p.providers.length ? ` · ${p.providers.join(', ')}` : ''}
                  {p.kind ? ` · ${p.kind}` : ''}
                  {p.known === false ? ` · ${t('heuristic')}` : ''}
                  {p.source === 'fallback' ? ` · ${t('fallbackDir')}` : ''}
                </p>
                {p.why ? <p className="text-sm text-crece-ink dark:text-zinc-200">{p.why}</p> : null}
                {p.listed_checked ? (
                  <p className="text-xs text-crece-muted">
                    {p.listed_method === 'backlink'
                      ? t('verifiedBacklink', { n: p.backlinks ?? 0 })
                      : p.listed_method === 'serp'
                        ? t('verifiedSerp')
                        : ''}
                  </p>
                ) : null}
                {Array.isArray(p.sample_urls) && p.sample_urls.length ? (
                  <ul className="text-xs text-crece-muted break-all space-y-0.5">
                    {p.sample_urls.map((u) => (
                      <li key={u}>
                        <a href={u} target="_blank" rel="noreferrer" className="underline">
                          {u}
                        </a>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {p.evidence_url ? (
                  <p className="text-xs text-emerald-700 dark:text-emerald-300 break-all">
                    {t('evidence')}:{' '}
                    <a href={p.evidence_url} target="_blank" rel="noreferrer" className="underline">
                      {p.evidence_url}
                    </a>
                  </p>
                ) : null}
                {isListed !== true ? (
                  <div className="text-xs space-y-0.5 break-all">
                    {p.known && p.signup_url ? (
                      <p>
                        {t('signup')}:{' '}
                        <a href={p.signup_url} target="_blank" rel="noreferrer" className="underline text-crece-ink dark:text-zinc-100">
                          {p.signup_url}
                        </a>
                      </p>
                    ) : null}
                    {p.contact_url ? (
                      <p>
                        {p.contact_kind === 'submit' ? t('submitPage') : t('contactPage')}:{' '}
                        <a href={p.contact_url} target="_blank" rel="noreferrer" className="underline text-crece-ink dark:text-zinc-100">
                          {p.contact_url}
                        </a>
                      </p>
                    ) : null}
                    {p.contact_email ? (
                      <p>
                        {t('contactEmail')}:{' '}
                        <a href={`mailto:${p.contact_email}`} className="underline text-crece-ink dark:text-zinc-100">
                          {p.contact_email}
                        </a>
                      </p>
                    ) : null}
                    {!p.contact_url && !p.contact_email && !(p.known && p.signup_url) ? (
                      <p className="text-crece-muted">{t('noContact')}</p>
                    ) : null}
                  </div>
                ) : null}
                {showActions ? <ItemControls item={it} t={t} onPatch={onPatch} /> : null}
              </article>
            )
          })}
        </div>
      ) : null}
      {listedAsChips && listed.length ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-crece-muted">{t('alreadyListedHint')}</span>
          {listed.map((it) => {
            const p = it.payload || {}
            return (
              <span
                key={it.id}
                className="inline-flex items-center rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-200"
              >
                {p.name || p.host}
              </span>
            )
          })}
        </div>
      ) : null}
    </div>
  )
}

const OPP_CHANNEL_KEYS = {
  google: 'oppChannel_google',
  trustpilot: 'oppChannel_trustpilot',
  clutch: 'oppChannel_clutch',
  reddit: 'oppChannel_reddit',
  youtube: 'oppChannel_youtube',
  linkedin: 'oppChannel_linkedin',
  mixed: 'oppChannel_mixed',
}

function oppChannelLabel(channel, t) {
  const key = OPP_CHANNEL_KEYS[String(channel || '').toLowerCase()] || OPP_CHANNEL_KEYS.mixed
  const label = t(key)
  if (!label || label === key) return channel || '—'
  return label
}

function prettyUrl(url) {
  try {
    const u = new URL(String(url || ''))
    const host = u.hostname.replace(/^www\./, '')
    const path = (u.pathname || '/').replace(/\/+$/, '') || '/'
    if (path === '/') return host
    const shortPath = path.length > 36 ? `${path.slice(0, 33)}...` : path
    return `${host}${shortPath}`
  } catch {
    return String(url || '')
  }
}

function groupOpportunitySourcesByUrl(sources = []) {
  const grouped = new Map()
  for (const src of sources || []) {
    const url = String(src?.url || '').trim()
    if (!url) continue
    if (!grouped.has(url)) {
      grouped.set(url, {
        url,
        channel: src?.channel || 'other',
        language: src?.language || '',
        rating: src?.rating,
        quotes: [],
      })
    }
    const row = grouped.get(url)
    if (src?.quote && !row.quotes.includes(src.quote)) row.quotes.push(src.quote)
  }
  return Array.from(grouped.values())
}

export function BusinessOpportunityCards({ items, t, onPatch, showActions = true }) {
  const [openId, setOpenId] = useState(null)
  if (!items?.length) return <p className="text-sm text-crece-muted">{t('emptyOpportunities')}</p>
  return (
    <div className="space-y-3">
      {items.map((it) => {
        const p = it.payload || {}
        const sources = groupOpportunitySourcesByUrl(Array.isArray(p.justification?.sources) ? p.justification.sources : [])
        const sharePct = p.mention_share != null ? Math.round(Number(p.mention_share) * 100) : null
        const expanded = openId === it.id
        return (
          <article
            key={it.id}
            className={`rounded-xl border border-gray-200 p-3 space-y-2 dark:border-white/10 ${it.dismissed ? 'opacity-50' : ''}`}
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0 space-y-1">
                <h3 className="text-base font-semibold text-crece-ink dark:text-zinc-100">{p.title || it.title}</h3>
                <p className="text-xs text-crece-muted">
                  {p.competitor_name || p.competitor_domain || '—'}
                  {' · '}
                  {oppChannelLabel(p.channel, t)}
                </p>
              </div>
              <span className={gapPill(Number(p.relevance || 0) >= 70 ? 'gap' : Number(p.relevance || 0) >= 40 ? 'weak' : 'covered')}>
                {t('oppRelevance', { n: p.relevance != null ? Math.round(p.relevance) : '—' })}
              </span>
            </div>
            {p.summary ? <p className="text-sm text-crece-ink dark:text-zinc-200">{p.summary}</p> : null}
            {p.why_it_matters ? <p className="text-xs text-crece-muted">{p.why_it_matters}</p> : null}
            {sharePct != null || p.mention_count != null ? (
              <p className="text-xs text-crece-muted">
                {t('oppFrequency', {
                  count: p.mention_count ?? 0,
                  pct: sharePct != null ? sharePct : '—',
                })}
              </p>
            ) : null}
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <button
                type="button"
                onClick={() => setOpenId(expanded ? null : it.id)}
                className="rounded-md border border-gray-200 px-2 py-1 text-crece-muted dark:border-white/10"
              >
                {expanded ? t('oppHideJustification') : t('oppViewJustification')}
              </button>
            </div>
            {expanded ? (
              <div className="rounded-lg bg-zinc-50 p-2 space-y-2 dark:bg-zinc-900/50">
                {!sources.length && p.evidence_quote ? (
                  <blockquote className="text-sm italic text-crece-ink dark:text-zinc-200 border-l-2 border-crece-mint pl-2">
                    “{p.evidence_quote}”
                  </blockquote>
                ) : null}
                {sources.length ? (
                  <ul className="space-y-2">
                    {sources.map((src, idx) => (
                      <li key={`${src.url}-${idx}`} className="text-xs text-crece-muted space-y-0.5">
                        <p>
                          {oppChannelLabel(src.channel, t)}
                          {src.language ? ` · ${String(src.language).toUpperCase()}` : ''}
                          {src.rating != null ? ` · ${src.rating}/5` : ''}
                        </p>
                        {src.quotes.map((quote, quoteIdx) => (
                          <p key={`${src.url}-q-${quoteIdx}`} className="text-crece-ink dark:text-zinc-200">
                            “{quote}”
                          </p>
                        ))}
                        {src.url ? (
                          <a href={src.url} target="_blank" rel="noreferrer" className="underline break-all">
                            {prettyUrl(src.url)}
                          </a>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}
            {showActions ? <ItemControls item={it} t={t} onPatch={onPatch} /> : null}
          </article>
        )
      })}
    </div>
  )
}

export function CompetitorCards({ items, brand, t, onPatch, showActions = true }) {
  if (!items?.length) return <p className="text-sm text-crece-muted">{t('emptyCompetitors')}</p>
  const bm = brand?.metrics || {}
  return (
    <div className="space-y-3">
      <div className="grid gap-3 md:grid-cols-2">
        {items.map((it) => {
          const p = it.payload || {}
          return (
            <article
              key={it.id}
              className={`rounded-xl border border-gray-200 p-3 space-y-2 dark:border-white/10 ${it.dismissed ? 'opacity-50' : ''}`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
                  {p.name}{' '}
                  <a href={p.url} target="_blank" rel="noreferrer" className="text-xs font-normal text-crece-muted underline">
                    {p.domain}
                  </a>
                </h3>
                <span className={gapPill('gap')}>
                  {t('compVisibility', { vis: p.visibility_pct != null ? Math.round(p.visibility_pct) : '—' })}
                </span>
              </div>
              {Array.isArray(p.reasons) && p.reasons.length ? (
                <ul className="text-sm space-y-1.5">
                  {p.reasons.map((r) => (
                    <li key={r.metric} className="text-crece-ink dark:text-zinc-200">
                      <span className="text-red-600 dark:text-red-400 mr-1">✗</span>
                      {r.text}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-crece-muted">{t('compNoReasons')}</p>
              )}
              {Array.isArray(p.social) && p.social.length ? (
                <p className="text-xs text-crece-muted">
                  {t('compSocial')}: {p.social.join(', ')}
                </p>
              ) : null}
              {showActions ? <ItemControls item={it} t={t} onPatch={onPatch} /> : null}
            </article>
          )
        })}
      </div>
      <div className="overflow-x-auto rounded-xl border border-gray-200 dark:border-white/10">
        <table className="w-full text-left text-xs min-w-[560px]">
          <thead className="border-b border-gray-200 dark:border-white/10 text-crece-muted">
            <tr>
              <th className="px-3 py-2">{t('compMetric')}</th>
              <th className="px-3 py-2 text-right font-semibold text-crece-ink dark:text-zinc-100">{brand?.name || '—'}</th>
              {items.map((it) => (
                <th key={it.id} className="px-3 py-2 text-right">
                  {it.payload?.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {COMP_METRICS.map((metric) => (
              <tr key={metric} className="border-b border-gray-100 dark:border-white/5 last:border-0">
                <td className="px-3 py-1.5 text-crece-ink dark:text-zinc-200">{t(`metric_${metric}`)}</td>
                <td className="px-3 py-1.5 text-right tabular-nums font-semibold text-crece-ink dark:text-zinc-100">{fmtMetric(metric, bm)}</td>
                {items.map((it) => (
                  <td key={it.id} className="px-3 py-1.5 text-right tabular-nums">
                    {fmtMetric(metric, it.payload?.metrics)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

const UGC_CHANNEL_ORDER = ['reddit', 'youtube', 'linkedin', 'instagram', 'tiktok', 'twitter', 'facebook', 'quora', 'other']

function ugcChannelLabel(channel, t) {
  const key = `ugcChannel_${channel}`
  const label = t(key)
  if (!label || label === key) return channel.charAt(0).toUpperCase() + channel.slice(1)
  return label
}

function groupUgcByChannel(items) {
  const groups = new Map()
  for (const item of items || []) {
    const channel = String(item?.channel || 'other').toLowerCase() || 'other'
    if (!groups.has(channel)) groups.set(channel, [])
    groups.get(channel).push(item)
  }
  const ordered = UGC_CHANNEL_ORDER.filter((channel) => groups.has(channel))
  for (const channel of groups.keys()) {
    if (!ordered.includes(channel)) ordered.push(channel)
  }
  return ordered.map((channel) => ({ channel, items: groups.get(channel) }))
}

export function UgcList({ ugc, t }) {
  const items = ugc?.items || []
  if (!items.length && !ugc?.generated) return <p className="text-sm text-crece-muted">{t('ugcNotGenerated')}</p>
  if (!items.length) return <p className="text-sm text-crece-muted">{t('ugcNone')}</p>
  const groups = groupUgcByChannel(items)
  return (
    <div className="space-y-4">
      {groups.map((group) => (
        <section key={group.channel} className="space-y-2">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-crece-ink dark:text-zinc-100">
            <PlaybookTaskIcon variant={group.channel} colored />
            {ugcChannelLabel(group.channel, t)}
          </h3>
          <ul className="space-y-2">
            {group.items.map((u) => (
              <li key={u.ugc_item_id || u.url} className="rounded-xl border border-gray-200 p-3 dark:border-white/10">
                <a href={u.url} target="_blank" rel="noreferrer" className="text-sm font-semibold text-crece-ink underline dark:text-zinc-100">
                  {u.title || u.url}
                </a>
                {/* Por ahora no se muestra el comentario sugerido; queda en el payload. */}
                {u.why_it_matters ? <p className="mt-1 text-xs text-crece-muted">{u.why_it_matters}</p> : null}
              </li>
            ))}
          </ul>
        </section>
      ))}
      <p className="text-xs text-crece-muted">
        {t('ugcPending', { n: ugc.total_pending ?? items.length, done: ugc.total_commented ?? 0 })}
      </p>
    </div>
  )
}

export function StatsSeries({ stats, t, localeTag }) {
  const series = stats?.series || []
  if (!series.length) return null
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead className="text-left uppercase tracking-wide text-crece-muted">
          <tr>
            <th className="py-1 pr-3">{t('colDate')}</th>
            <th className="py-1 pr-3">{t('colVisibility')}</th>
            <th className="py-1 pr-3">{t('colTech')}</th>
            <th className="py-1 pr-3">{t('colGaps')}</th>
            <th className="py-1 pr-3">{t('colDirs')}</th>
            <th className="py-1 pr-3">{t('colUgc')}</th>
            <th className="py-1 pr-3">{t('colDoneCount')}</th>
            <th className="py-1 pr-3">{t('colFixed')}</th>
            <th className="py-1">{t('colEmail')}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100 dark:divide-white/10">
          {series.map((s) => (
            <tr key={s.run_id}>
              <td className="py-1 pr-3">{fmtDate(s.created_at, localeTag)}</td>
              <td className="py-1 pr-3">{s.visibility_pct != null ? `${Math.round(s.visibility_pct)}%` : '—'}</td>
              <td className="py-1 pr-3">
                {s.technical_ok}/{s.technical_total}
              </td>
              <td className="py-1 pr-3">
                {s.content_gaps}/{s.content_total}
              </td>
              <td className="py-1 pr-3">{s.directories_missing}</td>
              <td className="py-1 pr-3">{s.ugc_pending}</td>
              <td className="py-1 pr-3">{s.done}</td>
              <td className="py-1 pr-3">{s.fixed_since_previous}</td>
              <td className="py-1">{s.email_sent_at ? fmtDate(s.email_sent_at, localeTag) : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function AdminGeoDigest() {
  const { t, localeTag } = useI18n()
  const gd = (k, vars) => t(`adminTesting.geoDigest.${k}`, vars)
  useOutletContext()

  const [brands, setBrands] = useState([])
  const [brandId, setBrandId] = useState('')
  const [runs, setRuns] = useState([])
  const [stats, setStats] = useState(null)
  const [ownerEmail, setOwnerEmail] = useState('')
  const [run, setRun] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [preview, setPreview] = useState(null)
  const [previewMode, setPreviewMode] = useState('html')
  const [customTo, setCustomTo] = useState('')
  const [asTrial, setAsTrial] = useState(true)
  // Orden de envío: competidores → técnico → medición → credibilidad → contenido → UGC → directorios.
  const [topic, setTopic] = useState('competitors')
  const [access, setAccess] = useState(null)
  const [accessBusy, setAccessBusy] = useState(false)

  const running = Boolean(run?.running)

  useEffect(() => {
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
      .catch((e) => setError(e.message || t('adminTesting.loadBrandsError')))
  }, [t])

  const loadRuns = useCallback(
    async (id = brandId) => {
      if (!id) return
      const d = await adminGeoDigestRuns({ brandId: id })
      setRuns(Array.isArray(d?.runs) ? d.runs : [])
      setStats(d?.stats || null)
      setOwnerEmail(d?.owner_email || '')
      const latest = d?.latest || null
      // No pisar un run recién disparado por "Generar" con una lista cargada antes de que existiera.
      setRun((prev) => (prev?.running && latest?.id !== prev.id ? prev : latest))
    },
    [brandId],
  )

  useEffect(() => {
    setRun(null)
    setPreview(null)
    setNotice('')
    if (!brandId) return
    loadRuns(brandId).catch((e) => setError(e.message || ''))
  }, [brandId]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!running || !brandId || !run?.id) return undefined
    const timer = setInterval(() => {
      adminGeoDigestGetRun({ brandId, runId: run.id })
        .then((d) => {
          setRun(d)
          if (!d?.running) loadRuns(brandId).catch(() => {})
        })
        .catch(() => {})
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [running, brandId, run?.id, loadRuns])

  const checkAccess = async () => {
    setAccessBusy(true)
    setError('')
    try {
      setAccess(await adminGeoDigestSiteAccess())
    } catch (e) {
      setError(e.message || gd('accessError'))
    } finally {
      setAccessBusy(false)
    }
  }

  const generate = async () => {
    if (!brandId) return
    setBusy(true)
    setError('')
    setNotice('')
    setPreview(null)
    try {
      const d = await adminGeoDigestGenerate({ brandId })
      setRun(d)
    } catch (e) {
      setError(e.message || gd('error'))
    } finally {
      setBusy(false)
    }
  }

  const openRun = async (id) => {
    setPreview(null)
    try {
      const d = await adminGeoDigestGetRun({ brandId, runId: id })
      setRun(d)
    } catch (e) {
      setError(e.message || '')
    }
  }

  const removeRun = async (id) => {
    if (!window.confirm(gd('deleteConfirm'))) return
    try {
      await adminGeoDigestDelete({ brandId, runId: id })
      await loadRuns(brandId)
    } catch (e) {
      setError(e.message || '')
    }
  }

  const onPatch = async (item, patch) => {
    try {
      const updated = await adminGeoDigestPatchItem({ brandId, itemId: item.id, ...patch })
      setRun((prev) => {
        if (!prev?.items) return prev
        const items = {}
        for (const [kind, list] of Object.entries(prev.items)) {
          items[kind] = list.map((it) => (it.id === item.id ? { ...it, ...updated } : it))
        }
        return { ...prev, items }
      })
      setPreview(null)
    } catch (e) {
      setError(e.message || '')
    }
  }

  const loadPreview = async () => {
    if (!run?.id) return
    setBusy(true)
    setError('')
    try {
      const d = await adminGeoDigestEmailPreview({ brandId, runId: run.id, topic, asTrial })
      setPreview(d)
    } catch (e) {
      setError(e.message || '')
    } finally {
      setBusy(false)
    }
  }

  const send = async (to, test) => {
    if (!run?.id) return
    if (!test && !window.confirm(gd('sendOwnerConfirm', { email: to === 'owner' ? ownerEmail : to, topic: gd(`topic_${topic}`) }))) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const d = await adminGeoDigestSend({ brandId, runId: run.id, to, test, topic, asTrial: Boolean(test && asTrial) })
      setRun((prev) => ({ ...(prev || {}), ...d, items: prev?.items, sections: prev?.sections, summary: prev?.summary }))
      const sentTopics = (d?.topics_sent || []).map((k) => gd(`topic_${k}`)).join(', ')
      if (d?.skipped_reason === 'site_unreachable') {
        setNotice(gd('skippedUnreachable', { status: d.home_status ?? sections.technical?.home_status ?? '—' }))
      } else if (d?.skipped_reason === 'paid_only') {
        setNotice(gd('skippedPaidOnly'))
      } else if (!d?.sent) {
        setNotice(gd('skippedEmpty'))
      } else {
        setNotice(`${test ? gd('sentTest') : gd('sentOwner')}${sentTopics ? ` (${sentTopics})` : ''}`)
      }
      loadRuns(brandId).catch(() => {})
    } catch (e) {
      setError(e.message || '')
    } finally {
      setBusy(false)
    }
  }

  const summary = run?.summary
  const sections = run?.sections || {}
  const warnings = sections.warnings || []
  const progressStep = run?.step_progress?.step
  const siteUnreachable = sections.technical?.home_ok === false

  const costLabel = useMemo(() => {
    const c = run?.cost_summary || {}
    const parts = []
    if (c.dfseo_usd) parts.push(`DataForSEO $${Number(c.dfseo_usd).toFixed(3)}`)
    if (c.ahrefs_units) parts.push(`Ahrefs ${Number(c.ahrefs_units).toFixed(0)} u`)
    if (c.openai_calls) parts.push(`OpenAI ${c.openai_calls} calls`)
    return parts.join(' · ')
  }, [run?.cost_summary])

  return (
    <div className="space-y-5">
      <section className="crece-card p-4 sm:p-6 space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-1">
            <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">{gd('accessTitle')}</h2>
            <p className="text-sm text-crece-muted max-w-2xl">{gd('accessHint')}</p>
          </div>
          <button
            type="button"
            onClick={checkAccess}
            disabled={accessBusy}
            className="rounded-xl border border-gray-200 px-4 py-2.5 text-sm font-semibold text-crece-ink disabled:opacity-40 dark:border-white/10 dark:text-zinc-100"
          >
            {accessBusy ? gd('accessChecking') : gd('accessCta')}
          </button>
        </div>
        {access ? (
          <div className="space-y-2">
            <p className="text-xs text-crece-muted">
              {gd('accessSummary', { ok: access.can_receive ?? 0, blocked: access.blocked ?? 0 })}
            </p>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs uppercase tracking-wide text-crece-muted">
                  <tr>
                    <th className="py-2 pr-3">{gd('accessColBrand')}</th>
                    <th className="py-2 pr-3">{gd('accessColUrl')}</th>
                    <th className="py-2 pr-3">{gd('accessColStatus')}</th>
                    <th className="py-2">{gd('accessColResult')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100 dark:divide-white/10">
                  {(access.brands || []).map((row) => (
                    <tr key={row.id || row.url}>
                      <td className="py-2 pr-3 font-medium text-crece-ink dark:text-zinc-100">{row.name}</td>
                      <td className="py-2 pr-3 text-crece-muted break-all">{row.url || '—'}</td>
                      <td className="py-2 pr-3 tabular-nums">{row.status ? row.status : '—'}</td>
                      <td className="py-2">
                        <span className={row.can_receive ? 'text-emerald-700 dark:text-emerald-300' : 'text-amber-800 dark:text-amber-200'}>
                          {row.can_receive ? gd('accessYes') : gd('accessNo')}
                        </span>
                        {!row.can_receive && row.reason ? <div className="text-xs text-crece-muted">{row.reason}</div> : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </section>

      <section className="crece-card p-4 sm:p-6 space-y-4">
        <p className="text-sm text-crece-muted">{gd('intro')}</p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="block text-sm font-medium text-crece-ink dark:text-zinc-100 space-y-1 min-w-[16rem]">
            <span>{gd('brand')}</span>
            <select
              className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
              value={brandId}
              onChange={(e) => setBrandId(e.target.value)}
            >
              {brands.map((b) => (
                <option key={b.id} value={b.id}>
                  {brandLabel(b)}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={generate}
            disabled={busy || running || !brandId}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
          >
            {running ? gd('generating', { step: progressStep || '…' }) : gd('generate')}
          </button>
          {ownerEmail ? (
            <span className="text-xs text-crece-muted">
              {gd('owner')}: {ownerEmail}
              {asTrial
                ? ` · ${gd('ctaHintTrial', { n: 8 })}`
                : run?.recipient?.is_trial
                  ? ` · ${gd('ctaHintTrial', { n: run.recipient.trial_days_left ?? '—' })}`
                  : run?.recipient
                    ? ` · ${gd('ctaHintPaid')}`
                    : ''}
            </span>
          ) : null}
        </div>
        {error ? <p className="text-sm text-red-600">{error}</p> : null}
        {notice ? <p className="text-sm text-emerald-700 dark:text-emerald-300">{notice}</p> : null}
        {run?.error_message ? <p className="text-sm text-red-600">{run.error_message}</p> : null}
      </section>

      {run && !running ? (
        <section className="crece-card p-4 sm:p-6 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">{gd('digestOf', { date: fmtDate(run.created_at, localeTag) })}</h2>
              <p className="text-xs text-crece-muted">
                {run.visibility_pct != null ? `${gd('visibility')}: ${Math.round(run.visibility_pct)}%` : gd('noScan')}
                {run.visibility_delta != null ? ` (${run.visibility_delta > 0 ? '+' : ''}${run.visibility_delta} ${gd('vsPrev')})` : ''}
                {costLabel ? ` · ${costLabel}` : ''}
              </p>
            </div>
            {summary ? (
              <div className="flex flex-wrap gap-2 text-xs">
                <span className="rounded-full bg-gray-100 px-2 py-1 dark:bg-zinc-800">
                  {siteUnreachable ? gd('noData') : gd('sumTech', { ok: summary.technical_ok, total: summary.technical_total })}
                </span>
                <span className="rounded-full bg-gray-100 px-2 py-1 dark:bg-zinc-800">{gd('sumUgc', { n: summary.ugc_pending })}</span>
                <span className="rounded-full bg-gray-100 px-2 py-1 dark:bg-zinc-800">
                  {gd('sumGaps', { n: summary.content_gaps, total: summary.content_total })}
                </span>
                <span className="rounded-full bg-gray-100 px-2 py-1 dark:bg-zinc-800">{gd('sumDirs', { n: summary.directories_missing })}</span>
                <span className="rounded-full bg-crece-mint/30 px-2 py-1">
                  {gd('sumDone', { done: summary.actionables_done, pending: summary.actionables_pending })}
                </span>
              </div>
            ) : null}
          </div>
          {sections.progress?.fixed_since_previous?.length ? (
            <p className="text-sm text-emerald-700 dark:text-emerald-300">
              {gd('fixed')}: {sections.progress.fixed_since_previous.map((f) => f.title).join(', ')}
            </p>
          ) : null}
          {warnings.length ? (
            <ul className="text-xs text-amber-700 dark:text-amber-300 list-disc pl-5">
              {warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          ) : null}
          <div className="text-xs text-crece-muted space-y-0.5">
            <p className="font-semibold">{gd('subjectsTitle')}</p>
            {TOPICS.map((k) => (
              <p key={k}>
                {gd(`topic_${k}`)}: <span className="font-medium text-crece-ink dark:text-zinc-100">{run.email_subjects?.[k]?.subject || '—'}</span>
                {run.email_subjects?.[k] ? ` · ${gd('pendingN', { n: run.email_subjects[k].pending })}` : ''}
              </p>
            ))}
            <p>
              {gd('topic_all')}: <span className="font-medium text-crece-ink dark:text-zinc-100">{run.email_subject || '—'}</span>
            </p>
          </div>
        </section>
      ) : null}

      {run && !running ? (
        <>
          <section className="crece-card p-4 sm:p-6 space-y-3">
            <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">1 · {gd('technical')}</h2>
            <p className="text-xs text-crece-muted">
              {siteUnreachable ? gd('noData') : gd('technicalHint')}
            </p>
            <TechnicalTable items={run.items?.technical} t={gd} onPatch={onPatch} noData={siteUnreachable} />
          </section>

          <section className="crece-card p-4 sm:p-6 space-y-3">
            <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">2 · {gd('ugc')}</h2>
            <p className="text-xs text-crece-muted">{gd('ugcHint')}</p>
            <UgcList ugc={sections.ugc} t={gd} />
          </section>

          <section className="crece-card p-4 sm:p-6 space-y-3">
            <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">3 · {gd('content')}</h2>
            <p className="text-xs text-crece-muted">
              {gd('contentHint')}
              {sections.content?.meta?.sitemap_urls_count != null
                ? ` ${gd('sitemapUrls', { n: sections.content.meta.sitemap_urls_count })}`
                : ''}
            </p>
            <ContentGapCards items={run.items?.content_gap} t={gd} onPatch={onPatch} />
          </section>

          <section className="crece-card p-4 sm:p-6 space-y-3">
            <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">4 · {gd('directories')}</h2>
            <p className="text-xs text-crece-muted">{gd('directoriesHint')}</p>
            <DirectoryCards items={run.items?.directory} t={gd} onPatch={onPatch} />
          </section>

          <section className="crece-card p-4 sm:p-6 space-y-3">
            <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">5 · {gd('competitors')}</h2>
            <p className="text-xs text-crece-muted">
              {gd('competitorsHint')}
              {Array.isArray(sections.competitors?.meta?.skipped_no_domain) && sections.competitors.meta.skipped_no_domain.length
                ? ` ${gd('competitorsSkipped', { names: sections.competitors.meta.skipped_no_domain.join(', ') })}`
                : ''}
            </p>
            <CompetitorCards items={run.items?.competitor} brand={sections.competitors?.brand} t={gd} onPatch={onPatch} />
          </section>

          <section className="crece-card p-4 sm:p-6 space-y-3">
            <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">{gd('email')}</h2>
            <p className="text-xs text-crece-muted">{gd('emailHint')}</p>
            {siteUnreachable ? (
              <p className="text-xs text-amber-800 dark:text-amber-200/90 bg-amber-500/15 rounded-lg px-3 py-2">
                {gd('skippedUnreachable', { status: sections.technical?.home_status || '—' })}
              </p>
            ) : null}
            <div className="flex flex-wrap gap-1 text-xs" role="tablist" aria-label={gd('topicLabel')}>
              {[...TOPICS, 'all'].map((k) => (
                <button
                  key={k}
                  type="button"
                  role="tab"
                  aria-selected={topic === k}
                  onClick={() => {
                    setTopic(k)
                    setPreview(null)
                  }}
                  className={`rounded-md px-2 py-1 ${topic === k ? 'bg-crece-mint text-zinc-950' : 'border border-gray-200 dark:border-white/10'}`}
                >
                  {gd(`topic_${k}`)}
                  {run.email_subjects?.[k] ? ` (${run.email_subjects[k].pending})` : ''}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={loadPreview}
                disabled={busy}
                className="rounded-xl border border-gray-200 px-3 py-2 text-sm font-semibold text-crece-ink disabled:opacity-40 dark:border-white/10 dark:text-zinc-100"
              >
                {gd('preview')}
              </button>
              <button
                type="button"
                onClick={() => send('me', true)}
                disabled={busy || siteUnreachable}
                className="rounded-xl border border-gray-200 px-3 py-2 text-sm font-semibold text-crece-ink disabled:opacity-40 dark:border-white/10 dark:text-zinc-100"
              >
                {gd('sendMe')}
              </button>
              <button
                type="button"
                onClick={() => send('owner', false)}
                disabled={busy || siteUnreachable || !ownerEmail}
                className="rounded-xl bg-crece-mint px-3 py-2 text-sm font-semibold text-zinc-950 disabled:opacity-40"
              >
                {gd('sendOwner')}
              </button>
              <input
                type="email"
                value={customTo}
                onChange={(e) => setCustomTo(e.target.value)}
                placeholder={gd('customToPh')}
                className="rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
              />
              <button
                type="button"
                onClick={() => customTo.includes('@') && send(customTo.trim(), true)}
                disabled={busy || siteUnreachable || !customTo.includes('@')}
                className="rounded-xl border border-gray-200 px-3 py-2 text-sm font-semibold text-crece-ink disabled:opacity-40 dark:border-white/10 dark:text-zinc-100"
              >
                {gd('sendCustom')}
              </button>
            </div>
            <label className="flex items-start gap-2 text-sm text-crece-ink dark:text-zinc-100">
              <input
                type="checkbox"
                checked={asTrial}
                onChange={(e) => {
                  setAsTrial(e.target.checked)
                  setPreview(null)
                }}
                className="mt-0.5"
              />
              <span>
                {gd('asTrial')}
                <span className="block text-xs text-crece-muted">{gd('asTrialHint')}</span>
              </span>
            </label>
            <p className="text-xs text-crece-muted">
              {run.email_test_sent_at ? `${gd('lastTest')}: ${fmtDate(run.email_test_sent_at, localeTag)} · ` : ''}
              {run.email_sent_at ? `${gd('lastSent')}: ${fmtDate(run.email_sent_at, localeTag)} → ${run.email_to || ''}` : gd('neverSent')}
            </p>
            {Array.isArray(run.email_log) && run.email_log.length ? (
              <ul className="text-xs text-crece-muted space-y-0.5">
                {[...run.email_log].reverse().slice(0, 12).map((e, i) => (
                  <li key={i}>
                    {fmtDate(e.sent_at, localeTag)} · {gd(`topic_${e.topic}`)} → {e.to}
                    {e.test ? ` · ${gd('testBadge')}` : ''}
                    {e.skipped === 'site_unreachable'
                      ? ` · ${gd('skippedUnreachable', { status: e.home_status || '—' })}`
                      : ` · “${e.subject}”`}
                  </li>
                ))}
              </ul>
            ) : null}
            {preview ? (
              <div className="space-y-2">
                <p className="text-sm">
                  <span className="text-crece-muted">{gd('subject')}:</span>{' '}
                  <span className="font-semibold text-crece-ink dark:text-zinc-100">{preview.subject}</span>
                </p>
                <div className="flex gap-1 text-xs">
                  <button
                    type="button"
                    onClick={() => setPreviewMode('html')}
                    className={`rounded-md px-2 py-1 ${previewMode === 'html' ? 'bg-crece-mint text-zinc-950' : 'border border-gray-200 dark:border-white/10'}`}
                  >
                    HTML
                  </button>
                  <button
                    type="button"
                    onClick={() => setPreviewMode('text')}
                    className={`rounded-md px-2 py-1 ${previewMode === 'text' ? 'bg-crece-mint text-zinc-950' : 'border border-gray-200 dark:border-white/10'}`}
                  >
                    {gd('plainText')}
                  </button>
                </div>
                {previewMode === 'html' ? (
                  <iframe
                    title="email-preview"
                    srcDoc={preview.html}
                    sandbox=""
                    className="w-full h-[720px] rounded-xl border border-gray-200 bg-white dark:border-white/10"
                  />
                ) : (
                  <pre className="whitespace-pre-wrap rounded-xl border border-gray-200 p-3 text-xs dark:border-white/10">{preview.text}</pre>
                )}
              </div>
            ) : null}
          </section>
        </>
      ) : null}

      {runs.length > 0 || stats?.series?.length ? (
        <section className="crece-card p-4 sm:p-6 space-y-3">
          <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">{gd('history')}</h2>
          {stats ? (
            <p className="text-xs text-crece-muted">
              {gd('statsLine', {
                runs: stats.runs ?? 0,
                emails: stats.emails_sent ?? 0,
                first: stats.visibility_first != null ? `${Math.round(stats.visibility_first)}%` : '—',
                last: stats.visibility_last != null ? `${Math.round(stats.visibility_last)}%` : '—',
              })}
            </p>
          ) : null}
          <StatsSeries stats={stats} t={gd} localeTag={localeTag} />
          <ul className="divide-y divide-gray-100 text-sm dark:divide-white/10">
            {runs.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <button type="button" onClick={() => openRun(r.id)} className="text-left underline text-crece-ink dark:text-zinc-100">
                  {fmtDate(r.created_at, localeTag)} · {r.status}
                  {r.email_sent_at ? ` · ${gd('sentBadge')}` : ''}
                </button>
                <button type="button" onClick={() => removeRun(r.id)} className="text-xs text-red-600" disabled={r.running}>
                  {gd('delete')}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  )
}

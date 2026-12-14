import { useCallback, useEffect, useMemo, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import { adminUgcMentionsClear, adminUgcMentionsGenerate, adminUgcMentionsList, adminUgcMentionsSetCommented, listBrands } from '../api'
import PlaybookTaskIcon from '../components/PlaybookTaskIcon.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

const POLL_MS = 3000
const CHANNELS = ['youtube', 'reddit', 'linkedin', 'instagram']
const JUNK_TITLE = /prove your humanity|committed to safety|just a moment|before you continue|captcha|unusual traffic|verify you are human|checking your browser|sorry, this post was removed|this post was removed|this video is unavailable|video unavailable/i
const BROKEN_LI_TITLE = /%[0-9A-Fa-f]{2}|activity[\s_-]?\d{8,}|urn:li:/i

function brandLabel(b) {
  return (b?.official_name || b?.display_name || b?.url || b?.id || '').replace(/^https?:\/\//, '')
}

function fmtRel(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  if (!Number.isFinite(v)) return '—'
  return v.toLocaleString(undefined, { maximumFractionDigits: 0 })
}

function fmtAgo(iso, localeTag) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  if (d.getTime() > Date.now() + 24 * 60 * 60 * 1000) return '—'
  const diffSec = Math.round((d.getTime() - Date.now()) / 1000)
  const abs = Math.abs(diffSec)
  const rtf = new Intl.RelativeTimeFormat(localeTag || 'es-AR', { numeric: 'auto' })
  if (abs < 60) return rtf.format(Math.round(diffSec), 'second')
  if (abs < 3600) return rtf.format(Math.round(diffSec / 60), 'minute')
  if (abs < 86400) return rtf.format(Math.round(diffSec / 3600), 'hour')
  if (abs < 86400 * 45) return rtf.format(Math.round(diffSec / 86400), 'day')
  if (abs < 86400 * 365) return rtf.format(Math.round(diffSec / (86400 * 30.44)), 'month')
  return rtf.format(Math.round(diffSec / (86400 * 365.25)), 'year')
}

function redditSlugTitle(url) {
  try {
    const path = new URL(url).pathname
    const m = path.match(/\/r\/[^/]+\/comments\/[a-z0-9]+\/([^/?#]+)/i)
    if (!m) return ''
    const slug = decodeURIComponent(m[1] || '')
      .replace(/[_-]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim()
    if (!slug || /^(reddit|comments)$/i.test(slug)) return ''
    return slug.charAt(0).toUpperCase() + slug.slice(1)
  } catch {
    return ''
  }
}

function decodeMaybe(raw) {
  const s = String(raw || '')
  try {
    return decodeURIComponent(s.replace(/\+/g, ' '))
  } catch {
    return s
  }
}

function linkedinSlugTitle(url) {
  try {
    const last = decodeMaybe(new URL(url).pathname.split('/').filter(Boolean).pop() || '')
    const m = last.match(/^[^_]+_(.+?)-activity-\d+/i) || last.match(/^(.+?)-activity-\d+/i)
    let slug = m ? m[1] : ''
    if (!slug && /\/pulse\//i.test(url) && !/activity/i.test(last)) slug = last
    slug = decodeMaybe(slug).replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').trim()
    slug = slug.replace(/\b(?:activity|ugcpost|urn:li)\b[\s\d:_-]*/gi, '').trim()
    if (!slug || slug.length < 6 || /^(linkedin|activity)(\.com)?$/i.test(slug)) return ''
    return slug.charAt(0).toUpperCase() + slug.slice(1)
  } catch {
    return ''
  }
}

function cleanTitle(raw) {
  return decodeMaybe(raw)
    .replace(/^(?:www\.)?(?:reddit|youtube|linkedin|instagram)(?:\.com)?\s*[-|:–—]\s*/i, '')
    .replace(/\bactivity[\s_-]?\d{8,}.*$/i, '')
    .replace(/#[\p{L}\p{N}_]+/gu, ' ')
    .replace(/\p{Extended_Pictographic}/gu, ' ')
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function isJunkTitle(text) {
  const t = cleanTitle(text)
  if (!t || /^(reddit|youtube|linkedin|instagram)(\.com)?$/i.test(t)) return true
  if (/^activity\s*\d+/i.test(t)) return true
  return JUNK_TITLE.test(t)
}

function displayTitle(row) {
  const cleaned = cleanTitle(row?.title)
  if (row?.channel === 'linkedin') {
    if (!cleaned || isJunkTitle(cleaned) || BROKEN_LI_TITLE.test(String(row?.title || ''))) {
      return linkedinSlugTitle(row.url) || cleaned || row.url
    }
    return cleaned
  }
  if (cleaned && !isJunkTitle(cleaned)) return cleaned
  if (row?.channel === 'reddit') return redditSlugTitle(row.url) || row.url
  return row?.url || ''
}

function sortRows(rows, sort) {
  const copy = [...rows]
  copy.sort((a, b) => {
    if (Boolean(a.commented) !== Boolean(b.commented)) {
      return a.commented ? 1 : -1
    }
    const posted = (row) => Date.parse(row.source_published_at || 0)
    if (sort === 'created_at') {
      return posted(b) - posted(a)
    }
    const rb = Number(b.relevance_score)
    const ra = Number(a.relevance_score)
    const nb = Number.isFinite(rb) ? rb : -Infinity
    const na = Number.isFinite(ra) ? ra : -Infinity
    if (nb !== na) return nb - na
    return posted(b) - posted(a)
  })
  return copy
}

async function copyText(text) {
  const value = String(text || '')
  if (!value) return false
  try {
    await navigator.clipboard.writeText(value)
    return true
  } catch {
    return false
  }
}

function SortHeader({ active, onClick, align = 'left', hint = '', children }) {
  return (
    <th className={`px-2 py-2 font-semibold ${align === 'right' ? 'text-right' : ''}`}>
      <button
        type="button"
        onClick={onClick}
        title={hint || undefined}
        className={`inline-flex items-center gap-1 uppercase tracking-wide ${
          active ? 'text-crece-ink dark:text-zinc-100' : 'text-crece-muted'
        } ${hint ? 'cursor-help' : ''}`}
      >
        {children}
        {active ? <span aria-hidden>↓</span> : null}
      </button>
    </th>
  )
}

function ChannelTable({ rows, t, sort, onSort, onToggle, copyingId, onCopy, localeTag }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <thead>
          <tr className="text-[11px] uppercase tracking-wide text-crece-muted">
            <th className="w-12 px-2 py-2 font-semibold">{t('colDone')}</th>
            <th className="px-2 py-2 font-semibold">{t('colPlace')}</th>
            <SortHeader
              active={sort === 'relevance'}
              onClick={() => onSort('relevance')}
              align="right"
              hint={t('colRelevanceHint')}
            >
              {t('colRelevance')}
            </SortHeader>
            <SortHeader active={sort === 'created_at'} onClick={() => onSort('created_at')}>
              {t('colCreated')}
            </SortHeader>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="align-top border-t border-gray-100 dark:border-white/10">
              <td className="px-2 py-3">
                <input
                  type="checkbox"
                  checked={Boolean(row.commented)}
                  onChange={() => onToggle(row)}
                  aria-label={t('colDone')}
                  className="h-4 w-4 accent-crece-mint"
                />
              </td>
              <td className="px-2 py-3">
                <details className="group">
                  <summary className="cursor-pointer list-none [&::-webkit-details-marker]:hidden">
                    <div className="flex items-start gap-2">
                      <span className="mt-0.5 text-crece-muted group-open:rotate-90 transition">▸</span>
                      <p
                        className={`min-w-0 font-semibold break-words ${
                          row.commented
                            ? 'text-crece-muted line-through decoration-2'
                            : 'text-crece-ink dark:text-zinc-100'
                        }`}
                      >
                        {displayTitle(row)}
                      </p>
                    </div>
                  </summary>
                  <div className="mt-3 space-y-3 pl-6">
                    {row.why_it_matters ? (
                      <p className="text-sm text-crece-ink dark:text-zinc-200">{row.why_it_matters}</p>
                    ) : null}
                    <a
                      href={row.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex rounded-xl border border-crece-mint px-3 py-2 text-xs font-semibold text-crece-ink dark:text-zinc-100"
                    >
                      {t('openContent')}
                    </a>
                    <div className="space-y-2">
                      {(row.suggested_comments || []).map((text, i) => (
                        <div
                          key={`${row.id}-${i}`}
                          className="rounded-lg border border-gray-200 bg-gray-50/80 p-3 dark:border-white/10 dark:bg-zinc-900/50"
                        >
                          <p className="text-sm text-crece-ink whitespace-pre-wrap dark:text-zinc-100">{text}</p>
                          <button
                            type="button"
                            onClick={() => onCopy(row.id, i, text)}
                            className="mt-2 text-xs font-semibold text-crece-mint-hover hover:underline"
                          >
                            {copyingId === `${row.id}-${i}` ? t('copied') : t('copy')}
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                </details>
              </td>
              <td className="px-2 py-3 text-right tabular-nums text-crece-muted">{fmtRel(row.relevance_score)}</td>
              <td className="px-2 py-3 text-crece-muted whitespace-nowrap">
                {fmtAgo(row.source_published_at, localeTag)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function AdminUgcMentions() {
  const { t, localeTag } = useI18n()
  const ugc = (k, vars) => t(`adminTesting.ugcMentions.${k}`, vars)
  useOutletContext()

  const [brands, setBrands] = useState([])
  const [brandId, setBrandId] = useState('')
  const [sort, setSort] = useState('relevance')
  const [items, setItems] = useState([])
  const [job, setJob] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [loadError, setLoadError] = useState('')
  const [copyingId, setCopyingId] = useState('')

  const running = Boolean(job?.running)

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

  const refresh = useCallback(
    async (id = brandId) => {
      if (!id) return
      const d = await adminUgcMentionsList({ brandId: id, sort: 'relevance' })
      setItems(Array.isArray(d?.items) ? d.items : [])
      setJob(d?.job || null)
    },
    [brandId],
  )

  useEffect(() => {
    if (!brandId) {
      setItems([])
      setJob(null)
      return
    }
    refresh(brandId).catch((e) => setError(e.message || ''))
  }, [brandId]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!running || !brandId) return undefined
    const timer = setInterval(() => {
      refresh(brandId).catch(() => {})
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [running, brandId, refresh])

  const byChannel = useMemo(() => {
    const grouped = { youtube: [], reddit: [], linkedin: [], instagram: [] }
    for (const row of items) {
      if (grouped[row.channel]) grouped[row.channel].push(row)
    }
    for (const channel of CHANNELS) {
      grouped[channel] = sortRows(grouped[channel], sort)
    }
    return grouped
  }, [items, sort])

  const generate = async () => {
    if (!brandId) return
    setBusy(true)
    setError('')
    try {
      const d = await adminUgcMentionsGenerate({ brandId })
      setItems(Array.isArray(d?.items) ? d.items : [])
      setJob(d?.job || null)
    } catch (e) {
      setError(e.message || ugc('error'))
    } finally {
      setBusy(false)
    }
  }

  const clearAll = async () => {
    if (!brandId || running || busy) return
    if (!window.confirm(ugc('clearConfirm'))) return
    setBusy(true)
    setError('')
    try {
      const d = await adminUgcMentionsClear({ brandId })
      setItems(Array.isArray(d?.items) ? d.items : [])
      setJob(d?.job || null)
    } catch (e) {
      setError(e.message || ugc('error'))
    } finally {
      setBusy(false)
    }
  }

  const onToggle = async (row) => {
    try {
      const updated = await adminUgcMentionsSetCommented({
        brandId,
        itemId: row.id,
        commented: !row.commented,
      })
      setItems((prev) => prev.map((item) => (item.id === row.id ? { ...item, ...updated } : item)))
    } catch (e) {
      setError(e.message || '')
    }
  }

  const onCopy = async (rowId, idx, text) => {
    const ok = await copyText(text)
    if (ok) {
      setCopyingId(`${rowId}-${idx}`)
      setTimeout(() => setCopyingId(''), 1200)
    }
  }

  return (
    <div className="space-y-5">
      <section className="crece-card p-4 sm:p-6 space-y-4">
        <label className="block text-sm font-medium text-crece-ink dark:text-zinc-100 space-y-1 max-w-md">
          <span>{ugc('brand')}</span>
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
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={generate}
            disabled={busy || running || !brandId}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
          >
            {running || busy ? ugc('generating') : ugc('generate')}
          </button>
          <button
            type="button"
            onClick={clearAll}
            disabled={busy || running || !brandId || items.length === 0}
            className="rounded-xl border border-gray-200 px-4 py-2.5 text-sm font-semibold text-crece-ink disabled:opacity-40 dark:border-white/10 dark:text-zinc-100"
          >
            {ugc('clear')}
          </button>
        </div>
        {loadError ? <p className="text-sm text-red-600">{loadError}</p> : null}
        {error ? <p className="text-sm text-red-600">{error}</p> : null}
        {job?.error_message ? <p className="text-sm text-red-600">{job.error_message}</p> : null}
      </section>

      {CHANNELS.filter((channel) => byChannel[channel].length > 0).map((channel) => (
        <section key={channel} className="crece-card p-4 sm:p-6 space-y-3">
          <h2 className="flex items-center gap-2 text-base font-semibold text-crece-ink dark:text-zinc-100">
            <PlaybookTaskIcon variant={channel} colored />
            {ugc(channel)}
          </h2>
          <ChannelTable
            rows={byChannel[channel]}
            t={ugc}
            sort={sort}
            onSort={setSort}
            onToggle={onToggle}
            copyingId={copyingId}
            onCopy={onCopy}
            localeTag={localeTag}
          />
        </section>
      ))}
    </div>
  )
}

import { useEffect, useId, useState } from 'react'
import { adminActiveBrandVisibility } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'

function formatPct(value) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  const n = Number(value)
  return Number.isInteger(n) ? String(n) : n.toFixed(1)
}

function Sparkline({ points }) {
  const fillId = useId().replace(/:/g, '')
  const strokeId = `${fillId}-stroke`
  const vals = (points || [])
    .map((p) => Math.min(100, Math.max(0, Number(p?.visibility_pct))))
    .filter((n) => Number.isFinite(n))
  const w = 160
  const h = 56
  const ml = 2
  const mr = 2
  const mt = 6
  const mb = 4
  const plotW = w - ml - mr
  const plotH = h - mt - mb

  if (!vals.length) {
    return <div className="h-14 w-full" />
  }

  const coords = vals.map((v, i) => {
    const x = ml + (vals.length === 1 ? plotW / 2 : (i / (vals.length - 1)) * plotW)
    const y = mt + plotH * (1 - v / 100)
    return { x, y }
  })
  const linePts = coords.map(({ x, y }) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const yBottom = mt + plotH
  const last = coords[coords.length - 1]
  const areaPath = `M ${ml},${yBottom} L ${coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' L ')} L ${last.x.toFixed(1)},${yBottom} Z`

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-14 w-full" preserveAspectRatio="none" aria-hidden>
      <defs>
        <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#2AFEB7" stopOpacity="0.38" />
          <stop offset="100%" stopColor="#2AFEB7" stopOpacity="0.02" />
        </linearGradient>
        <linearGradient id={strokeId} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor="#12d19a" />
          <stop offset="100%" stopColor="#2AFEB7" />
        </linearGradient>
      </defs>
      <line x1={ml} y1={mt} x2={w - mr} y2={mt} stroke="currentColor" strokeOpacity="0.08" strokeWidth="1" />
      <line x1={ml} y1={mt + plotH / 2} x2={w - mr} y2={mt + plotH / 2} stroke="currentColor" strokeOpacity="0.08" strokeWidth="1" />
      <line x1={ml} y1={yBottom} x2={w - mr} y2={yBottom} stroke="currentColor" strokeOpacity="0.12" strokeWidth="1" />
      {vals.length > 1 ? <path d={areaPath} fill={`url(#${fillId})`} /> : null}
      {vals.length > 1 ? (
        <polyline
          fill="none"
          stroke={`url(#${strokeId})`}
          strokeWidth="2.2"
          strokeLinejoin="round"
          strokeLinecap="round"
          points={linePts}
        />
      ) : null}
      {coords.map((c, i) => (
        <circle key={i} cx={c.x} cy={c.y} r={i === coords.length - 1 ? 3.2 : 2.2} fill="#12d19a" />
      ))}
    </svg>
  )
}

function BrandCard({ row, t, localeTag }) {
  const delta = row.delta_pp
  const up = delta != null && delta > 0
  const down = delta != null && delta < 0
  const lastScan = row.last_scan_at
    ? new Date(row.last_scan_at).toLocaleDateString(localeTag, { day: 'numeric', month: 'short' })
    : null

  return (
    <article className="aspect-square rounded-2xl border border-black/8 bg-white p-3.5 shadow-sm dark:border-white/10 dark:bg-zinc-900 flex flex-col min-h-0">
      <div className="min-w-0">
        <h3 className="truncate text-[13px] font-semibold text-crece-ink dark:text-zinc-100" title={row.name}>
          {row.name}
        </h3>
        <p className="truncate text-[11px] text-crece-muted" title={row.host}>
          {row.host}
        </p>
        {row.owner_email ? (
          <p className="truncate text-[10px] text-crece-muted/80" title={row.owner_email}>
            {row.owner_email}
          </p>
        ) : null}
      </div>

      <div className="mt-2 flex items-end justify-between gap-2">
        <p className="text-[34px] leading-none font-extrabold tabular-nums tracking-tight text-crece-ink dark:text-zinc-50">
          {formatPct(row.visibility_pct)}
          {row.visibility_pct != null ? <span className="text-[16px] font-bold text-crece-muted">%</span> : null}
        </p>
        {delta != null ? (
          <p
            className={`mb-0.5 text-[12px] font-semibold tabular-nums ${
              up ? 'text-emerald-600 dark:text-emerald-400' : down ? 'text-rose-600 dark:text-rose-400' : 'text-crece-muted'
            }`}
          >
            {up ? '+' : ''}
            {formatPct(delta)}
          </p>
        ) : (
          <p className="mb-0.5 text-[11px] text-crece-muted">{t('adminTesting.visibilityEvoNoDelta')}</p>
        )}
      </div>

      <div className="mt-2 rounded-lg bg-gradient-to-b from-crece-mint-soft/50 to-transparent px-1 pt-1 dark:from-emerald-950/40">
        <Sparkline points={row.history} />
      </div>

      <dl className="mt-auto grid grid-cols-3 gap-x-2 gap-y-1 pt-2 text-[11px] leading-snug">
        <div>
          <dt className="text-crece-muted">{t('adminTesting.visibilityEvoPrompts')}</dt>
          <dd className="font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
            {row.prompt_count != null ? row.prompt_count : '—'}
          </dd>
        </div>
        <div>
          <dt className="text-crece-muted">{t('adminTesting.visibilityEvoMentions')}</dt>
          <dd className="font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
            {row.mentioned_prompts != null && row.total_prompts != null
              ? `${row.mentioned_prompts}/${row.total_prompts}`
              : '—'}
          </dd>
        </div>
        <div>
          <dt className="text-crece-muted">{t('adminTesting.visibilityEvoLastScan')}</dt>
          <dd className="font-semibold text-crece-ink dark:text-zinc-100">{lastScan || '—'}</dd>
        </div>
      </dl>
    </article>
  )
}

const HIDDEN_STORAGE_KEY = 'cr_admin_clients_hidden_v1'

function readHiddenIds() {
  try {
    const raw = localStorage.getItem(HIDDEN_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return new Set(Array.isArray(parsed) ? parsed.map(String) : [])
  } catch {
    return new Set()
  }
}

function writeHiddenIds(ids) {
  try {
    localStorage.setItem(HIDDEN_STORAGE_KEY, JSON.stringify([...ids]))
  } catch {
    /* ignore quota / private mode */
  }
}

export default function AdminActiveBrandVisibility() {
  const { t, localeTag } = useI18n()
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [hiddenIds, setHiddenIds] = useState(() => readHiddenIds())
  const [query, setQuery] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    adminActiveBrandVisibility()
      .then((data) => {
        if (cancelled) return
        setRows(Array.isArray(data?.brands) ? data.brands : [])
      })
      .catch((e) => {
        if (!cancelled) setError(e.message || t('adminTesting.visibilityEvoError'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [t])

  const setHidden = (next) => {
    setHiddenIds(next)
    writeHiddenIds(next)
  }

  const toggleBrand = (id) => {
    const sid = String(id)
    const next = new Set(hiddenIds)
    if (next.has(sid)) next.delete(sid)
    else next.add(sid)
    setHidden(next)
  }

  const visibleRows = rows.filter((row) => !hiddenIds.has(String(row.brand_id)))
  const needle = query.trim().toLowerCase()
  const tableRows = needle
    ? rows.filter((row) => {
        const hay = `${row.name || ''} ${row.host || ''} ${row.owner_email || ''} ${row.url || ''}`.toLowerCase()
        return hay.includes(needle)
      })
    : rows
  const visibleInTable = tableRows.filter((row) => !hiddenIds.has(String(row.brand_id))).length
  const allVisible = tableRows.length > 0 && visibleInTable === tableRows.length
  const someVisible = visibleInTable > 0

  const toggleAllInTable = () => {
    const next = new Set(hiddenIds)
    if (allVisible) {
      for (const row of tableRows) next.add(String(row.brand_id))
    } else {
      for (const row of tableRows) next.delete(String(row.brand_id))
    }
    setHidden(next)
  }

  return (
    <section className="space-y-4">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          {t('adminTesting.visibilityEvoTitle')}
        </h2>
        <p className="text-sm text-crece-muted leading-relaxed">{t('adminTesting.visibilityEvoIntro')}</p>
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}

      {loading ? (
        <p className="text-sm text-crece-muted">{t('adminTesting.visibilityEvoLoading')}</p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-crece-muted">{t('adminTesting.visibilityEvoEmpty')}</p>
      ) : (
        <>
          <div className="crece-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-black/5 px-3 py-2.5 dark:border-white/10 sm:px-4">
              <label className="inline-flex items-center gap-2 text-sm font-medium text-crece-ink dark:text-zinc-100 cursor-pointer">
                <input
                  type="checkbox"
                  className="h-4 w-4 rounded border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-zinc-500"
                  checked={allVisible}
                  ref={(el) => {
                    if (el) el.indeterminate = someVisible && !allVisible
                  }}
                  onChange={toggleAllInTable}
                />
                {t('adminTesting.visibilityEvoShowAll')}
              </label>
              <div className="flex min-w-0 flex-1 items-center justify-end gap-3 sm:max-w-sm">
                <input
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={t('adminTesting.visibilityEvoSearch')}
                  className="w-full rounded-lg border border-black/10 bg-white px-2.5 py-1.5 text-sm text-crece-ink placeholder:text-crece-muted/70 focus:outline-none focus:ring-2 focus:ring-crece-mint/50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
                />
                <span className="shrink-0 text-xs text-crece-muted tabular-nums">
                  {t('adminTesting.visibilityEvoFilterCount', { n: visibleRows.length, total: rows.length })}
                </span>
              </div>
            </div>
            <div className="max-h-[min(22rem,45vh)] overflow-auto">
              <table className="w-full min-w-[36rem] text-left text-[13px]">
                <thead className="sticky top-0 bg-white text-[11px] font-semibold uppercase tracking-wide text-crece-muted dark:bg-zinc-900">
                  <tr>
                    <th className="w-10 px-3 py-2 sm:px-4">{t('adminTesting.visibilityEvoShow')}</th>
                    <th className="px-2 py-2">{t('adminTesting.visibilityEvoColBrand')}</th>
                    <th className="px-2 py-2">{t('adminTesting.visibilityEvoColOwner')}</th>
                    <th className="px-2 py-2 text-right tabular-nums">{t('adminTesting.visibilityEvoColVis')}</th>
                    <th className="px-3 py-2 text-right tabular-nums sm:px-4">{t('adminTesting.visibilityEvoPrompts')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-black/5 dark:divide-white/10">
                  {tableRows.map((row) => {
                    const id = String(row.brand_id)
                    const shown = !hiddenIds.has(id)
                    return (
                      <tr key={id} className={shown ? '' : 'opacity-50'}>
                        <td className="px-3 py-2 sm:px-4">
                          <input
                            type="checkbox"
                            className="h-4 w-4 rounded border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-zinc-500"
                            checked={shown}
                            onChange={() => toggleBrand(id)}
                            aria-label={row.name}
                          />
                        </td>
                        <td className="px-2 py-2">
                          <p className="font-medium text-crece-ink dark:text-zinc-100 truncate max-w-[16rem]">{row.name}</p>
                          <p className="text-[11px] text-crece-muted truncate max-w-[16rem]">{row.host}</p>
                        </td>
                        <td className="px-2 py-2 text-crece-muted truncate max-w-[14rem]">{row.owner_email || '—'}</td>
                        <td className="px-2 py-2 text-right font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
                          {row.visibility_pct != null ? `${formatPct(row.visibility_pct)}%` : '—'}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums sm:px-4">{row.prompt_count ?? '—'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {visibleRows.length === 0 ? (
            <p className="text-sm text-crece-muted">{t('adminTesting.visibilityEvoNoneSelected')}</p>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {visibleRows.map((row) => (
                <BrandCard key={row.brand_id} row={row} t={t} localeTag={localeTag} />
              ))}
            </div>
          )}
        </>
      )}
    </section>
  )
}

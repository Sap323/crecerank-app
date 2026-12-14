import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { getDomainRelevanceHistory } from '../api'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'
import { UrlCategoryBadge } from './SourceUrlCategoryBadge.jsx'
import { svgPointTooltipStyle } from '../utils/chartTooltip.js'
import { domainMetricTrend, metricValue } from '../utils/domainRelevanceTrend.js'
import { useI18n } from '../i18n/I18nContext.jsx'

export const DOMAIN_REL_SERIES_COLORS = ['#0f766e', '#2563eb', '#d97706', '#db2777', '#7c3aed', '#0891b2', '#65a30d']
const PLOT_H = 220

function formatDateDdMm(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return '—'
    return `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}`
  } catch {
    return '—'
  }
}

function formatDateShort(iso, localeTag) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleDateString(localeTag, { day: '2-digit', month: 'short' })
  } catch {
    return formatDateDdMm(iso)
  }
}

function niceMax(raw) {
  const v = Number(raw) || 0
  if (v <= 0) return 1
  if (v <= 5) return 5
  if (v <= 10) return 10
  if (v <= 20) return 20
  if (v <= 50) return 50
  if (v <= 100) return 100
  const exp = 10 ** Math.floor(Math.log10(v))
  return Math.ceil(v / exp) * exp
}

function formatMetricCell(row, metric, localeTag) {
  if (!row) return '—'
  if (metric === 'urls') return String(row.url_count ?? 0)
  if (metric === 'citations') return String(row.citations ?? 0)
  const n = Number(row.domain_relevance_pct || 0)
  return `${n.toLocaleString(localeTag, { maximumFractionDigits: 1 })}%`
}

export function TrendArrow({ dir, t }) {
  if (dir === 'up') {
    return (
      <span className="inline-flex text-emerald-600 dark:text-emerald-400" title={t('fuentes.trendsUp')} aria-label={t('fuentes.trendsUp')}>
        <svg viewBox="0 0 12 12" className="h-3.5 w-3.5" fill="currentColor" aria-hidden>
          <path d="M6 2.2 10.5 9H1.5L6 2.2Z" />
        </svg>
      </span>
    )
  }
  if (dir === 'down') {
    return (
      <span className="inline-flex text-rose-600 dark:text-rose-400" title={t('fuentes.trendsDown')} aria-label={t('fuentes.trendsDown')}>
        <svg viewBox="0 0 12 12" className="h-3.5 w-3.5" fill="currentColor" aria-hidden>
          <path d="M6 9.8 1.5 3h9L6 9.8Z" />
        </svg>
      </span>
    )
  }
  return null
}

function DomainHistoryChart({ scans, domains, domainColors, metric, t, localeTag }) {
  const shellRef = useRef(null)
  const [size, setSize] = useState({ w: 0, h: PLOT_H })
  const [hover, setHover] = useState(null)
  const uid = useId().replace(/:/g, '')

  useLayoutEffect(() => {
    const el = shellRef.current
    if (!el) return undefined
    const measure = () => {
      const { width, height } = el.getBoundingClientRect()
      if (width > 40 && height > 40) setSize({ w: Math.round(width), h: Math.round(height) })
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [scans.length, domains.length, metric])

  const vbW = size.w > 0 ? size.w : 520
  const vbH = size.h > 0 ? size.h : PLOT_H
  const ml = 36
  const mr = 12
  const mt = 10
  const mb = 26
  const plotW = Math.max(40, vbW - ml - mr)
  const plotH = Math.max(24, vbH - mt - mb)
  const n = scans.length

  const series = useMemo(() => {
    return domains.map((domain) => {
      const values = scans.map((scan) => metricValue(scan?.domains?.[domain], metric))
      return { domain, color: domainColors[domain] || DOMAIN_REL_SERIES_COLORS[0], values }
    })
  }, [domains, domainColors, scans, metric])

  const yMax = metric === 'relevance' ? 100 : niceMax(Math.max(0, ...series.flatMap((s) => s.values)))
  const yTicks =
    metric === 'relevance' ? [100, 75, 50, 25, 0] : [yMax, Math.round(yMax * 0.5), 0].filter((v, i, a) => a.indexOf(v) === i)

  const xOf = (i) => ml + (n <= 1 ? plotW / 2 : (i / (n - 1)) * plotW)
  const yOf = (v) => mt + plotH * (1 - Math.min(1, Math.max(0, Number(v) || 0) / yMax))

  const onMove = (evt) => {
    const svg = evt.currentTarget
    const rect = svg.getBoundingClientRect()
    if (!rect.width) return
    const x = ((evt.clientX - rect.left) / rect.width) * vbW
    let best = 0
    let bestDist = Infinity
    for (let i = 0; i < n; i++) {
      const d = Math.abs(xOf(i) - x)
      if (d < bestDist) {
        bestDist = d
        best = i
      }
    }
    setHover(best)
  }

  if (!n || !domains.length) {
    return (
      <div className="rounded-xl border border-black/[0.04] bg-white px-3 py-8 text-center text-sm text-crece-muted dark:border-white/10 dark:bg-zinc-900">
        {t('adminTesting.domainRelChartEmpty')}
      </div>
    )
  }
  const hoverScan = hover != null ? scans[hover] : null

  return (
    <div className="rounded-xl border border-black/[0.04] bg-gradient-to-b from-crece-mint-soft/35 to-white p-2.5 dark:from-emerald-950/30 dark:to-zinc-900 dark:border-white/10">
      <div ref={shellRef} className="relative w-full" style={{ height: PLOT_H }}>
        <svg
          viewBox={`0 0 ${vbW} ${vbH}`}
          className="h-full w-full"
          preserveAspectRatio="xMidYMid meet"
          onMouseMove={onMove}
          onMouseLeave={() => setHover(null)}
          role="img"
          aria-label={t('adminTesting.domainRelChartAria')}
        >
          {yTicks.map((tick) => {
            const y = yOf(tick)
            return (
              <g key={`y-${tick}`}>
                <line x1={ml} x2={ml + plotW} y1={y} y2={y} stroke="currentColor" className="text-black/10 dark:text-white/10" />
                <text x={ml - 6} y={y + 3} textAnchor="end" className="fill-crece-muted" style={{ fontSize: 10 }}>
                  {metric === 'relevance' ? `${tick}` : tick}
                </text>
              </g>
            )
          })}
          {scans.map((scan, i) => (
            <text
              key={scan.scan_id || i}
              x={xOf(i)}
              y={mt + plotH + 16}
              textAnchor="middle"
              className="fill-crece-muted"
              style={{ fontSize: 10 }}
            >
              {formatDateDdMm(scan.finished_at || scan.started_at)}
            </text>
          ))}
          {hover != null ? (
            <line
              x1={xOf(hover)}
              x2={xOf(hover)}
              y1={mt}
              y2={mt + plotH}
              stroke="currentColor"
              className="text-crece-mint"
              strokeDasharray="3 3"
            />
          ) : null}
          {series.map((s) => {
            const pts = s.values.map((v, i) => `${xOf(i)},${yOf(v)}`).join(' ')
            return (
              <g key={s.domain}>
                <polyline
                  fill="none"
                  stroke={s.color}
                  strokeWidth="2.2"
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  points={pts}
                />
                {s.values.map((v, i) => (
                  <circle
                    key={`${s.domain}-${i}`}
                    cx={xOf(i)}
                    cy={yOf(v)}
                    r={hover === i ? 4.5 : 3.2}
                    fill={s.color}
                    stroke="#fff"
                    strokeWidth="1"
                  />
                ))}
              </g>
            )
          })}
        </svg>
        {hoverScan && hover != null ? (
          <div
            className="pointer-events-none absolute z-10 min-w-[160px] max-w-[240px] rounded-lg bg-white/95 px-2.5 py-2 text-xs shadow-lg ring-1 ring-black/10 dark:bg-zinc-800/95 dark:ring-white/15"
            style={svgPointTooltipStyle(xOf(hover), yOf(series[0]?.values[hover] || 0), vbW, vbH, 12)}
          >
            <p className="mb-1 font-semibold text-crece-ink dark:text-zinc-100">
              {formatDateShort(hoverScan.finished_at || hoverScan.started_at, localeTag)}
            </p>
            <ul className="space-y-0.5">
              {series.map((s) => (
                <li key={s.domain} className="flex items-start justify-between gap-2 tabular-nums">
                  <span className="min-w-0 truncate" style={{ color: s.color }}>
                    {s.domain}
                  </span>
                  <span className="shrink-0 text-crece-ink dark:text-zinc-100">
                    {formatMetricCell(hoverScan.domains?.[s.domain], metric, localeTag)}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
      <p className="sr-only" id={`domain-rel-chart-${uid}`}>
        {t('adminTesting.domainRelChartAria')}
      </p>
    </div>
  )
}

export function DomainRelevanceHistoryView({ data, metric, onMetricChange, hiddenDomains, onToggleDomain }) {
  const { t, localeTag } = useI18n()
  const topDomains = data?.top_domains || []
  const scans = data?.scans || []
  const domainColors = useMemo(() => {
    const map = {}
    topDomains.forEach((domain, i) => {
      map[domain] = DOMAIN_REL_SERIES_COLORS[i % DOMAIN_REL_SERIES_COLORS.length]
    })
    return map
  }, [topDomains])
  const visibleDomains = topDomains.filter((d) => !hiddenDomains.has(d))

  if (!scans.length) {
    return <p className="text-sm text-crece-muted">{t('adminTesting.domainRelNoScans')}</p>
  }

  return (
    <div className="space-y-3">
      <p className="text-xs text-crece-muted">
        {t('adminTesting.domainRelScansRead', { n: data.scans_read })}
        {data.scans_skipped_error ? ` · ${t('adminTesting.domainRelSkipped', { n: data.scans_skipped_error })}` : ''}
      </p>
      <div className="flex flex-wrap gap-2">
        {[
          ['citations', 'adminTesting.domainRelMetricCitations'],
          ['urls', 'adminTesting.domainRelMetricUrls'],
          ['relevance', 'adminTesting.domainRelMetricRelevance'],
        ].map(([id, key]) => (
          <button
            key={id}
            type="button"
            onClick={() => onMetricChange(id)}
            className={`rounded-full border px-3 py-1 text-xs font-semibold ${
              metric === id
                ? 'border-crece-mint bg-crece-mint/20 text-crece-ink dark:text-zinc-100'
                : 'border-gray-200 text-crece-muted dark:border-white/15'
            }`}
          >
            {t(key)}
          </button>
        ))}
      </div>
      <p className="text-xs text-crece-muted">{t('adminTesting.domainRelToggleHint')}</p>
      <DomainHistoryChart
        scans={scans}
        domains={visibleDomains}
        domainColors={domainColors}
        metric={metric}
        t={t}
        localeTag={localeTag}
      />
      <ul className="flex flex-wrap gap-2">
        {topDomains.map((domain) => {
          const hidden = hiddenDomains.has(domain)
          return (
            <li key={domain}>
              <button
                type="button"
                onClick={() => onToggleDomain(domain)}
                aria-pressed={!hidden}
                title={t('adminTesting.domainRelToggleHint')}
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${
                  hidden
                    ? 'border-gray-200 text-crece-muted opacity-50 line-through dark:border-white/10'
                    : 'border-gray-200 text-crece-ink dark:border-white/15 dark:text-zinc-100'
                }`}
              >
                <span className="h-2.5 w-2.5 rounded-full" style={{ background: domainColors[domain] }} />
                <FaviconWithFallbacks
                  hostOrUrl={domain}
                  size={14}
                  className="inline-flex h-3.5 w-3.5 overflow-hidden rounded-sm"
                  imgClassName="h-3.5 w-3.5 object-contain"
                  fallback={<span>{domain[0]}</span>}
                />
                {domain}
              </button>
            </li>
          )
        })}
      </ul>
      <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10">
        <table className="min-w-full text-sm">
          <thead className="bg-black/[0.03] dark:bg-white/[0.04] text-xs uppercase tracking-wide text-crece-muted">
            <tr>
              <th className="sticky left-0 bg-inherit px-3 py-2 text-left font-semibold">{t('adminTesting.domainRelTableDomain')}</th>
              {scans.map((scan) => (
                <th key={scan.scan_id} className="px-3 py-2 text-right font-semibold tabular-nums">
                  {formatDateDdMm(scan.finished_at || scan.started_at)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {topDomains.map((domain) => {
              const cat = scans.map((s) => s.domains?.[domain]?.url_category).find(Boolean)
              const hidden = hiddenDomains.has(domain)
              const trend = domainMetricTrend(scans, domain, metric)
              return (
                <tr
                  key={domain}
                  className={`border-t border-black/5 dark:border-white/10 ${hidden ? 'opacity-45' : ''}`}
                >
                  <th className="sticky left-0 bg-white px-3 py-2 text-left font-medium dark:bg-zinc-900">
                    <button
                      type="button"
                      onClick={() => onToggleDomain(domain)}
                      aria-pressed={!hidden}
                      title={t('adminTesting.domainRelToggleHint')}
                      className="inline-flex items-center gap-2 text-left"
                    >
                      <span className="h-2 w-2 rounded-full" style={{ background: domainColors[domain] }} />
                      <span className={hidden ? 'line-through' : ''}>{domain}</span>
                      <TrendArrow dir={trend} t={t} />
                      {cat ? <UrlCategoryBadge cat={cat} short /> : null}
                    </button>
                  </th>
                  {scans.map((scan) => (
                    <td key={scan.scan_id} className="px-3 py-2 text-right tabular-nums text-crece-ink dark:text-zinc-100">
                      {formatMetricCell(scan.domains?.[domain], metric, localeTag)}
                    </td>
                  ))}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-crece-muted">{t('adminTesting.domainRelHint')}</p>
    </div>
  )
}

export function DomainRelevanceHistoryEmbed({ open, viewProviders = [] }) {
  const { t } = useI18n()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [data, setData] = useState(null)
  const [metric, setMetric] = useState('citations')
  const [hiddenDomains, setHiddenDomains] = useState(() => new Set())
  const providersKey = (Array.isArray(viewProviders) ? viewProviders : []).join(',')

  useEffect(() => {
    if (!open) return undefined
    let cancelled = false
    setLoading(true)
    setError('')
    getDomainRelevanceHistory({
      maxScans: 10,
      viewProviders: providersKey ? providersKey.split(',') : [],
    })
      .then((payload) => {
        if (cancelled) return
        setData(payload)
        setHiddenDomains(new Set())
      })
      .catch((e) => {
        if (cancelled) return
        setData(null)
        setError(e.message || t('adminTesting.domainRelError'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open, providersKey, t])

  const topDomains = data?.top_domains || []
  const toggleDomain = (domain) => {
    setHiddenDomains((prev) => {
      const next = new Set(prev)
      if (next.has(domain)) next.delete(domain)
      else {
        if (topDomains.filter((d) => !next.has(d)).length <= 1) return prev
        next.add(domain)
      }
      return next
    })
  }

  if (!open) return null

  return (
    <div className="mt-4 space-y-3 rounded-xl border border-zinc-200/80 bg-white/70 p-3 dark:border-white/10 dark:bg-zinc-900/40 sm:p-4">
      {loading ? <p className="text-sm text-crece-muted">{t('fuentes.trendsLoading')}</p> : null}
      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}
      {!loading && data ? (
        <DomainRelevanceHistoryView
          data={data}
          metric={metric}
          onMetricChange={setMetric}
          hiddenDomains={hiddenDomains}
          onToggleDomain={toggleDomain}
        />
      ) : null}
    </div>
  )
}

import { useCallback, useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useInViewOnce } from '../hooks/useInViewOnce.js'
import { svgPointTooltipStyle } from '../utils/chartTooltip.js'
import { useI18n } from '../i18n/I18nContext.jsx'

const PLOT_HEIGHT_PX = 168

function formatAxisDate(iso, localeTag) {
  if (!iso) return '—'
  try {
    const d = new Date(`${iso}T12:00:00`)
    if (Number.isNaN(d.getTime())) return '—'
    return d.toLocaleDateString(localeTag, { day: '2-digit', month: '2-digit' })
  } catch {
    return '—'
  }
}

function formatTooltipDate(iso, localeTag) {
  if (!iso) return '—'
  try {
    const d = new Date(`${iso}T12:00:00`)
    if (Number.isNaN(d.getTime())) return '—'
    return d.toLocaleDateString(localeTag, { day: '2-digit', month: 'short', year: 'numeric' })
  } catch {
    return '—'
  }
}

/** Gráfica de sesiones IA diarias — estilo mint del dashboard. */
export default function Ga4TrafficChart({ timeseries, localeTag }) {
  const { t } = useI18n()
  const [inViewRef, lineShown, lineReduced] = useInViewOnce({ threshold: 0.08, rootMargin: '0px 0px -3% 0px' })
  const shellRef = useRef(null)
  const [chartPx, setChartPx] = useState({ w: 0, h: PLOT_HEIGHT_PX })
  const uid = useId().replace(/:/g, '')
  const fillId = `ga4Fill-${uid}`
  const strokeId = `ga4Stroke-${uid}`
  const [hover, setHover] = useState(null)

  const points = useMemo(() => {
    const rows = Array.isArray(timeseries) ? timeseries : []
    return rows
      .filter((r) => r?.date)
      .map((r) => ({
        date: r.date,
        ai: Math.max(0, Number(r.ai_sessions) || 0),
      }))
  }, [timeseries])

  const shellMergeRef = useCallback(
    (node) => {
      shellRef.current = node
      inViewRef.current = node
    },
    [inViewRef],
  )

  useLayoutEffect(() => {
    const el = shellRef.current
    if (!el) return undefined
    const measure = () => {
      const { width, height } = el.getBoundingClientRect()
      if (width > 48 && height > 48) {
        setChartPx({ w: Math.round(width), h: Math.round(height) })
      }
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [points.length])

  if (points.length === 0) {
    return (
      <div className="rounded-xl border border-black/[0.04] bg-gradient-to-b from-crece-mint-soft/25 to-white px-4 py-8 text-center text-sm text-crece-muted dark:from-emerald-950/20 dark:to-zinc-900 dark:border-white/10 dark:text-zinc-400">
        {t('dashboard.ga4ChartEmpty')}
      </div>
    )
  }

  const vbW = chartPx.w > 0 ? chartPx.w : 520
  const vbH = chartPx.h > 0 ? chartPx.h : PLOT_HEIGHT_PX
  const ml = 36
  const mr = 12
  const mt = 10
  const mb = 26
  const plotW = Math.max(40, vbW - ml - mr)
  const plotH = Math.max(24, vbH - mt - mb)
  const n = points.length
  const maxVal = Math.max(1, ...points.map((p) => p.ai))

  const coords = points.map((p, i) => {
    const x = ml + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW)
    const yAi = mt + plotH * (1 - p.ai / maxVal)
    return { x, yAi, ...p }
  })

  const aiLine = coords.map(({ x, yAi }) => `${x},${yAi}`).join(' ')
  const yBottom = mt + plotH
  const aiArea = `M ${ml},${yBottom} L ${coords.map((c) => `${c.x},${c.yAi}`).join(' L ')} L ${ml + plotW},${yBottom} Z`

  const yTicks = [...new Set([1, 0.75, 0.5, 0.25, 0].map((f) => Math.round(maxVal * f)))]
  const drawn = lineShown || lineReduced
  const labelStep = n <= 10 ? 1 : n <= 20 ? 2 : n <= 45 ? 4 : Math.ceil(n / 10)

  return (
    <div className="rounded-xl bg-gradient-to-b from-crece-mint-soft/40 to-white p-2.5 sm:p-3 flex flex-col border border-black/[0.04] dark:from-emerald-950/35 dark:to-zinc-900 dark:border-white/10 overflow-visible">
      <p className="mb-1 shrink-0 text-center text-[10px] leading-snug text-crece-muted">
        {t('dashboard.ga4ChartLegendAi')}
      </p>
      <div
        ref={shellMergeRef}
        style={{ height: PLOT_HEIGHT_PX }}
        className={`crece-vis-linechart-shell relative z-0 w-full min-w-0 min-h-[8rem] cursor-pointer overflow-visible ${
          drawn ? 'is-visible' : ''
        }`}
      >
        <svg viewBox={`0 0 ${vbW} ${vbH}`} className="block h-full w-full" preserveAspectRatio="xMidYMid meet" aria-hidden>
          <defs>
            <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#2AFEB7" stopOpacity="0.35" />
              <stop offset="100%" stopColor="#2AFEB7" stopOpacity="0.02" />
            </linearGradient>
            <linearGradient id={strokeId} x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="#1fe0a8" />
              <stop offset="100%" stopColor="#2AFEB7" />
            </linearGradient>
          </defs>
          {yTicks.map((tick) => {
            const yy = mt + plotH * (1 - tick / maxVal)
            return (
              <g key={`y-${tick}`}>
                <line
                  x1={ml}
                  y1={yy}
                  x2={ml + plotW}
                  y2={yy}
                  stroke="currentColor"
                  strokeWidth="1"
                  className="text-zinc-200 dark:text-zinc-700/90 pointer-events-none"
                  opacity="0.9"
                />
                <text
                  x={ml - 6}
                  y={yy + 3}
                  textAnchor="end"
                  className="fill-crece-muted pointer-events-none text-[7.5px] font-medium tabular-nums"
                >
                  {tick.toLocaleString(localeTag)}
                </text>
              </g>
            )
          })}
          {coords.map((c, i) => (
            <line
              key={`vsep-${c.date}-${i}`}
              x1={c.x}
              y1={mt}
              x2={c.x}
              y2={yBottom}
              stroke="#d4d4d8"
              strokeDasharray="4 5"
              strokeWidth="1"
              opacity="0.85"
              className="pointer-events-none dark:stroke-zinc-600"
            />
          ))}
          <g
            className="pointer-events-none"
            style={{
              opacity: drawn ? 1 : 0,
              transition: lineReduced ? 'none' : 'opacity 0.7s cubic-bezier(0.25, 1, 0.45, 1)',
            }}
          >
            <path d={aiArea} fill={`url(#${fillId})`} />
            <polyline
              fill="none"
              stroke={`url(#${strokeId})`}
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={aiLine}
            />
          </g>
          {coords.map((c, i) => {
            const isHovered = hover?.i === i
            return (
              <g key={c.date}>
                {i % labelStep === 0 || i === n - 1 ? (
                  <text
                    x={c.x}
                    y={vbH - 6}
                    textAnchor="middle"
                    className="fill-crece-muted pointer-events-none text-[7px] sm:text-[7.5px] font-medium tabular-nums"
                  >
                    {formatAxisDate(c.date, localeTag)}
                  </text>
                ) : null}
                <circle
                  cx={c.x}
                  cy={c.yAi}
                  r="11"
                  fill="rgba(0,0,0,0.02)"
                  className="cursor-default"
                  onMouseEnter={() => setHover({ i, ...c })}
                  onMouseLeave={() => setHover(null)}
                />
                <circle
                  cx={c.x}
                  cy={c.yAi}
                  r={isHovered ? 3.5 : 2.5}
                  fill={isHovered ? '#0d9488' : '#14b8a6'}
                  className="crece-vis-line-dot pointer-events-none transition-[r,fill] duration-150"
                  style={{
                    opacity: drawn ? 1 : 0,
                    transition: lineReduced
                      ? 'none'
                      : 'opacity 0.45s cubic-bezier(0.25, 1, 0.5, 1)',
                    transitionDelay: lineReduced ? '0ms' : `${420 + i * 30}ms`,
                  }}
                />
              </g>
            )
          })}
        </svg>
        {hover != null && coords[hover.i] ? (
          <div
            className="pointer-events-none absolute z-50 min-w-[190px] max-w-[min(280px,92vw)] rounded-xl bg-white px-3.5 py-3 text-left shadow-xl shadow-black/[0.12] ring-1 ring-black/[0.06] dark:bg-zinc-800 dark:shadow-black/50 dark:ring-white/10"
            style={svgPointTooltipStyle(coords[hover.i].x, coords[hover.i].yAi, vbW, vbH, 14)}
            role="tooltip"
          >
            <p className="mb-2.5 text-xs font-bold tabular-nums tracking-tight text-zinc-900 dark:text-zinc-50">
              {formatTooltipDate(coords[hover.i].date, localeTag)}
            </p>
            <div className="flex min-w-0 items-center gap-2.5">
              <span
                className="h-2.5 w-2.5 shrink-0 rounded-sm bg-teal-500 shadow-sm ring-1 ring-teal-600/20"
                aria-hidden
              />
              <span className="min-w-0 flex-1 truncate text-xs font-semibold text-zinc-800 dark:text-zinc-100">
                {t('dashboard.ga4ChartLegendAi')}
              </span>
              <span className="shrink-0 text-xs font-bold tabular-nums text-zinc-900 dark:text-zinc-50">
                {coords[hover.i].ai.toLocaleString(localeTag)}
              </span>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  )
}

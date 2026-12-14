import { useState, useEffect, useLayoutEffect, useMemo, useId, useCallback, useRef } from 'react'
import { GeoTooltip, GeoTooltipTitle } from './GeoTooltip.jsx'
import { useInViewOnce } from '../hooks/useInViewOnce.js'
import { svgPointTooltipStyle } from '../utils/chartTooltip.js'
import { useI18n } from '../i18n/I18nContext.jsx'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'

const VISIBILITY_HISTORY_CHART_MAX_POINTS = 12
const VISIBILITY_CHART_PLOT_HEIGHT_PX = 180
const VISIBILITY_CHART_CARD_OVERHEAD_PX = 40

/** Fecha DD-MM-AA (tooltip gráfica de visibilidad histórica). */
function _formatDateDdMmYy(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return '—'
    const day = String(d.getDate()).padStart(2, '0')
    const m = String(d.getMonth() + 1).padStart(2, '0')
    const yy = String(d.getFullYear()).slice(-2)
    return `${day}-${m}-${yy}`
  } catch {
    return '—'
  }
}

/** Fecha DD/MM (solo eje X de la gráfica; más compacto). */
function _formatDateDdMm(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return '—'
    const day = String(d.getDate()).padStart(2, '0')
    const m = String(d.getMonth() + 1).padStart(2, '0')
    return `${day}/${m}`
  } catch {
    return '—'
  }
}

function _formatVisibilityPctTooltip(v) {
  if (v == null || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  const s = n % 1 === 0 ? `${Math.round(n)}` : n.toFixed(1)
  return `${s}%`
}

/** Porcentaje para cartel hover según locale. */
function formatVisibilityPctLocale(v, localeTag) {
  if (v == null || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  const s = n.toLocaleString(localeTag, { minimumFractionDigits: 1, maximumFractionDigits: 1 })
  return `${s} %`
}

/** Compara visibilidad del análisis actual con uno anterior del histórico (inmediato, o `previousScanId`). */
export function computeVisibilityVsPreviousAnalysis({
  visibilityHistory,
  currentPct,
  currentScanId,
  scanStartedIso,
  previousScanId,
}) {
  if (currentPct == null || !scanStartedIso) return null
  const cur = new Date(scanStartedIso).getTime()
  if (Number.isNaN(cur)) return null
  const hist = visibilityHistory || []
  let prevPoint = null
  if (previousScanId && previousScanId !== currentScanId) {
    prevPoint = hist.find((p) => p?.scan_id === previousScanId && p?.visibility_pct != null) || null
  }
  if (!prevPoint) {
    const pts = hist
      .filter((p) => p?.started_at != null && p.visibility_pct != null && p.scan_id !== currentScanId)
      .map((p) => {
        const t = new Date(p.started_at).getTime()
        return { p, t }
      })
      .filter((x) => !Number.isNaN(x.t) && x.t < cur)
    if (pts.length === 0) return null
    let best = pts[0]
    for (let i = 1; i < pts.length; i++) {
      if (pts[i].t > best.t) best = pts[i]
    }
    prevPoint = best.p
  }
  const prev = Number(prevPoint.visibility_pct)
  const now = Number(currentPct)
  if (Number.isNaN(now) || Number.isNaN(prev)) return null
  const delta = Math.round((now - prev) * 10) / 10
  const colorClass =
    delta > 0
      ? 'text-emerald-600 dark:text-emerald-400'
      : delta < 0
        ? 'text-rose-600 dark:text-rose-400'
        : 'text-crece-muted'
  return {
    delta,
    deltaLabel: `${delta > 0 ? '+' : ''}${delta} pp`,
    prev,
    now,
    colorClass,
    previousScanId: prevPoint.scan_id || previousScanId || null,
    previousStartedAt: prevPoint.started_at || null,
  }
}

export function DashboardKpiIcon({ children }) {
  return (
    <span
      className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] border border-crece-mint/80 bg-crece-mint/15 text-teal-700 dark:border-emerald-400/80 dark:bg-emerald-400/12 dark:text-emerald-400"
      aria-hidden
    >
      {children}
    </span>
  )
}

export function IconKpiBarChart() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <path d="M6 20V10M12 20V4M18 20v-6" strokeLinecap="round" />
    </svg>
  )
}

export function IconKpiWave() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <path d="M3 12h2l1.5-4 3 8 2-5 2.5 1H21" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function IconKpiTarget() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <circle cx="12" cy="12" r="8" />
      <circle cx="12" cy="12" r="3" />
      <path d="M12 2v2M12 20v2M2 12h2M20 12h2" strokeLinecap="round" />
    </svg>
  )
}

/** Avatar circular pequeño (favicon) para tooltip de visibilidad. */
function VisibilityTooltipAvatar({ domain, name, variant = 'dark' }) {
  const initial = (name && name[0]) || '?'
  const shell =
    variant === 'light'
      ? 'inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-white overflow-hidden ring-1 ring-zinc-200 shadow-sm'
      : 'inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-zinc-900 overflow-hidden ring-1 ring-black/10 dark:ring-white/20'
  const letterClass =
    variant === 'light'
      ? 'text-[9px] font-bold text-teal-600 dark:text-emerald-400'
      : 'text-[9px] font-bold text-white'
  return (
    <span className={shell}>
      <FaviconWithFallbacks
        hostOrUrl={domain}
        size={20}
        className="inline-flex h-5 w-5 items-center justify-center overflow-hidden rounded-full"
        imgClassName="h-5 w-5 object-contain"
        fallback={<span className={letterClass}>{initial}</span>}
      />
    </span>
  )
}

/** Por LLM en resumen rápido: N/N verde, 0/N rojo, intermedio ámbar */
export function providerMentionBadgeClasses(mentioned, total) {
  const m = Number(mentioned)
  const t = Number(total)
  const base = 'shrink-0 rounded-full px-2.5 py-1 text-xs font-bold tabular-nums border'
  if (!t || Number.isNaN(t))
    return `${base} bg-gray-100 text-gray-600 border-gray-200 dark:bg-zinc-700 dark:text-zinc-100 dark:border-zinc-500/50`
  if (Number.isNaN(m) || m <= 0)
    return `${base} bg-red-50 text-red-800 border-red-200 dark:bg-red-950/60 dark:text-red-200 dark:border-red-500/35`
  if (m >= t)
    return `${base} bg-emerald-50 text-emerald-900 border-emerald-200 dark:bg-emerald-950/55 dark:text-emerald-100 dark:border-emerald-500/35`
  return `${base} bg-amber-50 text-amber-900 border-amber-200 dark:bg-amber-950/50 dark:text-amber-100 dark:border-amber-500/35`
}

/** Mini área chart estilo producto (gradiente mint) */
function VisibilityAreaChart({ visibilityPct }) {
  const pct = Math.min(100, Math.max(0, visibilityPct != null ? Number(visibilityPct) : 0))
  const [wrapRef, drawActive, drawReduced] = useInViewOnce({ threshold: 0.18 })
  const w = 280
  const h = 120
  const pad = 8
  const pts = [0, 0.15, 0.35, 0.5, 0.62, 0.78, 0.88, 1].map((t) => {
    const x = pad + (t * (w - pad * 2))
    const wave = Math.sin(t * Math.PI * 1.4) * 6
    const y = h - pad - ((pct / 100) * (h - pad * 2) * (0.55 + t * 0.45) + wave * 0.3)
    return `${x},${Math.max(pad, Math.min(h - pad, y))}`
  })
  const line = pts.join(' ')
  const area = `M ${pad},${h - pad} L ${line} L ${w - pad},${h - pad} Z`

  const drawn = drawActive || drawReduced

  return (
    <div
      ref={wrapRef}
      className={`w-full aspect-[280/120] max-h-32 flex items-center justify-center motion-safe:transition-transform motion-safe:duration-700 motion-safe:ease-out ${
        drawn ? 'scale-100' : 'scale-[0.94]'
      }`}
    >
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="h-full w-full max-h-32"
        preserveAspectRatio="xMidYMid meet"
        aria-hidden
      >
      <defs>
        <linearGradient id="visFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#2AFEB7" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#2AFEB7" stopOpacity="0.02" />
        </linearGradient>
        <linearGradient id="visStroke" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor="#1fe0a8" />
          <stop offset="100%" stopColor="#2AFEB7" />
        </linearGradient>
      </defs>
      <g
        className="pointer-events-none"
        style={{
          opacity: drawn ? 1 : 0,
          transition: drawReduced ? 'none' : 'opacity 0.65s cubic-bezier(0.25, 1, 0.5, 1)',
        }}
      >
        <path d={area} fill="url(#visFill)" />
        <polyline
          fill="none"
          stroke="url(#visStroke)"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={line}
        />
      </g>
      </svg>
    </div>
  )
}

function VisibilityOnePointChart({ visibilityPct, dateLabel }) {
  const { t } = useI18n()
  const pct = visibilityPct != null ? visibilityPct : 0
  const pctRounded = Math.round(Number(pct) || 0)

  return (
    <div className="rounded-xl bg-gradient-to-b from-crece-mint-soft/40 to-white p-4 min-h-[200px] flex flex-col border border-black/[0.04] dark:from-emerald-950/35 dark:to-zinc-900 dark:border-white/10">
      <div className="flex-1 flex flex-col justify-end rounded-lg dark:bg-zinc-900/40 dark:px-1 dark:pt-1">
        <div className="relative group">
          <VisibilityAreaChart visibilityPct={pct} />
          <div className="pointer-events-none absolute inset-0 flex items-start justify-center pt-1">
            <span className="rounded-lg bg-white/90 px-2 py-0.5 text-xs font-bold tabular-nums text-teal-900 shadow-sm ring-1 ring-black/5 opacity-0 transition-opacity group-hover:opacity-100 dark:bg-zinc-800/95 dark:text-emerald-200 dark:ring-white/15">
              {t('dashboard.visibilityPctBadge', { n: pctRounded })}
            </span>
          </div>
        </div>
      </div>
      <div className="flex flex-col items-center gap-1 pt-2">
        <p className="flex items-center justify-center gap-1.5 text-center text-base font-semibold tabular-nums text-crece-ink dark:text-emerald-100">
          {t('dashboard.visibilityPctBadge', { n: pctRounded })}
          <GeoTooltip label={t('dashboard.visibilityTooltipPct')}>
            <GeoTooltipTitle>{t('dashboard.visibilityAtPointTitle')}</GeoTooltipTitle>
            <p>{t('dashboard.visibilityAtPointP1')}</p>
            <p>{t('dashboard.visibilityAtPointP2')}</p>
          </GeoTooltip>
        </p>
        <p className="text-center text-sm text-crece-muted">{dateLabel}</p>
      </div>
    </div>
  )
}

function formatShortDate(iso, localeTag) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleDateString(localeTag, { day: '2-digit', month: 'short', year: 'numeric' })
  } catch {
    return '—'
  }
}

/** Serie histórica: puntos con hover y tarjeta flotante (fecha + marca + %). */
function VisibilityHistoryLineChart({
  sorted,
  brandDisplayName,
  brandDomain,
  metricsStackHeightPx,
  seriesSubtitle,
}) {
  const { t, localeTag } = useI18n()
  const [inViewRef, lineShown, lineReduced] = useInViewOnce({ threshold: 0.1, rootMargin: '0px 0px -3% 0px' })
  const shellRef = useRef(null)
  const [chartPx, setChartPx] = useState({ w: 0, h: VISIBILITY_CHART_PLOT_HEIGHT_PX })
  const shellMergeRef = useCallback(
    (node) => {
      shellRef.current = node
      inViewRef.current = node
    },
    [inViewRef],
  )
  const uid = useId().replace(/:/g, '')
  const fillId = `visHistFill-${uid}`
  const strokeId = `visHistStroke-${uid}`
  const [hover, setHover] = useState(null)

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
  }, [sorted.length, metricsStackHeightPx])

  const shellHeightPx =
    metricsStackHeightPx != null
      ? Math.max(100, metricsStackHeightPx - VISIBILITY_CHART_CARD_OVERHEAD_PX)
      : VISIBILITY_CHART_PLOT_HEIGHT_PX

  /** viewBox = tamaño real del contenedor (1:1) → sin estirar tipografía ni círculos. */
  const vbW = chartPx.w > 0 ? chartPx.w : 460
  const vbH = chartPx.h > 0 ? chartPx.h : VISIBILITY_CHART_PLOT_HEIGHT_PX
  const ml = 32
  const mr = 14
  const mt = 8
  const mb = 24
  const plotW = Math.max(40, vbW - ml - mr)
  const plotH = Math.max(24, vbH - mt - mb)
  const vals = sorted.map((p) => Math.min(100, Math.max(0, Number(p.visibility_pct) || 0)))
  const n = sorted.length

  const coords = sorted.map((p, i) => {
    const x = ml + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW)
    const v = vals[i]
    const y = mt + plotH * (1 - v / 100)
    return { x, y, started_at: p.started_at, visibility_pct: p.visibility_pct, scan_id: p.scan_id }
  })

  const linePts = coords.map(({ x, y }) => `${x},${y}`).join(' ')
  const yBottom = mt + plotH
  const areaPath = `M ${ml},${yBottom} L ${coords.map((c) => `${c.x},${c.y}`).join(' L ')} L ${ml + plotW},${yBottom} Z`
  const yTicks = [100, 75, 50, 25, 0]

  return (
    <div
      className="rounded-xl bg-gradient-to-b from-crece-mint-soft/40 to-white p-2.5 sm:p-3 flex flex-col border border-black/[0.04] dark:from-emerald-950/35 dark:to-zinc-900 dark:border-white/10 overflow-visible"
      style={metricsStackHeightPx != null ? { height: metricsStackHeightPx } : undefined}
    >
      <p className="text-[10px] text-crece-muted text-center mb-1 shrink-0 leading-snug">
        {seriesSubtitle ?? t('dashboard.sameUrlSeries', { n: sorted.length })}
      </p>
      <div className="flex min-h-0 flex-1 flex-col rounded-lg dark:bg-zinc-900/40 dark:px-0.5 dark:pt-0.5 overflow-visible">
        <div
          ref={shellMergeRef}
          style={{ height: shellHeightPx }}
          className={`crece-vis-linechart-shell relative z-0 w-full min-w-0 min-h-[6.5rem] cursor-pointer overflow-visible ${
            lineShown || lineReduced ? 'is-visible' : ''
          }`}
        >
          <svg
            viewBox={`0 0 ${vbW} ${vbH}`}
            className="block h-full w-full"
            preserveAspectRatio="xMidYMid meet"
            aria-hidden
          >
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
          {/* Eje Y: rejilla + etiquetas % */}
          {yTicks.map((tick) => {
            const yy = mt + plotH * (1 - tick / 100)
            return (
              <g key={`ygrid-${tick}`}>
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
                  {tick}
                </text>
              </g>
            )
          })}
          <text
            x={8}
            y={mt + plotH / 2}
            textAnchor="middle"
            className="fill-crece-muted pointer-events-none text-[7.5px] font-semibold"
            transform={`rotate(-90, 8, ${mt + plotH / 2})`}
          >
            %
          </text>
          {coords.map((c, i) => (
            <line
              key={`vsep-${c.scan_id ?? i}`}
              x1={c.x}
              y1={mt}
              x2={c.x}
              y2={yBottom}
              stroke="#d4d4d8"
              strokeDasharray="4 5"
              strokeWidth="1"
              opacity="0.85"
              className="dark:stroke-zinc-600 pointer-events-none"
            />
          ))}
          {/* Grupo: fade-in conjunto (evita bugs de pathLength/stroke-dash en la última arista). */}
          <g
            className="pointer-events-none"
            style={{
              opacity: lineShown || lineReduced ? 1 : 0,
              transition: lineReduced ? 'none' : 'opacity 0.7s cubic-bezier(0.25, 1, 0.45, 1)',
            }}
          >
            <path d={areaPath} fill={`url(#${fillId})`} />
            <polyline
              fill="none"
              stroke={`url(#${strokeId})`}
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={linePts}
            />
          </g>
          {/* Eje X: fechas DD/MM */}
          {coords.map((c, i) => {
            const pt = sorted[i]
            const label = _formatDateDdMm(pt?.started_at)
            return (
              <text
                key={`xlab-${c.scan_id ?? i}`}
                x={c.x}
                y={vbH - 6}
                textAnchor="middle"
                className="fill-crece-muted pointer-events-none text-[7px] sm:text-[7.5px] font-medium tabular-nums"
              >
                {label}
              </text>
            )
          })}
          {coords.map((c, i) => {
            const pctLabel = _formatVisibilityPctTooltip(c.visibility_pct)
            const dateStrDd = _formatDateDdMmYy(c.started_at)
            const pt = sorted[i]
            const isHovered = hover?.scanId === pt.scan_id
            return (
              <g key={c.scan_id || i}>
                <circle
                  cx={c.x}
                  cy={c.y}
                  r="11"
                  fill="rgba(0,0,0,0.02)"
                  className="cursor-default"
                  onMouseEnter={() =>
                    setHover({
                      scanId: pt.scan_id,
                      cx: c.x,
                      cy: c.y,
                      dateDdMmYy: dateStrDd,
                      pctLabel,
                      pctLocale: formatVisibilityPctLocale(c.visibility_pct, localeTag),
                    })
                  }
                  onMouseLeave={() => setHover(null)}
                />
                <circle
                  cx={c.x}
                  cy={c.y}
                  r={isHovered ? 3.5 : 2.5}
                  fill={isHovered ? '#0d9488' : '#14b8a6'}
                  className="crece-vis-line-dot pointer-events-none transition-[r,fill] duration-150"
                  style={{
                    opacity: lineShown || lineReduced ? 1 : 0,
                    transition: lineReduced
                      ? 'none'
                      : `opacity 0.45s cubic-bezier(0.25, 1, 0.5, 1)`,
                    transitionDelay: lineReduced ? '0ms' : `${420 + i * 55}ms`,
                  }}
                />
              </g>
            )
          })}
          </svg>
          {hover ? (
            <div
              className="pointer-events-none absolute z-50 min-w-[210px] max-w-[min(280px,92vw)] rounded-xl bg-white px-3.5 py-3 shadow-xl shadow-black/[0.12] ring-1 ring-black/[0.06] dark:bg-zinc-800 dark:shadow-black/50 dark:ring-white/10"
              style={svgPointTooltipStyle(hover.cx, hover.cy, vbW, vbH, 14)}
              role="tooltip"
            >
              <p className="text-xs font-bold text-zinc-900 dark:text-zinc-50 mb-2.5 tabular-nums tracking-tight">
                {hover.dateDdMmYy}
              </p>
              <div className="flex items-center gap-2.5 min-w-0">
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-sm bg-teal-500 shadow-sm ring-1 ring-teal-600/20"
                  aria-hidden
                />
                <VisibilityTooltipAvatar variant="light" domain={brandDomain} name={brandDisplayName} />
                <span className="min-w-0 flex-1 text-xs font-semibold text-zinc-800 dark:text-zinc-100 truncate">
                  {brandDisplayName || t('dashboard.yourBrand')}
                </span>
                <span className="text-xs font-bold tabular-nums text-zinc-900 dark:text-zinc-50 shrink-0">
                  {hover.pctLocale ?? hover.pctLabel}
                </span>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  )
}

/** Serie por fecha: análisis completados con la misma URL de marca (API: visibility_history). */
export function VisibilityHistoryChart({
  points,
  fallbackPct,
  fallbackDateLabel,
  brandDisplayName,
  brandDomain,
  metricsStackHeightPx,
  seriesSubtitle,
}) {
  const { localeTag } = useI18n()
  const sorted = useMemo(() => {
    if (!points?.length) return []
    return [...points].sort((a, b) => new Date(a.started_at || 0) - new Date(b.started_at || 0))
  }, [points])

  if (!sorted.length) {
    return (
      <VisibilityOnePointChart
        visibilityPct={fallbackPct}
        dateLabel={fallbackDateLabel}
      />
    )
  }
  if (sorted.length === 1) {
    const d = sorted[0]
    return (
      <VisibilityOnePointChart
        visibilityPct={d.visibility_pct}
        dateLabel={formatShortDate(d.started_at, localeTag)}
      />
    )
  }

  const displaySorted =
    sorted.length > VISIBILITY_HISTORY_CHART_MAX_POINTS
      ? sorted.slice(-VISIBILITY_HISTORY_CHART_MAX_POINTS)
      : sorted

  return (
    <VisibilityHistoryLineChart
      sorted={displaySorted}
      brandDisplayName={brandDisplayName}
      brandDomain={brandDomain}
      metricsStackHeightPx={metricsStackHeightPx}
      seriesSubtitle={seriesSubtitle}
    />
  )
}

/** Donut visibilidad general (0–100) */
export function VisibilityDonut({ value, brandName }) {
  const { t } = useI18n()
  const [wrapRef, ringActive, ringReduced] = useInViewOnce({ threshold: 0.2 })
  const v = value != null && !Number.isNaN(Number(value)) ? Math.min(100, Math.max(0, Number(value))) : null
  const r = 52
  const c = 2 * Math.PI * r
  const pct = v == null ? 0 : v / 100
  const dash = c * pct
  const gap = c - dash
  const pctSpoken =
    v != null
      ? t('dashboard.visibilityDonutPctSpoken', { n: Math.round(v) })
      : t('dashboard.visibilityDonutNoPct')

  const ringDrawn = ringActive || ringReduced

  return (
    <div
      ref={wrapRef}
      role="img"
      aria-label={t('dashboard.visibilityDonutAria', { brand: brandName, pct: pctSpoken })}
      className={`crece-donut-shell relative mx-auto flex h-36 w-36 shrink-0 items-center justify-center sm:h-40 sm:w-40 ${
        ringDrawn ? 'is-visible' : ''
      }`}
    >
      <svg viewBox="0 0 140 140" className="h-full w-full -rotate-90" aria-hidden>
        <circle
          cx="70"
          cy="70"
          r={r}
          fill="none"
          className="stroke-black/[0.08] dark:stroke-white/15"
          strokeWidth="12"
        />
        {v != null && (
          <circle
            cx="70"
            cy="70"
            r={r}
            fill="none"
            stroke="#2AFEB7"
            strokeWidth="12"
            strokeLinecap="round"
            strokeDasharray={ringDrawn ? `${dash} ${gap}` : `0 ${c}`}
            className={`crece-donut-progress-ring ${ringDrawn ? 'is-drawn' : ''}`}
          />
        )}
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center px-1">
        <span className="text-[10px] sm:text-xs font-semibold uppercase tracking-wide text-crece-muted leading-tight">
          {t('dashboard.visibilityDonutInnerLabel')}
        </span>
        <span className="text-2xl sm:text-3xl font-bold text-crece-ink tabular-nums leading-tight mt-0.5">
          {v != null ? `${Math.round(v)}%` : '—'}
        </span>
      </div>
    </div>
  )
}

import { useState, useMemo } from 'react'
import Lottie from 'lottie-react'
import { Link } from 'react-router-dom'
import { sourceUrlWithUtm } from '../utils/sourceLinks.js'
import {
  domainKeyFromUrl,
  domainRelevanceFromSource,
  mergeSourcesByDomain,
  mergeSourcesByUrl,
  topSourcesByRelevanceUniqueDomains,
  urlDedupeKey,
} from '../utils/mergeSourcesByUrl.js'
import { formatGlobalRelevanceTooltip, formatPromptRelevanceTooltip } from '../utils/relevanceTooltip.js'
import { UrlCategoryBadge } from './SourceUrlCategoryBadge.jsx'
import lottieIsotipoLoading from '../assets/lottie-isotipo-loading.json'
import LoadingQuipRotator from './LoadingQuipRotator.jsx'
import { svgPointTooltipStyle } from '../utils/chartTooltip.js'
import { useI18n } from '../i18n/I18nContext.jsx'
import { GeoTooltip, GeoTooltipTitle } from './GeoTooltip.jsx'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'
import ArrowLink from './ArrowLink.jsx'

function IconCalendar({ className = 'h-5 w-5' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <rect x="3" y="4" width="18" height="18" rx="2" />
      <path d="M16 2v4M8 2v4M3 10h18" strokeLinecap="round" />
    </svg>
  )
}

function IconLink({ className = 'h-5 w-5' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M10 13a5 5 0 0 1 0-7l1-1a5 5 0 0 1 7 7l-1 1M14 11a5 5 0 0 1 0 7l-1 1a5 5 0 0 1-7-7l1-1" strokeLinecap="round" />
    </svg>
  )
}

function IconTarget({ className = 'h-5 w-5' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <circle cx="12" cy="12" r="10" />
      <circle cx="12" cy="12" r="6" />
      <circle cx="12" cy="12" r="2" fill="currentColor" />
    </svg>
  )
}

function IconChevronDown({ className = 'h-4 w-4' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <path d="M6 9l6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function IconExternal({ className = 'h-4 w-4' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <path d="M18 13v6a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6M15 3h6v6M10 14L21 3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function formatShortAxisDate(iso, localeTag) {
  if (!iso) return ''
  try {
    return new Date(iso).toLocaleDateString(localeTag || 'es-AR', { day: 'numeric', month: 'short' })
  } catch {
    return ''
  }
}

function formatLocalDateIso(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return '—'
    const y = d.getFullYear()
    const m = String(d.getMonth() + 1).padStart(2, '0')
    const day = String(d.getDate()).padStart(2, '0')
    return `${y}-${m}-${day}`
  } catch {
    return '—'
  }
}

function formatPctLocale(v, localeTag) {
  if (v == null || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  const s = n.toLocaleString(localeTag || 'es-AR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
  return `${s} %`
}

function TrendTooltipAvatar({ domain, name }) {
  const initial = (name && name[0]) || '?'
  return (
    <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-white overflow-hidden ring-1 ring-zinc-200 shadow-sm">
      <FaviconWithFallbacks
        hostOrUrl={domain}
        size={20}
        className="inline-flex h-5 w-5 items-center justify-center overflow-hidden rounded-full"
        imgClassName="h-5 w-5 object-contain"
        fallback={<span className="text-[9px] font-bold text-sky-600">{initial}</span>}
      />
    </span>
  )
}

/** Tarjeta: tendencia de visibilidad solo para este prompt. `embedded`: va dentro de un contenedor padre (sin borde propio). */
export function PromptVisibilityTrendCard({
  points,
  currentScanId,
  avgPct,
  loading,
  embedded = false,
  brandDisplayName = null,
  brandDomain = null,
}) {
  const { t, localeTag } = useI18n()
  const [hover, setHover] = useState(null)
  const resolvedBrand = (brandDisplayName && String(brandDisplayName).trim()) || t('dashboard.yourBrand')
  const n = points?.length || 0
  const w = 720
  const h = 220
  const padL = 44
  const padR = 16
  const padT = 16
  const padB = 36
  const innerW = w - padL - padR
  const innerH = h - padT - padB

  const vals = (points || []).map((p) => Math.min(100, Math.max(0, Number(p.visibility_pct) || 0)))
  const coords =
    n === 0
      ? []
      : vals.map((v, i) => ({
          x: padL + (n === 1 ? innerW / 2 : (i / (n - 1)) * innerW),
          y: padT + innerH * (1 - v / 100),
          scanId: points[i].scan_id,
          pct: v,
          started_at: points[i].started_at,
        }))

  const linePts = coords.map(({ x, y }) => `${x},${y}`).join(' ')
  const lastDelta =
    n >= 2 ? round1(vals[n - 1] - vals[n - 2]) : n >= 1 && avgPct != null ? round1(vals[n - 1] - avgPct) : null

  const shell = embedded
    ? 'overflow-visible bg-transparent dark:bg-transparent'
    : 'rounded-2xl border border-slate-200/90 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.06)] dark:border-white/10 dark:bg-zinc-900 dark:shadow-none overflow-visible'

  return (
    <section className={shell}>
      <div
        className={`flex flex-wrap items-start justify-between gap-3 pb-2 ${embedded ? 'px-5 pt-4 sm:px-7 sm:pt-5' : 'px-5 pt-5 sm:px-6 sm:pt-6'}`}
      >
        <div className="flex items-center gap-3 min-w-0">
          <span
            className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${
              embedded
                ? 'bg-zinc-100 text-crece-muted dark:bg-zinc-800 dark:text-zinc-400'
                : 'bg-sky-100 text-sky-600 dark:bg-sky-950/60 dark:text-sky-300'
            }`}
          >
            <IconCalendar className="h-5 w-5" />
          </span>
          <div>
            <h2
              className={`font-semibold text-crece-ink dark:text-zinc-100 tracking-tight ${embedded ? 'text-base sm:text-lg' : 'text-base font-bold text-slate-900 dark:text-zinc-50'}`}
            >
              {t('prompts.detail.trendTitle')}
            </h2>
            <p
              className={`text-xs mt-0.5 max-w-xl ${embedded ? 'text-crece-muted dark:text-zinc-400' : 'text-slate-500 dark:text-zinc-400'}`}
            >
              {t('prompts.detail.trendSubtitle')}
            </p>
          </div>
        </div>
        {!loading && n > 0 && avgPct != null ? (
          <span
            className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-bold tabular-nums shrink-0 border ${
              lastDelta != null && lastDelta > 0
                ? 'bg-emerald-50 text-emerald-800 border-emerald-200/80 dark:bg-emerald-950/60 dark:text-emerald-200 dark:border-emerald-800/50'
                : lastDelta != null && lastDelta < 0
                  ? 'bg-rose-50 text-rose-800 border-rose-200/80 dark:bg-rose-950/50 dark:text-rose-200 dark:border-rose-800/50'
                  : 'bg-slate-100 text-slate-700 border-slate-200 dark:bg-zinc-800 dark:text-zinc-200 dark:border-zinc-600'
            }`}
          >
            {lastDelta != null && lastDelta > 0 ? <span aria-hidden>↗</span> : null}
            {lastDelta != null && lastDelta < 0 ? <span aria-hidden>↘</span> : null}
            {t('prompts.detail.trendAvgBadge', { pct: avgPct })}
          </span>
        ) : null}
      </div>

      <div className={`relative z-0 px-3 sm:px-5 pb-1 overflow-visible ${embedded ? 'sm:px-7' : ''}`}>
        {loading ? (
          <div className="h-[200px] flex flex-col items-center justify-center gap-2 px-4 text-sm text-slate-500 dark:text-zinc-400">
            <LoadingQuipRotator className="text-center max-w-sm" intervalMs={3000} />
          </div>
        ) : n === 0 ? (
          <div className="h-[160px] flex flex-col items-center justify-center text-center px-4 text-sm text-slate-500 dark:text-zinc-400">
            <p>{t('prompts.detail.trendEmptyP1')}</p>
            <p className="text-xs mt-1">{t('prompts.detail.trendEmptyP2')}</p>
          </div>
        ) : (
          <div className="relative w-full overflow-visible">
            <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-auto max-h-[260px]" preserveAspectRatio="xMidYMid meet">
              {[0, 25, 50, 75, 100].map((pct) => {
                const y = padT + innerH * (1 - pct / 100)
                return (
                  <g key={pct} className="pointer-events-none">
                    <line
                      x1={padL}
                      y1={y}
                      x2={w - padR}
                      y2={y}
                      stroke="currentColor"
                      className="text-slate-200 dark:text-zinc-700"
                      strokeDasharray="4 6"
                      strokeWidth="1"
                    />
                    <text
                      x={padL - 8}
                      y={y + 4}
                      textAnchor="end"
                      className="fill-slate-400 text-[11px] font-medium tabular-nums"
                    >
                      {pct}
                    </text>
                  </g>
                )
              })}
              {coords.map((c, i) => (
                <line
                  key={`gv-${c.scanId}-${i}`}
                  x1={c.x}
                  y1={padT}
                  x2={c.x}
                  y2={h - padB}
                  stroke="currentColor"
                  className="text-slate-100 dark:text-zinc-800 pointer-events-none"
                  strokeDasharray="3 5"
                  strokeWidth="1"
                />
              ))}
              {n > 1 ? (
                <polyline
                  fill="none"
                  stroke="#2563eb"
                  strokeWidth="2.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  points={linePts}
                  className="pointer-events-none"
                />
              ) : null}
              {coords.map((c, i) => {
                const active = currentScanId && c.scanId === currentScanId
                const isHovered = hover?.scanId === c.scanId
                return (
                  <g key={`hit-${c.scanId}-${i}`}>
                    <circle
                      cx={c.x}
                      cy={c.y}
                      r="18"
                      fill="rgba(0,0,0,0.02)"
                      className="cursor-pointer"
                      onMouseEnter={() =>
                        setHover({
                          scanId: c.scanId,
                          cx: c.x,
                          cy: c.y,
                          pct: c.pct,
                          started_at: c.started_at,
                        })
                      }
                      onMouseLeave={() => setHover(null)}
                    />
                    <circle
                      cx={c.x}
                      cy={c.y}
                      r={isHovered ? 7 : active ? 7 : 5}
                      fill={active || isHovered ? '#1d4ed8' : '#3b82f6'}
                      stroke="#fff"
                      strokeWidth="2"
                      className="dark:stroke-zinc-900 pointer-events-none"
                    />
                  </g>
                )
              })}
              {coords.map((c, i) => {
                if (n > 12 && i % Math.ceil(n / 6) !== 0 && i !== n - 1) return null
                return (
                  <text
                    key={`lb-${i}`}
                    x={c.x}
                    y={h - 10}
                    textAnchor="middle"
                    className="fill-slate-500 text-[10px] font-medium pointer-events-none"
                  >
                    {formatShortAxisDate(c.started_at, localeTag)}
                  </text>
                )
              })}
            </svg>
            {hover ? (
              <div
                className="pointer-events-none absolute z-30 min-w-[200px] max-w-[min(280px,92vw)] rounded-xl bg-white px-3.5 py-3 shadow-xl shadow-black/[0.12] ring-1 ring-black/[0.06] dark:bg-zinc-800 dark:shadow-black/50 dark:ring-white/10"
                style={svgPointTooltipStyle(hover.cx, hover.cy, w, h, 12)}
                role="tooltip"
              >
                <p className="text-xs font-bold text-zinc-900 dark:text-zinc-50 mb-2 tabular-nums tracking-tight">
                  {formatLocalDateIso(hover.started_at)}
                </p>
                <div className="flex items-center gap-2.5 min-w-0">
                  <span
                    className="h-2.5 w-2.5 shrink-0 rounded-sm bg-sky-500 shadow-sm ring-1 ring-sky-600/20"
                    aria-hidden
                  />
                  <TrendTooltipAvatar domain={brandDomain} name={resolvedBrand} />
                  <span className="min-w-0 flex-1 text-xs font-semibold text-zinc-800 dark:text-zinc-100 truncate">
                    {resolvedBrand}
                  </span>
                  <span className="text-xs font-bold tabular-nums text-zinc-900 dark:text-zinc-50 shrink-0">
                    {formatPctLocale(hover.pct, localeTag)}
                  </span>
                </div>
              </div>
            ) : null}
          </div>
        )}
      </div>

      <div
        className={`flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 dark:border-white/10 bg-slate-50/40 dark:bg-zinc-800/30 px-5 py-4 sm:px-6 ${embedded ? 'sm:px-7' : ''}`}
      >
        <p className="text-xs text-slate-500 dark:text-zinc-400">
          {loading || n === 0 ? (
            '—'
          ) : (
            <>
              {n === 1 ? t('prompts.detail.trendPointsOne') : t('prompts.detail.trendPointsMany', { n })}
              {lastDelta != null && n >= 2 ? (
                <>
                  {' '}
                  {t('prompts.detail.trendLastVsPrev')}{' '}
                  <span
                    className={
                      lastDelta >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'
                    }
                  >
                    {lastDelta >= 0 ? '+' : ''}
                    {String(lastDelta)}%
                  </span>
                </>
              ) : null}
            </>
          )}
        </p>
        <Link
          to="/dashboard"
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 shadow-sm hover:bg-slate-50 dark:border-zinc-600 dark:bg-zinc-800 dark:text-zinc-200 dark:hover:bg-zinc-700/80 transition-colors"
        >
          {t('prompts.detail.trendViewDashboard')}
          <IconExternal />
        </Link>
      </div>
    </section>
  )
}

function round1(x) {
  return Math.round(x * 10) / 10
}

const DASH_PAGE_PATH_MAX = 96

function sourceTitle(s) {
  const lab = (s.label || '').trim()
  if (lab && !/^https?:\/\//i.test(lab)) {
    return lab.length > 72 ? `${lab.slice(0, 72)}…` : lab
  }
  try {
    const u = new URL((s.url || '').startsWith('http') ? s.url : `https://${s.url}`)
    return u.hostname.replace(/^www\./i, '') || (s.url || '—').slice(0, 48)
  } catch {
    return (s.url || '—').slice(0, 40)
  }
}

/** Etiqueta del dashboard: nombre de sitio/empresa (evita URL completa). */
function sourceTitleDashboard(s) {
  const raw = (s.url || '').trim()
  if (!raw) return '—'
  try {
    const u = new URL(raw.startsWith('http') ? raw : `https://${raw}`)
    const host = (u.hostname || '').replace(/^www\./i, '')
    if (!host) return raw

    const parts = host.split('.').filter(Boolean)
    if (!parts.length) return host
    const last = (parts[parts.length - 1] || '').toLowerCase()
    const prev = (parts[parts.length - 2] || '').toLowerCase()
    const isCcTld = last.length === 2
    const secondLevelPrefixes = new Set(['com', 'org', 'net', 'gov', 'edu', 'co'])
    const useThirdFromEnd = isCcTld && secondLevelPrefixes.has(prev) && parts.length >= 3
    const main = useThirdFromEnd ? parts[parts.length - 3] : parts.length >= 2 ? parts[parts.length - 2] : parts[0]
    if (!main) return host
    const pretty = main
      .split('-')
      .filter(Boolean)
      .map((chunk) => chunk.charAt(0).toUpperCase() + chunk.slice(1))
      .join(' ')
    return pretty || host
  } catch {
    return raw
  }
}

function fullPageDisplayPathDash(s) {
  const pd = (s.page_display && String(s.page_display).trim()) || ''
  if (pd) return pd
  const u = (s.url || '').trim()
  if (!u) return ''
  try {
    const url = new URL(u.startsWith('http') ? u : `https://${u}`)
    const host = (url.hostname || '').replace(/^www\./i, '')
    const path = (url.pathname || '').replace(/\/$/, '')
    return `${host}${path}` || host || u
  } catch {
    return u
  }
}

function pageDisplayForSource(s) {
  const full = fullPageDisplayPathDash(s)
  if (!full) return '—'
  return full.length > DASH_PAGE_PATH_MAX ? full.slice(0, DASH_PAGE_PATH_MAX) : full
}

function hostFromUrl(url) {
  if (!url || typeof url !== 'string') return ''
  try {
    return new URL(url.startsWith('http') ? url : `https://${url}`).hostname
  } catch {
    return ''
  }
}

const INITIAL_SOURCE_ROWS = 5
const MORE_STEP = 5

/**
 * Top N fuentes ordenadas por relevancia (score del backend).
 * Dashboard y detalle de prompt: tabla compacta de top fuentes.
 */
export function DashboardTopRelevantSources({
  sources,
  scanId,
  loading,
  titleKey = 'dashboard.sourcesTopTitle',
  /** Ocultar tipos en dashboard (p. ej. corporativo y marca propia). Omitir en detalle de prompt. */
  excludeUrlCategories,
  /** Dashboard: card y tabla más densas; últimas 3 columnas agrupadas a la derecha. */
  compact = false,
  /** Rellena con filas vacías hasta N (alinear con Competidores en dashboard). */
  previewRowCount,
}) {
  const { t } = useI18n()
  const sorted = useMemo(() => {
    const opts =
      excludeUrlCategories && excludeUrlCategories.length
        ? { excludeUrlCategories }
        : {}
    return topSourcesByRelevanceUniqueDomains(sources, 5, opts)
  }, [sources, excludeUrlCategories])
  /** Misma métrica que Fuentes: URLs/páginas distintas citadas por dominio. */
  const citationsByDomain = useMemo(() => {
    const merged = mergeSourcesByUrl(sources || [])
    const groups = mergeSourcesByDomain(merged)
    const m = new Map()
    for (const g of groups) {
      const dk = g.domain || domainKeyFromUrl(g.url)
      if (!dk) continue
      const n = g.citation_count ?? g.urls?.length ?? 1
      m.set(dk, n)
    }
    return m
  }, [sources])
  const fuentesHref = scanId ? `/fuentes?scan_id=${encodeURIComponent(scanId)}` : '/fuentes'
  const fillPreviewHeight = Boolean(compact && previewRowCount != null)
  const hideTypeColumn = false
  const cardPad = fillPreviewHeight
    ? 'px-4 sm:px-5 pt-4 sm:pt-5 pb-2'
    : compact
      ? 'p-5 sm:p-6'
      : 'p-7 sm:p-9'
  const cardMinH = fillPreviewHeight ? '' : compact ? 'min-h-[340px]' : 'min-h-[380px]'
  const headerMb = compact ? 'mb-3' : 'mb-6'
  const rowPy = fillPreviewHeight ? '' : compact ? 'py-2' : 'py-4'
  const headPy = fillPreviewHeight ? '' : compact ? 'py-2' : 'py-3'
  const metricsHead = compact ? 'text-right px-1.5 whitespace-nowrap' : 'text-center px-2'
  const metricsCell = compact ? 'text-right px-1.5 whitespace-nowrap' : 'text-center px-2'
  const compactColRelevance = 'w-[5.25rem]'
  const compactColCitations = 'w-[5.25rem]'
  const compactColType = 'w-[6.25rem]'
  const previewSources = sorted.slice(0, previewRowCount ?? sorted.length)
  const padSourceCount =
    previewRowCount != null ? Math.max(0, previewRowCount - previewSources.length) : 0
  return (
    <div data-onboarding="dashboard-sources" className={`crece-card ${cardPad} ${cardMinH} h-full flex flex-col min-h-0`}>
      <div className={`${headerMb} flex w-full flex-col gap-2 sm:flex-row sm:items-start sm:justify-between sm:gap-3`}>
        <div className="min-w-0 w-full flex-1 sm:pr-2">
          <div className="flex w-full flex-nowrap items-center justify-between gap-3 min-w-0 sm:justify-start">
            <div className="flex min-w-0 flex-nowrap items-center gap-2">
              <h2 className="min-w-0 flex-1 text-lg font-semibold leading-snug text-crece-ink">
                <GeoTooltip
                  label={`${t('common.readExplanation')} — ${t('dashboard.sourcesTopExplainTitle')}`}
                  triggerContent={t(titleKey)}
                  buttonClassName="text-lg font-semibold leading-snug text-crece-ink"
                  maxWidth={360}
                >
                  <GeoTooltipTitle>{t('dashboard.sourcesTopExplainTitle')}</GeoTooltipTitle>
                  <p>{t('dashboard.sourcesTopExplainP1')}</p>
                  <p>{t('dashboard.sourcesTopExplainP2')}</p>
                </GeoTooltip>
              </h2>
            </div>
            <ArrowLink to={fuentesHref} className="shrink-0 sm:hidden text-xs">
              {t('dashboard.seeAll')}
            </ArrowLink>
          </div>
        </div>
        <ArrowLink to={fuentesHref} className="hidden shrink-0 self-start sm:inline-flex">
          {t('dashboard.seeAll')}
        </ArrowLink>
      </div>
      {loading ? (
        <div
          className="flex flex-1 flex-col items-center justify-center py-8 min-h-[220px]"
          aria-busy="true"
          aria-label={t('dashboard.sourcesLoadingAria')}
        >
          <Lottie
            animationData={lottieIsotipoLoading}
            loop
            className="w-16 h-16 sm:w-20 sm:h-20 max-w-[28vw]"
          />
          <p className="text-sm font-semibold text-crece-muted mt-3">{t('dashboard.sectionLoading')}</p>
          <LoadingQuipRotator
            className="text-sm text-crece-muted dark:text-zinc-400 text-center max-w-xs mt-1 px-2"
            intervalMs={3000}
          />
        </div>
      ) : sorted.length === 0 ? (
        <p className="text-sm text-crece-muted flex-1 flex items-center">{t('dashboard.sourcesEmpty')}</p>
      ) : (
        <div
          className={`flex-1 flex flex-col min-h-0 pb-0 ${
            compact ? 'overflow-x-hidden' : 'overflow-x-auto lg:overflow-x-visible'
          }`}
        >
          <table
            className={`w-full min-w-0 border-collapse table-fixed ${
              fillPreviewHeight ? 'dashboard-preview-table-fill text-sm' : compact ? 'text-sm' : 'text-sm min-h-full'
            }`}
          >
            <colgroup>
              {compact ? (
                <>
                  <col />
                  <col className="w-[5.25rem]" />
                  <col className="w-[5.25rem]" />
                  {!hideTypeColumn ? <col className="w-[6.25rem]" /> : null}
                </>
              ) : (
                <>
                  <col />
                  <col className="w-20 sm:w-16" />
                  <col className="w-24 sm:w-24" />
                  <col className="w-36 sm:w-[8.25rem]" />
                </>
              )}
            </colgroup>
            <thead>
              <tr className="border-b border-zinc-200/75 dark:border-white/10 bg-zinc-50/85 dark:bg-zinc-900/90">
                <th className={`min-w-0 ${headPy} pl-1.5 pr-1 text-left font-medium text-crece-muted text-[11px] uppercase tracking-normal`}>
                  {t('dashboard.sourcesColSource')}
                </th>
                {compact ? (
                  <>
                    <th
                      className={`${headPy} ${metricsHead} ${compactColRelevance} align-bottom font-medium text-crece-muted text-[11px] uppercase tracking-normal`}
                      title={t('dashboard.relevanceGlobalExplainer')}
                    >
                      {t('dashboard.sourcesColRelevance')}
                    </th>
                    <th
                      className={`${headPy} ${metricsHead} ${compactColCitations} align-bottom font-medium text-crece-muted text-[11px] uppercase tracking-normal`}
                      title={t('fuentes.colCitationsTitle')}
                    >
                      {t('fuentes.colCitations')}
                    </th>
                  </>
                ) : (
                  <>
                    <th
                      className={`${headPy} ${metricsHead} align-bottom font-medium text-crece-muted text-[11px] uppercase tracking-wide`}
                      title={t('fuentes.colCitationsTitle')}
                    >
                      {t('fuentes.colCitations')}
                    </th>
                    <th
                      className={`${headPy} ${metricsHead} align-bottom font-medium text-crece-muted text-[11px] uppercase tracking-wide`}
                      title={t('dashboard.relevanceGlobalExplainer')}
                    >
                      {t('dashboard.sourcesColRelevance')}
                    </th>
                  </>
                )}
                {!hideTypeColumn ? (
                <th
                  className={`${headPy} ${compact ? `text-right px-1.5 pr-2 ${compactColType}` : 'text-left pl-2 pr-3'} align-bottom font-medium text-crece-muted text-[11px] uppercase ${compact ? 'tracking-normal' : 'tracking-wide'}`}
                  title={t('dashboard.sourcesTypeHeaderTitle')}
                >
                  {t('dashboard.sourcesColType')}
                </th>
                ) : null}
              </tr>
            </thead>
            <tbody className="[&>tr:last-child]:border-b-0">
              {previewSources.map((s, i) => {
                const url = (s.url || '').trim()
                const href = sourceUrlWithUtm(url)
                const relVal = domainRelevanceFromSource(s)
                const relRounded =
                  relVal != null && !Number.isNaN(Number(relVal)) ? Math.round(Number(relVal)) : null
                const host = hostFromUrl(url)
                const linkTitle = url ? `${url}${t('fuentes.rowLinkTitleSuffix')}` : ''
                const dk = domainKeyFromUrl(url)
                const citationCount = dk ? citationsByDomain.get(dk) : null
                return (
                  <tr
                    key={urlDedupeKey(s) || s.stable_key || `${i}-${url}`}
                    className="border-b border-zinc-200/75 dark:border-white/10 hover:bg-zinc-50/70 dark:hover:bg-zinc-800/60 transition-colors"
                  >
                    <td className={`min-w-0 max-w-0 ${rowPy} pl-1.5 pr-1 align-middle`}>
                      <div className="flex items-center gap-1.5 min-w-0 overflow-hidden">
                        {host ? (
                          <FaviconWithFallbacks
                            hostOrUrl={host}
                            size={20}
                            sources="cdn"
                            className="inline-flex h-5 w-5 shrink-0 items-center justify-center overflow-hidden rounded"
                            imgClassName="h-5 w-5 rounded object-contain"
                          />
                        ) : null}
                        <div className="min-w-0 flex-1 overflow-hidden">
                          {url ? (
                            <a
                              href={href}
                              target="_blank"
                              rel="noopener noreferrer"
                              title={linkTitle}
                              className="font-semibold text-crece-ink leading-snug truncate block hover:text-crece-mint-hover hover:underline"
                            >
                              {sourceTitleDashboard(s)}
                            </a>
                          ) : (
                            <span className="font-semibold text-crece-ink leading-snug truncate block">
                              {sourceTitleDashboard(s)}
                            </span>
                          )}
                        </div>
                      </div>
                    </td>
                    {compact ? (
                      <>
                        <td className={`${rowPy} ${metricsCell} ${compactColRelevance} align-middle tabular-nums font-semibold text-crece-ink dark:text-zinc-100`}>
                          <span title={formatGlobalRelevanceTooltip(s.relevance_meta)}>
                            {relRounded != null ? `${relRounded}%` : '—'}
                          </span>
                        </td>
                        <td className={`${rowPy} ${metricsCell} ${compactColCitations} align-middle tabular-nums font-semibold text-crece-ink dark:text-zinc-100`}>
                          <span title={t('fuentes.colCitationsTitle')}>
                            {citationCount != null ? citationCount : '—'}
                          </span>
                        </td>
                      </>
                    ) : (
                      <>
                        <td className={`${rowPy} ${metricsCell} align-middle whitespace-nowrap tabular-nums font-semibold text-crece-ink dark:text-zinc-100`}>
                          <span title={t('fuentes.colCitationsTitle')}>
                            {citationCount != null ? citationCount : '—'}
                          </span>
                        </td>
                        <td className={`${rowPy} ${metricsCell} align-middle whitespace-nowrap tabular-nums font-semibold text-crece-ink dark:text-zinc-100`}>
                          <span title={formatGlobalRelevanceTooltip(s.relevance_meta)}>
                            {relRounded != null ? `${relRounded}%` : '—'}
                          </span>
                        </td>
                      </>
                    )}
                    {!hideTypeColumn ? (
                    <td className={`${rowPy} ${compact ? `pl-2 pr-2 text-right ${compactColType} overflow-hidden` : 'pl-2 pr-3 text-left'} align-middle whitespace-nowrap`}>
                      <span className={compact ? 'inline-flex justify-end max-w-full' : undefined}>
                        <UrlCategoryBadge cat={s.url_category} short={compact} />
                      </span>
                    </td>
                    ) : null}
                  </tr>
                )
              })}
              {Array.from({ length: padSourceCount }, (_, i) => (
                <tr
                  key={`sources-preview-pad-${i}`}
                  className="border-b border-zinc-200/75 dark:border-white/10 pointer-events-none"
                  aria-hidden
                >
                  <td className={`min-w-0 ${rowPy} pl-2 pr-2`} aria-hidden />
                  {compact ? (
                    <>
                      <td className={`${rowPy} ${metricsCell} ${compactColRelevance}`} aria-hidden />
                      <td className={`${rowPy} ${metricsCell} ${compactColCitations}`} aria-hidden />
                    </>
                  ) : (
                    <>
                      <td className={`${rowPy} ${metricsCell}`} aria-hidden />
                      <td className={`${rowPy} ${metricsCell}`} aria-hidden />
                    </>
                  )}
                  {!hideTypeColumn ? (
                  <td className={`${rowPy} pl-2 pr-2`} aria-hidden />
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/** Lista de fuentes del prompt ordenadas por relevancia (citas al dominio ÷ dominios distintos en esta respuesta). */
export function PromptTopSourcesCard({ sources }) {
  const { t } = useI18n()
  const [show, setShow] = useState(INITIAL_SOURCE_ROWS)
  const sorted = useMemo(() => {
    const list = mergeSourcesByUrl(sources || [])
    list.sort((a, b) => {
      const ra = Number(a.relevance_score) || 0
      const rb = Number(b.relevance_score) || 0
      if (rb !== ra) return rb - ra
      return String(a.url || '').localeCompare(String(b.url || ''))
    })
    return list
  }, [sources])
  const visible = sorted.slice(0, show)
  const canExpand = sorted.length > visible.length

  return (
    <section className="rounded-2xl border border-slate-200/90 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.06)] dark:border-white/10 dark:bg-zinc-900 h-full min-h-[320px] flex flex-col">
      <div className="flex items-center gap-3 px-5 pt-5 sm:px-6 border-b border-slate-100 dark:border-white/10 pb-4">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-sky-50 text-sky-600 dark:bg-sky-950/50 dark:text-sky-300">
          <IconLink />
        </span>
        <h2 className="text-base font-bold text-slate-900 dark:text-zinc-50">Fuentes por relevancia</h2>
      </div>
      <div className="p-5 sm:p-6 flex-1 flex flex-col min-h-0 overflow-x-hidden">
        {sorted.length === 0 ? (
          <p className="text-sm text-slate-500 dark:text-zinc-400">No hay fuentes para este prompt en este análisis.</p>
        ) : (
          <>
            <ul className="space-y-4 flex-1 min-w-0">
              {visible.map((s) => {
                const url = (s.url || '').trim()
                const href = sourceUrlWithUtm(url)
                const relPct =
                  s.relevance_score != null && !Number.isNaN(Number(s.relevance_score))
                    ? Math.round(Number(s.relevance_score))
                    : null
                const rank = sorted.indexOf(s) + 1
                const host = hostFromUrl(url)
                const pathFull = fullPageDisplayPathDash(s)
                return (
                  <li key={urlDedupeKey(s) || s.stable_key || `${rank}-${url}`} className="min-w-0">
                    <div className="flex items-center justify-between gap-3 min-w-0">
                      <div className="flex items-center gap-2.5 min-w-0 flex-1 overflow-hidden">
                        <span className="text-xs font-bold text-slate-400 dark:text-zinc-500 tabular-nums w-6 shrink-0">
                          #{rank}
                        </span>
                        {host ? (
                          <FaviconWithFallbacks
                            hostOrUrl={host}
                            size={20}
                            sources="cdn"
                            className="inline-flex h-5 w-5 shrink-0 items-center justify-center overflow-hidden rounded"
                            imgClassName="h-5 w-5 rounded object-contain"
                          />
                        ) : null}
                        <div className="min-w-0 flex-1 overflow-hidden">
                          {url ? (
                            <a
                              href={href}
                              target="_blank"
                              rel="noopener noreferrer"
                              title={url ? `${url}${t('fuentes.rowLinkTitleSuffix')}` : undefined}
                              className="text-sm font-semibold text-slate-900 dark:text-zinc-100 truncate block hover:text-sky-600 dark:hover:text-sky-400"
                            >
                              {sourceTitle(s)}
                            </a>
                          ) : (
                            <span className="text-sm font-semibold truncate block">{sourceTitle(s)}</span>
                          )}
                          <p
                            className="text-[11px] text-slate-500 dark:text-zinc-400 truncate font-mono"
                            title={pathFull || url || undefined}
                          >
                            {pageDisplayForSource(s)}
                          </p>
                        </div>
                      </div>
                      <span
                        className="text-sm font-bold tabular-nums text-slate-800 dark:text-zinc-100 shrink-0"
                        title={formatPromptRelevanceTooltip(s.relevance_meta)}
                      >
                        {relPct != null ? `${relPct}%` : '—'}
                      </span>
                    </div>
                  </li>
                )
              })}
            </ul>
            {canExpand ? (
              <button
                type="button"
                onClick={() => setShow((s) => Math.min(s + MORE_STEP, sorted.length))}
                className="mt-5 w-full flex items-center justify-center gap-1.5 py-2.5 text-sm font-semibold text-sky-700 dark:text-sky-300 hover:bg-sky-50 dark:hover:bg-sky-950/30 rounded-xl transition-colors"
              >
                Mostrar más
                <IconChevronDown />
              </button>
            ) : sorted.length > INITIAL_SOURCE_ROWS ? (
              <button
                type="button"
                onClick={() => setShow(INITIAL_SOURCE_ROWS)}
                className="mt-5 w-full text-center text-xs font-semibold text-slate-500 hover:text-slate-800 dark:hover:text-zinc-200"
              >
                Ver menos
              </button>
            ) : null}
          </>
        )}
      </div>
    </section>
  )
}

const INITIAL_BRAND_ROWS = 5

/** Competidores del escaneo (visibilidad % y posición media; sin barra proporcional). */
export function PromptTopBrandsCard({ competitors, subtitle }) {
  const [show, setShow] = useState(INITIAL_BRAND_ROWS)
  const others = (competitors || []).filter((c) => !c?.is_own_brand)
  const sorted = [...others].sort((a, b) => {
    const va = a.visibility_pct != null ? Number(a.visibility_pct) : -1
    const vb = b.visibility_pct != null ? Number(b.visibility_pct) : -1
    return vb - va
  })
  const visible = sorted.slice(0, show)
  const canExpand = sorted.length > visible.length

  return (
    <section className="rounded-2xl border border-slate-200/90 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.06)] dark:border-white/10 dark:bg-zinc-900 h-full min-h-[320px] flex flex-col">
      <div className="flex items-start gap-3 px-5 pt-5 sm:px-6 border-b border-slate-100 dark:border-white/10 pb-4">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-violet-50 text-violet-600 dark:bg-violet-950/50 dark:text-violet-300">
          <IconTarget />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-base font-bold text-slate-900 dark:text-zinc-50">Otras marcas en el análisis</h2>
          {subtitle ? <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1 leading-snug">{subtitle}</p> : null}
        </div>
      </div>
      <div className="p-5 sm:p-6 flex-1 flex flex-col min-h-0">
        {sorted.length === 0 ? (
          <p className="text-sm text-slate-500 dark:text-zinc-400">
            No se detectaron competidores en este escaneo. En el próximo análisis pueden aparecer más marcas citadas
            por los modelos.
          </p>
        ) : (
          <>
            <ul className="flex-1 flex flex-col gap-3 sm:gap-4 min-h-[12rem] justify-between">
              {visible.map((c) => {
                const rank = sorted.indexOf(c) + 1
                const pct = c.visibility_pct != null ? Number(c.visibility_pct) : 0
                const dom = (c.domain || '').trim()
                const avg = c.avg_position != null && !Number.isNaN(Number(c.avg_position)) ? Number(c.avg_position) : null
                const letter = (c.name || '?')[0]
                return (
                  <li key={`${c.name}-${dom || ''}-${rank}`} className="min-w-0">
                    <div className="flex items-center justify-between gap-3 min-w-0 w-full">
                      <div className="flex items-center gap-2.5 min-w-0 flex-1">
                        <span className="text-xs font-bold text-slate-400 dark:text-zinc-500 tabular-nums w-6 shrink-0">
                          #{rank}
                        </span>
                        <span className="h-5 w-5 shrink-0 inline-flex items-center justify-center overflow-hidden rounded">
                          <FaviconWithFallbacks
                            hostOrUrl={dom}
                            size={20}
                            className="inline-flex h-5 w-5 items-center justify-center"
                            imgClassName="h-5 w-5 object-contain rounded"
                            fallback={
                              <span className="h-5 w-5 rounded-full bg-violet-100 dark:bg-violet-900/50 text-[9px] font-bold flex items-center justify-center text-violet-800 dark:text-violet-200">
                                {letter}
                              </span>
                            }
                          />
                        </span>
                        <span className="text-sm font-semibold text-slate-900 dark:text-zinc-100 truncate">
                          {c.name || '—'}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0 text-xs font-bold tabular-nums">
                        <span className="text-slate-800 dark:text-zinc-100">{Math.round(pct)}%</span>
                        {avg != null ? (
                          <span className="text-emerald-600 dark:text-emerald-400 font-semibold">Avg #{avg}</span>
                        ) : (
                          <span className="text-slate-400 font-normal">—</span>
                        )}
                      </div>
                    </div>
                  </li>
                )
              })}
            </ul>
            {canExpand ? (
              <button
                type="button"
                onClick={() => setShow((s) => Math.min(s + MORE_STEP, sorted.length))}
                className="mt-5 w-full flex items-center justify-center gap-1.5 py-2.5 text-sm font-semibold text-violet-700 dark:text-violet-300 hover:bg-violet-50 dark:hover:bg-violet-950/30 rounded-xl transition-colors"
              >
                Mostrar más
                <IconChevronDown />
              </button>
            ) : sorted.length > INITIAL_BRAND_ROWS ? (
              <button
                type="button"
                onClick={() => setShow(INITIAL_BRAND_ROWS)}
                className="mt-5 w-full text-center text-xs font-semibold text-slate-500 hover:text-slate-800 dark:hover:text-zinc-200"
              >
                Ver menos
              </button>
            ) : null}
          </>
        )}
      </div>
    </section>
  )
}

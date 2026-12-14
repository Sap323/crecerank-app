import { useState, useEffect, useLayoutEffect, useMemo, useId, useCallback, useRef } from 'react'
import { Link, useSearchParams, useLocation, useOutletContext, useNavigate } from 'react-router-dom'
import { setupPathOrTrialPayments } from '../utils/trialScanNav.js'
import {
  downloadAnalysisPdf,
  getPanel,
  providerLabels,
  providerQuickSummarySubtitles,
  getGa4Summary,
  disconnectGa4,
  startGa4OAuth,
  getGa4PropertyOptions,
  selectGa4Property,
} from '../api'
import { LlmProviderIcon } from '../components/LlmProviderIcon.jsx'
import { countByStatus } from '../utils/geoActionablesShared.js'
import { GeoTooltip, GeoTooltipTitle } from '../components/GeoTooltip.jsx'
import { RevealOnScroll } from '../components/RevealOnScroll.jsx'
import { useInViewOnce } from '../hooks/useInViewOnce.js'
import CompetitorsTable from '../components/CompetitorsTable.jsx'
import ArrowLink from '../components/ArrowLink.jsx'
import { PromptResultsByPromptTable } from '../components/PromptResultsByPromptTable.jsx'
import { DashboardTopRelevantSources } from '../components/PromptInsightCards.jsx'
import { buildCompetitorRows } from '../utils/competitors.js'
import { svgPointTooltipStyle } from '../utils/chartTooltip.js'
import { useI18n } from '../i18n/I18nContext.jsx'
import { useScanRunning } from '../ScanRunningContext.jsx'
import PageLoadingSplash from '../components/PageLoadingSplash.jsx'
import SecondaryPromptsComposer from '../components/SecondaryPromptsComposer.jsx'
import ScanSectionLoading from '../components/ScanSectionLoading.jsx'
import FastScanChartLoadingBar from '../components/FastScanChartLoadingBar.jsx'
import { scrollAppMainToTop } from '../utils/scrollAppMain.js'
import { readScanBundle, writeScanBundlePatch } from '../utils/scanBundleCache.js'
import { resolveSourcesScanId } from '../utils/resolveSourcesScanId.js'
import { useSourcesPanel, sourcesListFromPayload } from '../hooks/useSourcesPanel.js'
import { useAnalysisProviderCacheKey, useEffectiveViewProviders } from '../hooks/useAnalysisProviderCacheKey.js'
import { useAnalysisProvider } from '../context/AnalysisProviderContext.jsx'
import { usePromptSet } from '../context/PromptSetContext.jsx'
import {
  clampViewProvidersToScan,
  readStoredViewProviders,
  writeStoredViewProviders,
} from '../utils/analysisViewProvidersStorage.js'
import {
  byProviderFromVisiblePromptRows,
  filterPanelForViewProviders,
} from '../utils/filterPanelViewProviders.js'
import { AnalysisProviderMultiSelect } from '../components/AnalysisProviderMultiSelect.jsx'
import { mergeSourcesByUrl } from '../utils/mergeSourcesByUrl.js'
import { fastScanChartBarActive } from '../utils/fastScanChartBar.js'
import { isAdminPlanUser } from '../utils/adminScanProviders.js'
import {
  resolveNextAutoScanIso,
} from '../utils/nextAutoScan.js'
import {
  filterVisibilityHistoryByScanRange,
  fromScanOptions,
  latestCompletedScan,
} from '../utils/visibilityHistoryRange.js'
import OnboardingTour from '../components/OnboardingTour.jsx'
import { ONBOARDING_DASHBOARD_KEY, restartDashboardTourFromStorage } from '../utils/onboardingStorage.js'
import FaviconWithFallbacks from '../components/FaviconWithFallbacks.jsx'
import DashboardWhatChangedModal from '../components/DashboardWhatChangedModal.jsx'
import DashboardSimpleSummaryModal from '../components/DashboardSimpleSummaryModal.jsx'
import DashboardPromptSummaryModal, {
  PromptSummaryActions,
} from '../components/DashboardPromptSummaryModal.jsx'
import { downloadPromptSummaryCsv as downloadPromptSummaryCsvFile } from '../utils/promptSummaryCsv.js'
import Ga4TrafficChart from '../components/Ga4TrafficChart.jsx'
import {
  computeVisibilityVsPreviousAnalysis,
  DashboardKpiIcon,
  IconKpiBarChart,
  IconKpiTarget,
  IconKpiWave,
  providerMentionBadgeClasses,
  VisibilityDonut,
  VisibilityHistoryChart,
} from '../components/VisibilityCharts.jsx'

const DASHBOARD_TOUR_STEPS = [
  {
    selectors: '[data-onboarding="dashboard-visibility"]',
    titleKey: 'onboarding.dashboard.visibilityTitle',
    bodyKey: 'onboarding.dashboard.visibilityBody',
  },
  {
    selectors: '[data-onboarding="dashboard-quick-summary"]',
    titleKey: 'onboarding.dashboard.quickTitle',
    bodyKey: 'onboarding.dashboard.quickBody',
  },
  {
    selectors: '[data-onboarding="dashboard-sources"]',
    titleKey: 'onboarding.dashboard.sourcesTitle',
    bodyKey: 'onboarding.dashboard.sourcesBody',
  },
  {
    selectors: '[data-onboarding="dashboard-prompts-results"]',
    titleKey: 'onboarding.dashboard.promptsTitle',
    bodyKey: 'onboarding.dashboard.promptsBody',
  },
  {
    selectors: ['aside[data-onboarding="sidebar-desktop"]', 'button[data-onboarding="mobile-nav-trigger"]'],
    titleKey: 'onboarding.dashboard.sidebarTitle',
    bodyKey: 'onboarding.dashboard.sidebarBody',
  },
  {
    selectors: '[data-onboarding="dashboard-scan-toolbar"]',
    titleKey: 'onboarding.dashboard.scanTitle',
    bodyKey: 'onboarding.dashboard.scanBody',
  },
]

/** “Fuentes más relevantes”: no mostrar Corporativo ni Tu propia web (tipos del backend). */
const DASHBOARD_TOP_SOURCES_EXCLUDE_URL_CATEGORIES = ['corporate', 'own_brand']

function _formatDr(n) {
  if (n == null || Number.isNaN(Number(n))) return '—'
  const x = Number(n)
  return x % 1 === 0 ? String(Math.round(x)) : x.toFixed(1)
}

/** Eje X del histórico DR: mes abreviado según locale (p. ej. ene / Jan). */
function _drHistoryMonthShort(dateStr, localeTag) {
  if (!dateStr || typeof dateStr !== 'string') return '—'
  const head = dateStr.slice(0, 10)
  const isoMonth = head.length >= 7 ? `${head.slice(0, 7)}-01` : dateStr
  const d = new Date(isoMonth)
  if (Number.isNaN(d.getTime())) return head.length >= 7 ? head.slice(0, 7) : '—'
  return d.toLocaleDateString(localeTag, { month: 'short' })
}

function formatDashboardScanDate(iso, localeTag) {
  if (!iso) return ''
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return ''
    return d.toLocaleString(localeTag, {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    })
  } catch {
    return ''
  }
}

function formatIntLocale(n, localeTag) {
  if (n == null || Number.isNaN(Number(n))) return '—'
  return Number(n).toLocaleString(localeTag)
}

const SCAN_SELECT_CLASS =
  'crece-scan-select h-10 w-full truncate rounded-xl border border-gray-200 bg-white pl-3 pr-10 text-sm text-crece-ink shadow-sm dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-100'

function Ga4KpiYoY({ delta, localeTag, pctPoints = false, hint }) {
  if (delta == null || Number.isNaN(Number(delta))) return null
  const n = Number(delta)
  const isUp = n > 0
  const isDown = n < 0
  const absFormatted = pctPoints
    ? Math.abs(n).toLocaleString(localeTag, { minimumFractionDigits: 0, maximumFractionDigits: 1 })
    : formatIntLocale(Math.abs(n), localeTag)
  const signed = n === 0 ? absFormatted : `${isUp ? '+' : '−'}${absFormatted}`
  const tone = isUp
    ? 'text-emerald-700 dark:text-emerald-400'
    : isDown
      ? 'text-red-700 dark:text-red-400'
      : 'text-crece-muted dark:text-zinc-400'
  const arrow = isUp ? '↑' : isDown ? '↓' : '→'
  return (
    <p className={`mt-1 text-[11px] font-semibold tabular-nums leading-tight ${tone}`}>
      <span aria-hidden="true">{arrow}</span> {signed}
      {pctPoints ? <span className="font-medium"> pp</span> : null}
      {hint ? <span className="ml-1 font-normal text-crece-muted dark:text-zinc-500">{hint}</span> : null}
    </p>
  )
}

function _domainFromBrandUrl(url) {
  if (!url || typeof url !== 'string') return null
  try {
    const u = new URL(url.startsWith('http') ? url : `https://${url}`)
    return u.hostname.replace(/^www\./i, '') || null
  } catch {
    return null
  }
}

/** URL absoluta de una ruta GA4 usando la marca del panel (origen del sitio). */
function ga4PageFullUrl(brandUrl, pagePath) {
  const p = (pagePath || '').trim() || '/'
  if (/^https?:\/\//i.test(p)) return p
  const pathPart = p.startsWith('/') ? p : `/${p}`
  const b = (brandUrl || '').trim()
  if (!b) return pathPart
  try {
    const u = new URL(b.startsWith('http') ? b : `https://${b}`)
    return `${u.origin}${pathPart}`
  } catch {
    return pathPart
  }
}

/**
 * El enlace usa el host que midió GA4. La marca puede ser crecerank.com y las
 * vistas estar en app.crecerank.com: armar la URL con el origen de la marca abre un 404.
 */
function ga4PageHref(brandUrl, page) {
  const direct = typeof page?.url === 'string' ? page.url.trim() : ''
  if (/^https?:\/\//i.test(direct)) return direct
  const host = typeof page?.host === 'string' ? page.host.trim() : ''
  if (host && !/^\(/.test(host)) return ga4PageFullUrl(`https://${host}`, page?.path)
  return ga4PageFullUrl(brandUrl, page?.path)
}

function ga4PageDetail(page) {
  const href = typeof page?.url === 'string' ? page.url.trim() : ''
  if (/^https?:\/\//i.test(href)) return href.replace(/^https?:\/\//i, '').replace(/\/$/, '')
  const host = typeof page?.host === 'string' ? page.host.trim() : ''
  const path = (page?.path || '').trim()
  if (host && !/^\(/.test(host)) return `${host}${path.startsWith('/') ? path : `/${path}`}`.replace(/\/$/, '')
  return path
}

function ga4LlmLabel(t, llmKey, sessionSource) {
  const k = llmKey && typeof llmKey === 'string' ? llmKey : 'other'
  const ikey = `dashboard.ga4Source.${k}`
  const label = t(ikey)
  return label === ikey ? sessionSource || k : label
}

/** Mapea llm_key de GA4 al proveedor con logo en la app. */
function ga4LlmProvider(llmKey) {
  const map = {
    perplexity: 'perplexity',
    chatgpt: 'chatgpt',
    claude: 'claude',
    gemini: 'gemini',
    copilot_bing: 'copilot',
    ai_assistant: 'gemini',
    you_com: 'perplexity',
    phind: 'perplexity',
    poe: 'chatgpt',
    grok: 'chatgpt',
    deepseek: 'chatgpt',
    mistral: 'chatgpt',
    meta_ai: 'gemini',
    character_ai: 'chatgpt',
    kagi: 'perplexity',
    huggingface: 'chatgpt',
    cursor: 'chatgpt',
  }
  return map[llmKey] || 'chatgpt'
}

function Ga4LogoMark({ className }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <path fill="#F9AB00" d="M7 14h3v7H7z" />
      <path fill="#E37400" d="M11 9h3v12h-3z" />
      <path fill="#F9AB00" d="M15 4h3v17h-3z" opacity={0.85} />
    </svg>
  )
}

const DR_HISTORY_DISPLAY_MONTHS = 12

/** DR últimos 12 meses; eje Y desde 0 hasta el DR máximo del período (no desde el mínimo ni tope fijo 100) */
function AhrefsDrHistoryChart({ history }) {
  const { t, localeTag } = useI18n()
  const [hover, setHover] = useState(null)
  const [chartRef, chartActive, chartReduced] = useInViewOnce({ threshold: 0.12, rootMargin: '0px 0px -4% 0px' })

  if (!history?.length) {
    return <p className="text-sm text-crece-muted">{t('dashboard.drNoHistory')}</p>
  }
  const slice =
    history.length > DR_HISTORY_DISPLAY_MONTHS
      ? history.slice(-DR_HISTORY_DISPLAY_MONTHS)
      : history
  const nums = slice
    .map((h) => h.domain_rating)
    .filter((v) => v != null && !Number.isNaN(Number(v)))
    .map(Number)
  const dataMax = nums.length ? Math.max(...nums) : 0
  const axisMin = 0
  /** Tope del eje = DR más alto en este histórico (evitar /0 si no hay números) */
  const axisMax = dataMax > 0 ? dataMax : 1

  const plotH = 200
  const gridSteps = 5
  const tickValues = []
  for (let g = 0; g < gridSteps; g++) {
    const t = g / (gridSteps - 1)
    tickValues.push(axisMax * (1 - t) + axisMin * t)
  }

  return (
    <div ref={chartRef} className="select-none">
      <p className="text-sm font-medium text-crece-ink dark:text-zinc-100 mb-2">{t('dashboard.drHistoryTitle')}</p>
      <div
        className="min-h-[2.5rem] mb-1 text-center text-sm font-semibold text-crece-ink tabular-nums"
        aria-live="polite"
      >
        {hover != null ? (
          <>
            <span className="text-crece-muted font-normal">DR </span>
            {hover.dr != null ? _formatDr(hover.dr) : '—'}
            <span className="text-crece-muted font-normal text-xs ml-2">{hover.date}</span>
          </>
        ) : (
          <span className="text-crece-muted/70 font-normal text-xs">{t('dashboard.drHoverBars')}</span>
        )}
      </div>
      <div className="flex w-full min-w-0 items-end gap-2 sm:gap-3 pb-2">
        <div
          className="flex flex-col justify-between shrink-0 text-[10px] sm:text-xs text-crece-muted tabular-nums text-right pr-2 pt-0.5 pb-6 border-r border-gray-200 dark:border-zinc-600"
          style={{ height: plotH }}
        >
          {tickValues.map((tv, i) => (
            <span key={i}>{_formatDr(tv)}</span>
          ))}
        </div>
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="relative w-full" style={{ height: plotH }}>
            <div className="absolute inset-0 pointer-events-none" aria-hidden>
              {[0, 0.25, 0.5, 0.75, 1].map((f) => (
                <div
                  key={f}
                  className="absolute left-0 right-0 border-t border-gray-200 dark:border-zinc-600/80"
                  style={{ bottom: `${f * 100}%` }}
                />
              ))}
            </div>
            <div className="relative z-[1] flex h-full w-full min-w-0 items-stretch gap-2 sm:gap-2.5 px-0.5">
              {slice.map((h, i) => {
                const v = h.domain_rating
                const num = v != null && !Number.isNaN(Number(v)) ? Number(v) : null
                let barPx = 4
                if (num != null && axisMax > 0) {
                  barPx = Math.max(num > 0 ? 6 : 4, Math.round((num / axisMax) * plotH))
                }
                const dateLabel =
                  typeof h.date === 'string' ? _drHistoryMonthShort(h.date, localeTag) : '—'
                    return (
                  <div key={i} className="group flex min-w-0 flex-1 self-stretch">
                    <button
                      type="button"
                      className="flex h-full min-h-0 w-full min-w-0 flex-col justify-end items-stretch overflow-hidden rounded-t bg-transparent border-0 p-0 cursor-crosshair focus:outline-none focus-visible:ring-2 focus-visible:ring-crece-mint"
                      onMouseEnter={() => setHover({ dr: num, date: dateLabel })}
                      onMouseLeave={() => setHover(null)}
                      onFocus={() => setHover({ dr: num, date: dateLabel })}
                      onBlur={() => setHover(null)}
                      aria-label={`${dateLabel}, DR ${_formatDr(num)}`}
                    >
                      <div
                        className={`crece-dr-bar-inner w-full ${chartActive || chartReduced ? 'is-active' : ''}`}
                        style={{
                          animationDelay:
                            chartReduced || !chartActive ? '0ms' : `${i * 48}ms`,
                        }}
                      >
                        <div
                          className="w-full min-w-0 rounded-t bg-crece-mint shadow-sm motion-safe:transition-[transform,filter,box-shadow] motion-safe:duration-200 group-hover:brightness-110 group-hover:shadow-md group-hover:shadow-crece-mint/25"
                          style={{ height: `${barPx}px`, minHeight: num != null ? 6 : 4 }}
                        />
                      </div>
                    </button>
                  </div>
                )
              })}
            </div>
          </div>
          <div className="mt-1 flex w-full min-w-0 gap-2 sm:gap-2.5 px-0.5">
            {slice.map((h, i) => {
              const dateLabel =
                typeof h.date === 'string' ? _drHistoryMonthShort(h.date, localeTag) : '—'
              return (
                <div
                  key={i}
                  className="min-w-0 flex-1 text-center text-[8px] sm:text-[9px] leading-tight text-crece-muted capitalize motion-safe:transition-[opacity,transform] motion-safe:duration-500 motion-safe:ease-out"
                  style={{
                    opacity: chartActive || chartReduced ? 1 : 0,
                    transform: chartActive || chartReduced ? 'translateY(0)' : 'translateY(8px)',
                    transitionDelay: chartReduced ? '0ms' : `${140 + i * 42}ms`,
                  }}
                >
                  <span className="inline-block max-w-full break-words hyphens-auto">{dateLabel}</span>
                </div>
              )
            })}
          </div>
        </div>
      </div>
    </div>
  )
}

/** DR (0–100): mismo anillo mint y tipografía que `VisibilityDonut`. */
function DrColoredRing({ value }) {
  const { t } = useI18n()
  const [wrapRef, ringActive, ringReduced] = useInViewOnce({ threshold: 0.2 })
  const v = value != null && !Number.isNaN(Number(value)) ? Math.min(100, Math.max(0, Number(value))) : null
  const r = 52
  const c = 2 * Math.PI * r
  const pct = v == null ? 0 : v / 100
  const dash = c * pct
  const gap = c - dash

  const ringDrawn = ringActive || ringReduced

  return (
    <div
      ref={wrapRef}
      role="img"
      aria-label={v != null ? t('dashboard.drAria', { n: Math.round(v) }) : t('dashboard.drUnavailable')}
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
          DR
        </span>
        <span className="text-2xl sm:text-3xl font-bold text-crece-ink tabular-nums leading-tight mt-0.5">
          {v != null ? Math.round(v) : '—'}
        </span>
      </div>
    </div>
  )
}

/** Cuenta regresiva hasta el próximo análisis automático (vie/sáb/dom de noche, 01:00 Uruguay). */
function NextAutoScanCountdown({ iso }) {
  const { t } = useI18n()
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 30000)
    return () => window.clearInterval(id)
  }, [])
  const resolvedIso = iso
  if (!resolvedIso) return null
  const end = new Date(resolvedIso).getTime()
  if (Number.isNaN(end)) return null
  const ms = Math.max(0, end - now)
  const totalMins = Math.max(1, Math.ceil(ms / 60000))
  const days = Math.floor(totalMins / (60 * 24))
  const hours = Math.floor((totalMins % (60 * 24)) / 60)
  const mins = totalMins % 60
  const extraHours = hours > 0 ? t('dashboard.nextAutoExtraHours', { hours }) : ''
  let line
  if (days >= 1) {
    line =
      days === 1
        ? t('dashboard.nextAutoOneDay', { extraHours })
        : t('dashboard.nextAutoManyDays', { days, extraHours })
  } else if (hours >= 1) {
    line = t('dashboard.nextAutoHours', {
      hours,
      minsPart: mins > 0 ? t('dashboard.nextAutoMinsPart', { mins }) : '',
    })
  } else {
    line = t('dashboard.nextAutoMins', { mins })
  }
  return (
    <p className="text-xs text-crece-muted text-right leading-snug max-w-[280px] ml-auto" title={t('dashboard.nextAutoTitle')}>
      {line}
    </p>
  )
}

function formatScanDateLabel(startedAt, localeTag, fallback) {
  if (startedAt) {
    try {
      return new Date(startedAt).toLocaleString(localeTag, {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    } catch {
      /* ignore */
    }
  }
  return fallback
}

function formatScanDayLabel(startedAt, localeTag, fallback = '—') {
  if (startedAt) {
    try {
      return new Date(startedAt).toLocaleDateString(localeTag, {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      })
    } catch {
      /* ignore */
    }
  }
  return fallback
}

function formatScanOptionLabel(startedAt, visibilityPct, localeTag, noDateLabel) {
  const dateStr = formatScanDateLabel(startedAt, localeTag, noDateLabel)
  const v =
    visibilityPct != null && !Number.isNaN(Number(visibilityPct))
      ? `${Number(visibilityPct) % 1 === 0 ? Math.round(Number(visibilityPct)) : Number(visibilityPct).toFixed(1)}%`
      : '—'
  return `${dateStr} · ${v}`
}

/** Tutorial para casos de visibilidad 0%. */
const ZERO_VISIBILITY_TUTORIAL_EMBED =
  import.meta.env.VITE_ZERO_VISIBILITY_TUTORIAL_EMBED ||
  'https://www.youtube.com/embed/x3qiSPrITzw'
const ZERO_VISIBILITY_HELP_WA =
  'https://wa.me/59898579157?text=' + encodeURIComponent('Ayudame a mejorar mi visibilidad IA')
const ZERO_VISIBILITY_DISMISSED_ONCE_KEY = 'crece_zero_vis_dismissed_once_v1'

/** SEO Ahrefs: oculto temporalmente en UI (reactivar cuando quieras). */
const SHOW_SEO_SECTION = false

/** Ideas del plan de contenidos (mismo máximo que el backend). */
const CONTENT_RECOMMENDATIONS_COUNT = 10

/** Mostrar bloque SEO solo si hay señal útil (p. ej. DR &gt; 0 o keywords Top 50); ocultar si solo error / vacío. */
function dashboardSeoSectionHasSignal(ahrefs) {
  if (!ahrefs || typeof ahrefs !== 'object') return false
  if (!ahrefs.configured) return true
  if (ahrefs.error || ahrefs.pending_refresh) return true
  const ks = ahrefs.keyword_stats
  if (!ks || typeof ks !== 'object') return false
  const apiErr = ks.api_error
  if (apiErr != null && String(apiErr).trim()) return false
  const drN = Number(ahrefs.domain_rating)
  const t50 = Number(ks.top50_keywords_total)
  const kwLen = Array.isArray(ks.non_branded_keywords) ? ks.non_branded_keywords.length : 0
  const hasDr = Number.isFinite(drN) && drN > 0
  const hasKw = (Number.isFinite(t50) && t50 > 0) || kwLen > 0
  return hasDr || hasKw
}

const GA4_DATE_INPUT_CLASS =
  'rounded-lg border border-black/10 bg-white/90 px-2 py-1.5 text-sm text-crece-ink shadow-sm ring-1 ring-black/5 focus:border-crece-mint focus:outline-none focus:ring-crece-mint/40 dark:border-white/10 dark:bg-zinc-800/80 dark:text-zinc-100 dark:ring-white/10'

/** px-3 / py-2 con un 15% más de aire alrededor del texto. */
const GA4_PICKER_SELECT_CLASS =
  'crece-scan-select h-10 w-[min(100%,14rem)] truncate rounded-xl border border-black/10 bg-white py-[0.575rem] pl-[0.8625rem] pr-[2.875rem] text-sm text-crece-ink shadow-sm focus:outline-none focus:ring-2 focus:ring-orange-400/35 disabled:opacity-50 dark:border-white/12 dark:bg-zinc-900 dark:text-zinc-100'

function ga4DefaultDateRange() {
  const end = new Date()
  const start = new Date()
  start.setDate(start.getDate() - 30)
  return {
    startDate: start.toISOString().slice(0, 10),
    endDate: end.toISOString().slice(0, 10),
  }
}

/** Tipografía GA4: solo el h2 principal es título; el resto usa text-sm. */
const GA4_HEADING_CLASS =
  'min-w-0 text-lg font-semibold leading-tight text-crece-ink dark:text-zinc-100 text-balance sm:text-xl'
const GA4_BODY_SM = 'text-sm'
const GA4_KPI_VALUE_CLASS = 'text-xl sm:text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100'
const GA4_LABEL_CLASS = `${GA4_BODY_SM} font-semibold uppercase tracking-wide text-crece-muted dark:text-zinc-400`
const GA4_MUTED_CLASS = `${GA4_BODY_SM} text-crece-muted dark:text-zinc-400`

function sortGa4Accounts(accounts, localeTag) {
  const collator = new Intl.Collator(localeTag || 'es', { sensitivity: 'base' })
  return [...(accounts || [])]
    .map((a) => ({
      ...a,
      properties: [...(a.properties || [])].sort((x, y) => collator.compare(x.name || '', y.name || '')),
    }))
    .sort((a, b) => collator.compare(a.name || '', b.name || ''))
}

const GA4_OAUTH_ERR_KEY = {
  invalid_state: 'dashboard.ga4ErrInvalidState',
  forbidden: 'dashboard.ga4ErrForbidden',
  admin_only: 'dashboard.ga4ErrAdminOnly',
  server_config: 'dashboard.ga4ErrServerConfig',
  token_exchange: 'dashboard.ga4ErrTokenExchange',
  no_refresh_token: 'dashboard.ga4ErrNoRefresh',
  no_property: 'dashboard.ga4ErrNoProperty',
  access_denied: 'dashboard.ga4ErrAccessDenied',
  not_authenticated: 'dashboard.ga4ErrNotAuthenticated',
}

function ga4OAuthErrorLabel(t, code) {
  const k = GA4_OAUTH_ERR_KEY[code]
  if (k) return t(k)
  return t('dashboard.ga4ErrGeneric')
}

/** Incluye el análisis en curso en la gráfica (el historial del API solo trae scans terminados). */
function historyWithCurrentVisibility(history, { scanId, startedAt, visibilityPct }) {
  const hist = Array.isArray(history) ? history.map((p) => ({ ...p })) : []
  if (!scanId || visibilityPct == null || Number.isNaN(Number(visibilityPct))) return hist
  const point = {
    scan_id: scanId,
    started_at: startedAt || null,
    visibility_pct: Math.round(Number(visibilityPct) * 10) / 10,
  }
  const idx = hist.findIndex((p) => p.scan_id === scanId)
  if (idx >= 0) hist[idx] = { ...hist[idx], ...point }
  else hist.push(point)
  return hist
}

export default function Dashboard() {
  const { user } = useOutletContext() || {}
  const { scanRunning: ctxScanRunning } = useScanRunning()
  const { t, locale, localeTag } = useI18n()
  const navigate = useNavigate()
  const [data, setData] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [zeroVisModalOpen, setZeroVisModalOpen] = useState(false)
  const [whatChangedOpen, setWhatChangedOpen] = useState(false)
  const [simpleSummaryOpen, setSimpleSummaryOpen] = useState(false)
  const [pdfBusy, setPdfBusy] = useState(false)
  const [pdfError, setPdfError] = useState('')
  const [promptSummaryOpen, setPromptSummaryOpen] = useState(false)
  const dashboardKpiStackRef = useRef(null)
  const [dashboardKpiStackPx, setDashboardKpiStackPx] = useState(null)
  const [chartBarNow, setChartBarNow] = useState(() => Date.now())
  const chartBarFallbackIsoRef = useRef(null)
  const hadScanLiveRef = useRef(false)
  const [sortBy, setSortBy] = useState('visibility')
  const [sortDesc, setSortDesc] = useState(true)
  const [searchParams, setSearchParams] = useSearchParams()
  const [manualDashboardTour, setManualDashboardTour] = useState(false)
  const location = useLocation()
  const selectedScanId = searchParams.get('scan_id')?.trim() || null
  const selectedFromScanIdRaw = searchParams.get('from_scan_id')?.trim() || null
  const canPickScanPeriod = isAdminPlanUser(user)
  const selectedFromScanId = canPickScanPeriod ? selectedFromScanIdRaw : null

  useLayoutEffect(() => {
    scrollAppMainToTop('auto')
  }, [])
  const providerCacheKey = useAnalysisProviderCacheKey(selectedScanId)
  const {
    enabled: analysisProviderEnabled,
    activeBrandId,
    viewProviders,
    setViewProviders,
    setScanViewProviders,
  } = useAnalysisProvider()
  const { enabled: promptSetEnabled, promptSet, setPromptSet } = usePromptSet()

  const onScanSelectChange = (scanId) => {
    const next = new URLSearchParams(searchParams)
    next.delete('tour')
    if (scanId) next.set('scan_id', scanId)
    else next.delete('scan_id')
    if (!canPickScanPeriod) next.delete('from_scan_id')
    setSearchParams(next, { replace: true })
  }

  const onFromScanSelectChange = (scanId) => {
    const next = new URLSearchParams(searchParams)
    next.delete('tour')
    if (scanId) next.set('from_scan_id', scanId)
    else next.delete('from_scan_id')
    setSearchParams(next, { replace: true })
  }

  useEffect(() => {
    if (searchParams.get('tour') !== '1') return
    restartDashboardTourFromStorage()
    setManualDashboardTour(true)
    const next = new URLSearchParams(searchParams)
    next.delete('tour')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams])

  const [ga4State, setGa4State] = useState({ loading: true, data: null, err: null })
  const [ga4OAuthBanner, setGa4OAuthBanner] = useState(null)
  const [gscConnectResult, setGscConnectResult] = useState('')
  const [ga4Disconnecting, setGa4Disconnecting] = useState(false)
  const [ga4PickerAccounts, setGa4PickerAccounts] = useState([])
  const [ga4PickerLoading, setGa4PickerLoading] = useState(false)
  const [ga4PickerErr, setGa4PickerErr] = useState(null)
  const [ga4PickerAccountId, setGa4PickerAccountId] = useState('')
  const [ga4PickerPropertyId, setGa4PickerPropertyId] = useState('')
  const [ga4PickerSaving, setGa4PickerSaving] = useState(false)
  const [ga4PickerFeedback, setGa4PickerFeedback] = useState(null)
  const defaultGa4Range = ga4DefaultDateRange()
  const [ga4StartDate, setGa4StartDate] = useState(defaultGa4Range.startDate)
  const [ga4EndDate, setGa4EndDate] = useState(defaultGa4Range.endDate)
  const [ga4StartDraft, setGa4StartDraft] = useState(defaultGa4Range.startDate)
  const [ga4EndDraft, setGa4EndDraft] = useState(defaultGa4Range.endDate)
  const [ga4MetricsRefreshing, setGa4MetricsRefreshing] = useState(false)
  const ga4RangeRef = useRef(defaultGa4Range)
  ga4RangeRef.current = { startDate: ga4StartDate, endDate: ga4EndDate }

  const showGa4Connect =
    !ga4State.loading && !ga4State.err && ga4State.data && !ga4State.data.connected

  const loadGa4 = useCallback((range, { soft = false } = {}) => {
    const startDate = range?.startDate ?? ga4RangeRef.current.startDate
    const endDate = range?.endDate ?? ga4RangeRef.current.endDate
    if (soft) {
      setGa4MetricsRefreshing(true)
    } else {
      setGa4State((s) => ({ ...s, loading: true, err: null }))
    }
    return getGa4Summary({ startDate, endDate })
      .then((d) => {
        setGa4State({ loading: false, data: d, err: null })
        setGa4MetricsRefreshing(false)
      })
      .catch((e) => {
        setGa4MetricsRefreshing(false)
        const msg = e?.message || t('dashboard.loadPanelError')
        if (soft) {
          setGa4State((s) => ({ ...s, err: msg }))
        } else {
          setGa4State({ loading: false, data: null, err: msg })
        }
      })
  }, [t])

  const commitGa4StartDate = useCallback(() => {
    const nextStart = ga4StartDraft
    if (!nextStart || nextStart > ga4EndDate || nextStart === ga4StartDate) {
      setGa4StartDraft(ga4StartDate)
      return
    }
    setGa4StartDate(nextStart)
    loadGa4({ startDate: nextStart, endDate: ga4EndDate }, { soft: true })
  }, [ga4StartDraft, ga4EndDate, ga4StartDate, loadGa4])

  const commitGa4EndDate = useCallback(() => {
    const nextEnd = ga4EndDraft
    const today = new Date().toISOString().slice(0, 10)
    if (!nextEnd || nextEnd < ga4StartDate || nextEnd > today || nextEnd === ga4EndDate) {
      setGa4EndDraft(ga4EndDate)
      return
    }
    setGa4EndDate(nextEnd)
    loadGa4({ startDate: ga4StartDate, endDate: nextEnd }, { soft: true })
  }, [ga4EndDraft, ga4StartDate, ga4EndDate, loadGa4])

  useEffect(() => {
    setGa4StartDraft(ga4StartDate)
    setGa4EndDraft(ga4EndDate)
  }, [ga4StartDate, ga4EndDate])

  useEffect(() => {
    loadGa4(ga4RangeRef.current, { soft: false })
    const onBrand = () => {
      setGscConnectResult('')
      loadGa4(ga4RangeRef.current, { soft: false })
    }
    window.addEventListener('crece-brand-config-changed', onBrand)
    return () => window.removeEventListener('crece-brand-config-changed', onBrand)
  }, [loadGa4])

  useEffect(() => {
    const ga4c = searchParams.get('ga4')
    const ga4e = searchParams.get('ga4_error')
    if (!ga4c && !ga4e) return
    const next = new URLSearchParams(searchParams)
    const gsc = searchParams.get('gsc')
    next.delete('ga4')
    next.delete('ga4_error')
    next.delete('gsc')
    setSearchParams(next, { replace: true })
    if (ga4e) setGa4OAuthBanner({ kind: 'err', code: ga4e })
    else if (ga4c === 'connected') {
      setGscConnectResult(gsc || '')
      void loadGa4()
    }
  }, [searchParams, setSearchParams, loadGa4])

  useEffect(() => {
    if (!ga4State.data?.connected) {
      setGa4PickerAccounts([])
      setGa4PickerAccountId('')
      setGa4PickerPropertyId('')
      setGa4PickerErr(null)
      return
    }
    let cancelled = false
    setGa4PickerLoading(true)
    setGa4PickerErr(null)
    getGa4PropertyOptions()
      .then((d) => {
        if (cancelled) return
        const accs = sortGa4Accounts(Array.isArray(d.accounts) ? d.accounts : [], localeTag)
        setGa4PickerAccounts(accs)
        const curP = d.current_property_id ? String(d.current_property_id) : ''
        const curA = d.current_account_id ? String(d.current_account_id) : ''
        let accId = ''
        if (curA && accs.some((a) => a.id === curA)) accId = curA
        else if (curP) {
          const parent = accs.find((a) => (a.properties || []).some((p) => p.id === curP))
          accId = parent?.id || ''
        }
        if (!accId && accs[0]) accId = accs[0].id
        setGa4PickerAccountId(accId)
        const props = accs.find((a) => a.id === accId)?.properties || []
        if (curP && props.some((p) => p.id === curP)) setGa4PickerPropertyId(curP)
        else if (props[0]) setGa4PickerPropertyId(props[0].id)
        else setGa4PickerPropertyId('')
      })
      .catch((e) => {
        if (!cancelled) setGa4PickerErr(e?.message || t('dashboard.ga4PickerLoadError'))
      })
      .finally(() => {
        if (!cancelled) setGa4PickerLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [
    ga4State.data?.connected,
    ga4State.data?.ga4_property_id,
    ga4State.data?.ga4_account_id,
    localeTag,
    t,
  ])

  const ga4PropertiesForAccount = useMemo(() => {
    const a = ga4PickerAccounts.find((x) => x.id === ga4PickerAccountId)
    return a?.properties || []
  }, [ga4PickerAccounts, ga4PickerAccountId])

  const scanRunning = Boolean(data?.scan_running || ctxScanRunning)
  const effectiveViewProviders = useEffectiveViewProviders(selectedScanId)
  const panelViewProviders = effectiveViewProviders.length > 0 ? effectiveViewProviders : null

  useEffect(() => {
    if (!activeBrandId) return
    const stored = readStoredViewProviders(activeBrandId, selectedScanId)
    setViewProviders(stored)
  }, [activeBrandId, selectedScanId, setViewProviders])

  useEffect(() => {
    const scanProvidersFromPanel = data?.scan_providers || data?.providers
    if (!activeBrandId || !Array.isArray(scanProvidersFromPanel) || scanProvidersFromPanel.length === 0) {
      return
    }
    const scanList = scanProvidersFromPanel.filter(Boolean)
    setScanViewProviders(scanList)
    setViewProviders((current) => {
      const source = current.length > 0 ? current : readStoredViewProviders(activeBrandId, selectedScanId)
      const clamped = clampViewProvidersToScan(source, scanList)
      if (clamped.length === (current.length > 0 ? current.length : 0) && clamped.every((p, i) => p === current[i])) {
        return current
      }
      if (clamped.length !== source.length || clamped.some((p, i) => p !== source[i])) {
        writeStoredViewProviders(activeBrandId, selectedScanId, clamped)
      }
      return clamped
    })
  }, [
    activeBrandId,
    selectedScanId,
    data?.scan_providers,
    data?.providers,
    data?.scan_id,
    setScanViewProviders,
    setViewProviders,
  ])

  const sourcesScanId = (() => {
    const prog = data?.progressive && typeof data.progressive === 'object' ? data.progressive : {}
    const holdUntilCompetitors = Boolean(
      data?.scan_live && !prog.competitors_ready && !prog.sources_ready,
    )
    if (holdUntilCompetitors) return undefined
    return resolveSourcesScanId(selectedScanId, data, loading, providerCacheKey)
  })()
  const sourcesReloadToken = `${data?.scan_id || ''}:${data?.scan_live ? 'live' : 'done'}:${data?.progressive?.sources_ready ? '1' : '0'}`
  const { payload: sourcesPayload, loading: sourcesLoading } = useSourcesPanel(
    sourcesScanId,
    sourcesReloadToken,
    providerCacheKey,
  )
  const dashboardSources = useMemo(
    () => sourcesListFromPayload(sourcesPayload),
    [sourcesPayload],
  )

  useLayoutEffect(() => {
    let cancelled = false
    const timeout = setTimeout(() => {
      if (!cancelled) setLoading(false)
    }, 30000)

    const cached = readScanBundle(selectedScanId, providerCacheKey)
    if (cached?.panel && !cached.panel.scan_live) {
      setData(cached.panel)
      setLoadError(null)
      setLoading(false)
    } else if (panelViewProviders?.length) {
      const allCached = readScanBundle(selectedScanId, '__all__')
      const scanProv = allCached?.panel?.scan_providers || allCached?.panel?.providers || []
      if (allCached?.panel && scanProv.length > panelViewProviders.length) {
        setData(filterPanelForViewProviders(allCached.panel, panelViewProviders, scanProv))
        setLoadError(null)
        setLoading(false)
      } else {
        setLoading(true)
      }
    } else {
      setLoading(true)
    }

    setLoadError(null)
    getPanel(selectedScanId, panelViewProviders)
      .then((d) => {
        if (!cancelled) {
          setLoadError(null)
          setData(d || null)
          writeScanBundlePatch(selectedScanId, { panel: d }, providerCacheKey)
          if (!panelViewProviders?.length) {
            writeScanBundlePatch(selectedScanId, { panel: d }, '__all__')
          }
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setData(null)
          setLoadError(e?.message || t('dashboard.loadPanelError'))
        }
      })
      .finally(() => {
        clearTimeout(timeout)
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
      clearTimeout(timeout)
    }
  }, [selectedScanId, providerCacheKey, panelViewProviders, promptSet, t])

  useEffect(() => {
    if (!data?.prompt_recalc_busy) return undefined
    const id = window.setInterval(() => {
      if (document.visibilityState === 'hidden') return
      getPanel(selectedScanId, panelViewProviders)
        .then((d) => {
          setData(d || null)
          writeScanBundlePatch(selectedScanId, { panel: d }, providerCacheKey)
        })
        .catch(() => {})
    }, 3500)
    return () => window.clearInterval(id)
  }, [data?.prompt_recalc_busy, selectedScanId, panelViewProviders, providerCacheKey])

  useEffect(() => {
    const reload = () => {
      const cached = readScanBundle(selectedScanId, providerCacheKey)
      if (cached?.panel) {
        setData(cached.panel)
        setLoading(false)
      }
      getPanel(selectedScanId, panelViewProviders)
        .then((d) => {
          setData(d || null)
          writeScanBundlePatch(selectedScanId, { panel: d }, providerCacheKey)
        })
        .catch(() => {})
    }
    window.addEventListener('crece-brand-config-changed', reload)
    return () => {
      window.removeEventListener('crece-brand-config-changed', reload)
    }
  }, [selectedScanId, providerCacheKey, promptSet, panelViewProviders])

  useEffect(() => {
    if (!scanRunning && !data?.scan_live) return undefined
    const ms = data?.scan_live ? 2500 : 8000
    const id = setInterval(() => {
      getPanel(selectedScanId, panelViewProviders)
        .then((d) => {
          setData(d || null)
          writeScanBundlePatch(selectedScanId, { panel: d }, providerCacheKey)
        })
        .catch(() => {})
    }, ms)
    return () => clearInterval(id)
  }, [scanRunning, data?.scan_live, selectedScanId, providerCacheKey, promptSet, panelViewProviders])

  useEffect(() => {
    if (data?.scan_live) {
      hadScanLiveRef.current = true
      return undefined
    }
    if (!hadScanLiveRef.current) return undefined
    hadScanLiveRef.current = false
    let cancelled = false
    let pulls = 0
    const pull = () => {
      getPanel(selectedScanId, panelViewProviders)
        .then((d) => {
          if (cancelled) return
          setData(d || null)
          writeScanBundlePatch(selectedScanId, { panel: d }, providerCacheKey)
        })
        .catch(() => {})
    }
    pull()
    const id = window.setInterval(() => {
      pulls += 1
      pull()
      if (pulls >= 8) window.clearInterval(id)
    }, 3500)
    return () => {
      cancelled = true
      window.clearInterval(id)
    }
  }, [data?.scan_live, selectedScanId, providerCacheKey, promptSet, panelViewProviders])

  useEffect(() => {
    if (!data?.scan_live) return undefined
    const id = window.setInterval(() => setChartBarNow(Date.now()), 250)
    return () => window.clearInterval(id)
  }, [data?.scan_live, data?.scan_id])

  useEffect(() => {
    if (location.hash !== '#geo-accionables' && location.hash !== '#geo-recomendaciones') return
    if (loading) return
    const sid = data?.scan_id
    const target = sid ? `/accionables-geo?scan_id=${encodeURIComponent(sid)}` : '/accionables-geo'
    navigate(target, { replace: true })
  }, [location.hash, loading, data?.scan_id, navigate])

  useEffect(() => {
    const sid = data?.scan_id
    const show = data?.summary?.zero_visibility_tutorial
    if (!sid || !show) {
      setZeroVisModalOpen(false)
      return
    }
    try {
      if (localStorage.getItem(ZERO_VISIBILITY_DISMISSED_ONCE_KEY) === '1') {
        setZeroVisModalOpen(false)
        return
      }
    } catch {
      /* storage bloqueado */
    }
    setZeroVisModalOpen(true)
  }, [data?.scan_id, data?.summary?.zero_visibility_tutorial])

  const dismissZeroVisibilityModal = () => {
    try {
      localStorage.setItem(ZERO_VISIBILITY_DISMISSED_ONCE_KEY, '1')
    } catch {
      /* */
    }
    setZeroVisModalOpen(false)
  }

  const toggleSort = (key) => {
    if (sortBy === key) setSortDesc((d) => !d)
    else setSortBy(key)
  }

  const competitorRows = useMemo(() => buildCompetitorRows(data, sortBy, sortDesc), [data, sortBy, sortDesc])
  const showDashboardOnboarding = Boolean(user) && user?.plan === 'prueba'
  const dashboardTourEnabled = Boolean(user) && (manualDashboardTour || showDashboardOnboarding)
  const scanLive = Boolean(data?.scan_live)
  const progressive = data?.progressive && typeof data.progressive === 'object' ? data.progressive : {}
  const pendingProviders = Array.isArray(progressive.pending_providers) ? progressive.pending_providers : []
  const competitorsReady = !scanLive || Boolean(progressive.competitors_ready)
  const sourcesReady = !scanLive || Boolean(progressive.sources_ready)
  const cloroReady = !scanLive || Boolean(progressive.cloro_done)
  const waitingProgressiveSources =
    dashboardSources.length === 0 &&
    Object.prototype.hasOwnProperty.call(progressive, 'sources_ready') &&
    !progressive.sources_ready
  const sourcesCardLoading =
    (dashboardSources.length === 0 && Boolean(scanLive)) ||
    (sourcesLoading && dashboardSources.length === 0) ||
    (Boolean(sourcesPayload?.sources_rebuilding) && dashboardSources.length === 0) ||
    waitingProgressiveSources
  if (scanLive) {
    const liveKey = data?.scan_id || 'live'
    if (chartBarFallbackIsoRef.current?.key !== liveKey) {
      chartBarFallbackIsoRef.current = {
        key: liveKey,
        iso: data?.scan_started_at || new Date().toISOString(),
      }
    }
  } else {
    chartBarFallbackIsoRef.current = null
  }
  const chartBarStartedAt = data?.scan_started_at || (scanLive ? chartBarFallbackIsoRef.current?.iso : null)
  const hideVisibilityHistoryChart = fastScanChartBarActive(scanLive, chartBarStartedAt, chartBarNow)
  /** Total de URLs únicas citadas en el análisis (misma deduplicación que la página Fuentes). */
  const sourcesUrlCount = useMemo(() => {
    const merged = mergeSourcesByUrl(dashboardSources)
    return merged.length > 0 ? merged.length : null
  }, [dashboardSources])

  /** Resumen GEO para tarjetas en “Resumen rápido” (detalle completo en /accionables-geo). */
  const geoQuickSnapshot = useMemo(() => {
    const geo = data?.geo_recommendations
    if (!geo || typeof geo !== 'object') return null
    const checks = Array.isArray(geo.checks) ? geo.checks : []
    const overallRaw = geo.audit_summary?.overall
    const overall =
      overallRaw != null && !Number.isNaN(Number(overallRaw)) ? Math.round(Number(overallRaw)) : null
    const st = countByStatus(checks)
    return {
      auditScore: overall,
      total: checks.length,
      ok: st.pass,
      review: st.warn,
      pending: st.fail + st.unknown,
    }
  }, [data?.geo_recommendations])

  const visibilityVsPrevious = useMemo(() => {
    const raw = computeVisibilityVsPreviousAnalysis({
      visibilityHistory: data?.visibility_history,
      currentPct: data?.visibility_pct,
      currentScanId: data?.scan_id,
      scanStartedIso: data?.scan_started_at,
      previousScanId: selectedFromScanId || undefined,
    })
    if (!raw) return null
    const fmtPct = (n) =>
      Number(n).toLocaleString(localeTag, { minimumFractionDigits: 1, maximumFractionDigits: 1 })
    return { ...raw, prevLabel: fmtPct(raw.prev), nowLabel: fmtPct(raw.now) }
  }, [
    data?.visibility_history,
    data?.visibility_pct,
    data?.scan_id,
    data?.scan_started_at,
    selectedFromScanId,
    localeTag,
  ])
  const usedSelectedFrom =
    Boolean(selectedFromScanId) && visibilityVsPrevious?.previousScanId === selectedFromScanId
  const visibilityVsPreviousLine = visibilityVsPrevious
    ? usedSelectedFrom
      ? t('dashboard.vsSelectedAnalysisLine', {
          date: formatScanDayLabel(visibilityVsPrevious.previousStartedAt, localeTag),
          delta: visibilityVsPrevious.deltaLabel,
        })
      : t('dashboard.vsPreviousAnalysisLine', { delta: visibilityVsPrevious.deltaLabel })
    : ''
  const visibilityVsPreviousSub = visibilityVsPrevious
    ? t('dashboard.vsPreviousAnalysisSub', {
        prev: visibilityVsPrevious.prevLabel,
        now: visibilityVsPrevious.nowLabel,
      })
    : ''
  const visibilityHistoryChartPoints = useMemo(() => {
    const withCurrent = historyWithCurrentVisibility(data?.visibility_history, {
      scanId: data?.scan_id,
      startedAt: data?.scan_started_at,
      visibilityPct: data?.visibility_pct,
    })
    if (!selectedFromScanId || selectedFromScanId === (selectedScanId || data?.scan_id)) return withCurrent
    if (!withCurrent.some((p) => p?.scan_id === selectedFromScanId)) return withCurrent
    return filterVisibilityHistoryByScanRange(
      withCurrent,
      selectedFromScanId,
      selectedScanId || data?.scan_id,
    )
  }, [
    data?.visibility_history,
    data?.scan_id,
    data?.scan_started_at,
    data?.visibility_pct,
    selectedFromScanId,
    selectedScanId,
  ])
  const dashboardPreviewRowCount = 5
  const competitorsAllHref = data?.scan_id
    ? `/competidores?scan_id=${encodeURIComponent(data.scan_id)}`
    : '/competidores'

  useLayoutEffect(() => {
    const el = dashboardKpiStackRef.current
    if (!el) return undefined
    const measure = () => {
      const h = Math.round(el.getBoundingClientRect().height)
      if (h > 48) setDashboardKpiStackPx(h)
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [
    data?.summary?.avg_position,
    data?.summary?.prompts_with_mention,
    data?.summary?.total_prompts,
    sourcesUrlCount,
    sourcesLoading,
    loading,
    scanLive,
    cloroReady,
    sourcesReady,
  ])

  const panelSet = data?.prompt_set === 'secondary' ? 'secondary' : data ? 'primary' : null
  const awaitingPromptSet = Boolean(data) && promptSetEnabled && panelSet !== promptSet
  if (loading || awaitingPromptSet) {
    return (
      <PageLoadingSplash
        ariaLabel={t('dashboard.loadingAria')}
        title={t('dashboard.loadingTitle')}
        quipIntervalMs={5600}
      />
    )
  }
  if (!data && loadError) {
    return (
      <div className="max-w-xl mx-auto py-8 px-4 space-y-3">
        <p className="text-crece-ink dark:text-zinc-100 font-semibold">{t('dashboard.loadErrorTitle')}</p>
        <p className="text-sm text-crece-muted whitespace-pre-wrap break-words">{loadError}</p>
        {loadError.toLowerCase().includes('column') ||
        loadError.toLowerCase().includes('ahrefs_cache') ||
        loadError.toLowerCase().includes('undefinedcolumn') ? (
          <p className="text-sm text-amber-800 dark:text-amber-200/90 bg-amber-50 dark:bg-amber-950/40 border border-amber-200/80 dark:border-amber-500/30 rounded-xl p-3">
            {t('dashboard.loadErrorMigrateBefore')}
            <code className="text-xs bg-white/80 dark:bg-black/30 px-1 rounded">alembic upgrade head</code>
            {t('dashboard.loadErrorMigrateAfter')}
          </p>
        ) : null}
        {loadError.includes('401') || loadError.toLowerCase().includes('not authenticated') ? (
          <p className="text-sm text-crece-muted">{t('dashboard.loadErrorTryLogin')}</p>
        ) : null}
        <Link to={setupPathOrTrialPayments(user)} className="inline-block text-sm font-semibold text-crece-ink underline">
          {t('dashboard.goToSetup')}
        </Link>
      </div>
    )
  }
  if (!data) {
    return (
      <PageLoadingSplash
        ariaLabel={t('dashboard.loadingAria')}
        title={t('dashboard.loadingTitle')}
        quipIntervalMs={5600}
      />
    )
  }

  const {
    visibility_pct,
    summary,
    results_by_prompt,
    providers,
    ahrefs,
    scan_started_at: scanStartedAt,
    brand_display_name: brandDisplayNameApi,
    brand_url: brandUrlApi,
    completed_scans_select: completedScansSelect,
    next_auto_scan_at: nextAutoScanAt,
  } = data

  // Los prompts borrados no se listan en resultados por prompt (viven en /prompts → Borrados).
  // Si el prompt cambió de set, el panel ya no lo trae. Si entró a este set y este análisis
  // todavía no lo corrió, se muestra como pendiente.
  const resultsByPromptMeasured = (results_by_prompt || []).filter((r) => !r?.deleted)
  const scanOptions = Array.isArray(completedScansSelect) ? completedScansSelect : []
  const pendingInCurrentSet = (Array.isArray(data?.prompts_pending_in_set) ? data.prompts_pending_in_set : [])
    .filter((p) => p?.prompt_id && String(p.prompt_text || '').trim())
    .map((p) => ({
      prompt_id: p.prompt_id,
      prompt_text: String(p.prompt_text).trim(),
      cells: {},
      visibility_pct: null,
      notInScan: true,
    }))
  const resultsByPromptVisible = [...resultsByPromptMeasured, ...pendingInCurrentSet]

  const downloadPromptSummaryCsv = () => {
    downloadPromptSummaryCsvFile(resultsByPromptMeasured, { t, localeTag })
  }

  const geoRecForReview = data?.geo_recommendations
  const geoChecksForReview = Array.isArray(geoRecForReview?.checks) ? geoRecForReview.checks : []
  const doneMapForReview =
    data?.geo_actionables_done && typeof data.geo_actionables_done === 'object' ? data.geo_actionables_done : {}
  const pendingAccionablesCount = geoChecksForReview.filter((c) => c?.id && !doneMapForReview[c.id]).length
  const showAccionablesReviewStrip = Boolean(data.scan_id && geoChecksForReview.length > 0)
  const showSeoBlock = SHOW_SEO_SECTION && ahrefs && dashboardSeoSectionHasSignal(ahrefs)

  const evolutionDateLabel = scanStartedAt
    ? new Date(scanStartedAt).toLocaleDateString(localeTag, {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      })
    : '—'
  const PROVIDER_SORT_ORDER = ['chatgpt', 'aioverview', 'gemini', 'perplexity', 'bingaimode', 'copilot', 'aimode', 'claude']
  const providerOrder = (a, b) => {
    const ia = PROVIDER_SORT_ORDER.indexOf(a)
    const ib = PROVIDER_SORT_ORDER.indexOf(b)
    if (ia === -1 && ib === -1) return (a || '').localeCompare(b || '')
    if (ia === -1) return 1
    if (ib === -1) return -1
    return ia - ib
  }

  const scanProviders = Array.isArray(data?.scan_providers)
    ? data.scan_providers.filter(Boolean)
    : Array.isArray(providers)
      ? providers.filter(Boolean)
      : []
  const dashboardViewSelection =
    effectiveViewProviders.length > 0 ? effectiveViewProviders : scanProviders
  const displayProviders =
    Array.isArray(data?.analysis_providers_active) && data.analysis_providers_active.length > 0
      ? data.analysis_providers_active
      : Array.isArray(providers)
        ? providers
        : []
  const derivedByProvider = byProviderFromVisiblePromptRows(resultsByPromptMeasured, displayProviders)
  const derivedHasTotals = Object.values(derivedByProvider).some((row) => Number(row?.total) > 0)
  const byProviderForCards =
    derivedHasTotals && Object.keys(derivedByProvider).length > 0
      ? derivedByProvider
      : summary?.by_provider && typeof summary.by_provider === 'object'
        ? summary.by_provider
        : derivedByProvider
  const handleDashboardViewChange = (nextProviders) => {
    const scanSet = new Set(scanProviders)
    const list = (nextProviders || []).filter((p) => scanSet.has(p))
    const clamped = clampViewProvidersToScan(list, scanProviders)
    if (activeBrandId) {
      writeStoredViewProviders(activeBrandId, selectedScanId, clamped)
    }
    if (data && clamped.length > 0 && clamped.length < scanProviders.length) {
      setData(filterPanelForViewProviders(data, clamped, scanProviders))
    }
    setViewProviders(clamped)
  }
  const selectValue =
    selectedScanId && scanOptions.some((s) => s.scan_id === selectedScanId) ? selectedScanId : ''
  const toScanForPeriod =
    (selectValue && scanOptions.find((s) => s.scan_id === selectValue)) || latestCompletedScan(scanOptions)
  const fromChoices = canPickScanPeriod ? fromScanOptions(scanOptions, toScanForPeriod) : []
  const fromSelectValue =
    selectedFromScanId && fromChoices.some((s) => s.scan_id === selectedFromScanId) ? selectedFromScanId : ''
  const fromScanForPeriod = fromSelectValue
    ? fromChoices.find((s) => s.scan_id === fromSelectValue)
    : null
  const latestScan = latestCompletedScan(scanOptions)
  const latestOptionLabel = latestScan?.started_at
    ? t('dashboard.scanDefaultWithDate', {
        date: formatScanDayLabel(latestScan.started_at, localeTag, t('dashboard.noDate')),
      })
    : t('dashboard.scanDefault')
  const evolutionSeriesSubtitle =
    fromScanForPeriod && toScanForPeriod
      ? t('dashboard.evolutionPeriodSubtitle', {
          from: formatScanDayLabel(fromScanForPeriod.started_at, localeTag),
          to: formatScanDayLabel(toScanForPeriod.started_at || data?.scan_started_at, localeTag),
        })
      : undefined
  const nextAutoScanIsoResolved = resolveNextAutoScanIso(nextAutoScanAt, user)

  return (
    <div className="w-full max-w-[1400px] mx-auto space-y-8 sm:space-y-10 text-crece-ink">
      {zeroVisModalOpen ? (
        <div
          className="fixed inset-0 z-[200] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
          role="dialog"
          aria-modal="true"
          aria-labelledby="zero-vis-title"
          onClick={dismissZeroVisibilityModal}
        >
          <div
            className="bg-white dark:bg-zinc-900 rounded-2xl max-w-lg w-full shadow-xl border border-gray-200 dark:border-white/10 overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="p-5 sm:p-6">
              <div className="flex justify-end">
                <button
                  type="button"
                  aria-label="Cerrar"
                  className="-mt-1 -mr-1 inline-flex h-8 w-8 items-center justify-center rounded-lg text-crece-muted hover:bg-black/5 hover:text-crece-ink dark:hover:bg-white/10 dark:hover:text-zinc-100"
                  onClick={dismissZeroVisibilityModal}
                >
                  ✕
                </button>
              </div>
              <h2 id="zero-vis-title" className="text-lg font-bold text-crece-ink dark:text-zinc-100">
                {t('dashboard.zeroVisTitle')}
              </h2>
              <p className="text-sm text-crece-muted dark:text-zinc-400 mt-2 leading-relaxed">{t('dashboard.zeroVisBody')}</p>
              <div className="aspect-video w-full rounded-xl overflow-hidden bg-black mt-4 ring-1 ring-black/10">
                <iframe
                  title={t('dashboard.zeroVisIframeTitle')}
                  src={ZERO_VISIBILITY_TUTORIAL_EMBED}
                  className="w-full h-full min-h-[200px]"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                />
              </div>
              <div className="mt-5 flex">
                <a
                  href={ZERO_VISIBILITY_HELP_WA}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex w-full justify-center rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 hover:opacity-95"
                  onClick={dismissZeroVisibilityModal}
                >
                  {t('dashboard.zeroVisHelpCta')}
                </a>
              </div>
            </div>
          </div>
        </div>
      ) : null}
      <DashboardWhatChangedModal
        open={whatChangedOpen}
        onClose={() => setWhatChangedOpen(false)}
        currentPanel={data}
        currentSourcesPayload={sourcesPayload}
      />
      <DashboardSimpleSummaryModal
        open={simpleSummaryOpen}
        onClose={() => setSimpleSummaryOpen(false)}
        scanId={data?.scan_id}
      />
      {user?.is_platform_admin ? (
        <DashboardPromptSummaryModal
          open={promptSummaryOpen}
          onClose={() => setPromptSummaryOpen(false)}
          rows={resultsByPromptMeasured}
          scanId={data?.scan_id}
          brandUrl={brandUrlApi || summary?.brand_url}
          brandName={brandDisplayNameApi || t('dashboard.yourBrand')}
        />
      ) : null}
      <section className="space-y-3 sm:space-y-3.5">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between lg:gap-6">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <h1 className="flex flex-wrap items-center gap-2 text-xl sm:text-2xl font-bold text-crece-ink tracking-tight">
              <span className="shrink-0">{t('dashboard.pageTitleBeforeBrand')}</span>
              <span className="inline-flex max-w-[min(100%,20rem)] items-center gap-2 rounded-xl border border-gray-200/90 bg-gray-50/90 px-2.5 py-1.5 shadow-sm dark:border-white/10 dark:bg-zinc-800/60">
                <FaviconWithFallbacks
                  hostOrUrl={brandUrlApi || summary?.brand_url}
                  size={20}
                  className="inline-flex h-5 w-5 shrink-0 items-center justify-center sm:h-6 sm:w-6"
                  imgClassName="h-5 w-5 object-contain sm:h-6 sm:w-6"
                  fallback={
                    <span className="text-sm font-bold leading-none text-crece-muted dark:text-zinc-400">
                      {(brandDisplayNameApi || t('dashboard.yourBrand')).slice(0, 1).toUpperCase()}
                    </span>
                  }
                />
                <span className="min-w-0 truncate text-base font-bold tracking-tight text-crece-ink sm:text-lg dark:text-zinc-100">
                  {brandDisplayNameApi || t('dashboard.yourBrand')}
                </span>
              </span>
            </h1>
            <div className="flex flex-wrap items-center gap-2">
              {analysisProviderEnabled && scanProviders.length > 1 ? (
                <div className="hidden md:block">
                  <AnalysisProviderMultiSelect
                    viewOnly
                    savedProviders={dashboardViewSelection}
                    availableProviders={scanProviders}
                    onViewChange={handleDashboardViewChange}
                  />
                </div>
              ) : null}
              {promptSetEnabled ? (
                <div
                  className="inline-flex rounded-xl border border-gray-200 bg-white p-0.5 shadow-sm dark:border-zinc-600 dark:bg-zinc-900"
                  role="group"
                  aria-label={t('dashboard.promptSetAria')}
                >
                  <button
                    type="button"
                    aria-pressed={promptSet === 'primary'}
                    onClick={() => setPromptSet('primary')}
                    className={`rounded-[10px] px-2.5 py-1.5 text-xs font-semibold ${
                      promptSet === 'primary'
                        ? 'bg-crece-mint text-zinc-950'
                        : 'text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100'
                    }`}
                  >
                    {t('dashboard.promptSetPrimary')}
                  </button>
                  <button
                    type="button"
                    aria-pressed={promptSet === 'secondary'}
                    onClick={() => setPromptSet('secondary')}
                    className={`rounded-[10px] px-2.5 py-1.5 text-xs font-semibold ${
                      promptSet === 'secondary'
                        ? 'bg-crece-mint text-zinc-950'
                        : 'text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100'
                    }`}
                  >
                    {t('dashboard.promptSetSecondary')}
                  </button>
                </div>
              ) : null}
            </div>
          </div>
          {selectedScanId && data.scan_id && data.scan_id !== selectedScanId ? (
            <p className="mt-2 text-sm text-amber-800 bg-amber-50 border border-amber-200/80 rounded-xl px-3 py-2 inline-block">
              {t('dashboard.scanNotFound')}
            </p>
          ) : null}
          {selectedScanId && data.scan_id === selectedScanId ? (
            <p className="mt-2 text-sm text-crece-muted">
              {t('dashboard.viewingOldPrefix')}{' '}
              <strong className="text-crece-ink">{t('dashboard.viewingOldStrong')}</strong>
              {t('dashboard.viewingOldSuffix')}{' '}
              <Link to="/dashboard" className="font-semibold text-crece-ink underline-offset-2 hover:underline">
                {t('dashboard.viewLatest')}
              </Link>
            </p>
          ) : null}
        </div>
        {scanOptions.length > 0 || nextAutoScanIsoResolved || data?.scan_id ? (
          <div
            data-onboarding="dashboard-scan-toolbar"
            className="flex flex-col gap-3 shrink-0 w-full lg:w-auto lg:min-w-[280px] lg:items-end"
          >
            {scanOptions.length > 0 ? (
              <div className="flex w-full flex-col gap-2 sm:flex-row sm:items-end sm:gap-3 lg:w-auto">
                {canPickScanPeriod && fromChoices.length > 0 ? (
                  <label className="flex w-full min-w-0 flex-col sm:w-[240px]">
                    <span className="mb-1 h-4 text-[11px] font-semibold uppercase leading-4 tracking-wide text-crece-muted">
                      {t('dashboard.scanFromLabel')}
                    </span>
                    <select
                      value={fromSelectValue}
                      onChange={(e) => onFromScanSelectChange(e.target.value)}
                      aria-label={t('dashboard.scanFromLabel')}
                      className={SCAN_SELECT_CLASS}
                    >
                      <option value="">{t('dashboard.scanFromDefault')}</option>
                      {fromChoices.map((s) => (
                        <option key={s.scan_id} value={s.scan_id}>
                          {formatScanOptionLabel(s.started_at, s.visibility_pct, localeTag, t('dashboard.noDate'))}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : null}
                <label className="flex w-full min-w-0 flex-col sm:w-[320px]">
                  {canPickScanPeriod && fromChoices.length > 0 ? (
                    <span className="mb-1 h-4 text-[11px] font-semibold uppercase leading-4 tracking-wide text-crece-muted">
                      {t('dashboard.scanToLabel')}
                    </span>
                  ) : null}
                  <select
                    value={selectValue}
                    onChange={(e) => onScanSelectChange(e.target.value)}
                    aria-label={canPickScanPeriod ? t('dashboard.scanToLabel') : t('dashboard.scanLabel')}
                    className={SCAN_SELECT_CLASS}
                  >
                    <option value="">{latestOptionLabel}</option>
                    {scanOptions.map((s) => (
                      <option key={s.scan_id} value={s.scan_id}>
                        {formatScanOptionLabel(s.started_at, s.visibility_pct, localeTag, t('dashboard.noDate'))}
                        {s.live ? ` · ${t('prompts.scanInProgress')}` : ''}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            ) : null}
            {canPickScanPeriod && fromSelectValue ? (
              <p className="text-[11px] text-crece-muted text-right max-w-[320px] leading-snug">
                {t('dashboard.scanPeriodHint')}
              </p>
            ) : null}
            <NextAutoScanCountdown iso={nextAutoScanIsoResolved} />
          </div>
        ) : null}
      </div>
      </section>

      {promptSet === 'secondary' && !data.scan_id && !data.scan_running && !data.scan_live ? (
        <SecondaryPromptsComposer
          brandId={data.brand_id}
          onStarted={async () => {
            const d = await getPanel(null, panelViewProviders)
            setData(d || null)
            writeScanBundlePatch(null, { panel: d }, providerCacheKey)
          }}
        />
      ) : (
      <>
      <div className="space-y-5">
        <RevealOnScroll className="min-w-0" delayMs={0}>
          <div data-onboarding="dashboard-visibility" className="crece-card overflow-visible p-5 sm:p-6 lg:p-7">
            <div className="grid grid-cols-1 gap-6 lg:gap-8 xl:grid-cols-[190px_minmax(0,1fr)] xl:items-start">
              <div className="flex flex-col items-center xl:items-start">
                <h2 className="flex flex-wrap items-center justify-center xl:justify-start gap-x-2 gap-y-2 text-xs font-semibold uppercase tracking-wide text-crece-muted">
                  <GeoTooltip
                    label={`${t('common.readExplanation')} — ${t('dashboard.visibilityHelpTitle')}`}
                    triggerContent={t('dashboard.visibilityGeneralLabel')}
                    buttonClassName="shrink-0 text-xs font-semibold uppercase tracking-wide text-crece-muted"
                  >
                    <GeoTooltipTitle>{t('dashboard.visibilityHelpTitle')}</GeoTooltipTitle>
                    <p>{t('dashboard.visibilityHelpP1')}</p>
                    <p>{t('dashboard.visibilityHelpP2')}</p>
                  </GeoTooltip>
                </h2>
                <div className="mt-2">
                  {scanLive && visibility_pct == null ? (
                    <ScanSectionLoading />
                  ) : (
                    <VisibilityDonut value={visibility_pct} brandName={brandDisplayNameApi || t('dashboard.yourBrand')} />
                  )}
                </div>
                {visibilityVsPrevious ? (
                  <p className={`text-xs sm:text-sm text-center xl:text-left mt-3 max-w-[240px] leading-snug ${visibilityVsPrevious.colorClass}`}>
                    <span className="font-semibold">{visibilityVsPreviousLine}</span>
                    <span className="block text-[11px] text-crece-muted font-normal mt-0.5">{visibilityVsPreviousSub}</span>
                  </p>
                ) : null}
              </div>

              <div className="flex min-w-0 flex-col gap-6 sm:flex-row sm:items-start lg:gap-8">
                <div className="min-w-0 flex-1 overflow-visible">
                  {hideVisibilityHistoryChart ? (
                    <FastScanChartLoadingBar
                      startedAt={chartBarStartedAt}
                      heightPx={dashboardKpiStackPx}
                    />
                  ) : (
                    <VisibilityHistoryChart
                      points={visibilityHistoryChartPoints}
                      fallbackPct={visibility_pct}
                      fallbackDateLabel={evolutionDateLabel}
                      brandDisplayName={brandDisplayNameApi || t('dashboard.yourBrand')}
                      brandDomain={_domainFromBrandUrl(brandUrlApi || summary?.brand_url)}
                      metricsStackHeightPx={dashboardKpiStackPx}
                      seriesSubtitle={evolutionSeriesSubtitle}
                    />
                  )}
                </div>

                <div
                  ref={dashboardKpiStackRef}
                  className="grid w-full shrink-0 grid-cols-1 gap-2 content-start sm:w-[13.75rem]"
                >
                  <div className="flex flex-col justify-between gap-1.5 rounded-xl border border-gray-100 bg-gray-50/70 px-3.5 py-3 dark:border-white/10 dark:bg-zinc-800/40">
                    <div className="flex items-start justify-between gap-2">
                      <p className="min-w-0 flex-1 text-[10px] font-semibold uppercase leading-tight tracking-wide text-crece-muted">
                        {t('dashboard.avgPosition')}
                      </p>
                      <DashboardKpiIcon>
                        <IconKpiBarChart />
                      </DashboardKpiIcon>
                    </div>
                    <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
                      {scanLive && !cloroReady
                        ? t('dashboard.sectionLoading')
                        : summary?.avg_position != null
                          ? `#${Math.round(summary.avg_position)}`
                          : '—'}
                    </p>
                  </div>
                  <div className="flex flex-col justify-between gap-1.5 rounded-xl border border-gray-100 bg-gray-50/70 px-3.5 py-3 dark:border-white/10 dark:bg-zinc-800/40">
                    <div className="flex items-start justify-between gap-2">
                      <p className="min-w-0 flex-1 text-[10px] font-semibold uppercase leading-tight tracking-wide text-crece-muted">
                        {t('dashboard.promptsWithMention')}
                      </p>
                      <DashboardKpiIcon>
                        <IconKpiWave />
                      </DashboardKpiIcon>
                    </div>
                    <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
                      {scanLive && !cloroReady ? (
                        t('dashboard.sectionLoading')
                      ) : (
                        <>
                          {summary?.prompts_with_mention ?? '—'}
                          {summary?.total_prompts != null ? (
                            <span className="text-sm font-semibold text-crece-muted">/{summary.total_prompts}</span>
                          ) : null}
                        </>
                      )}
                    </p>
                  </div>
                  <div className="flex flex-col justify-between gap-1.5 rounded-xl border border-gray-100 bg-gray-50/70 px-3.5 py-3 dark:border-white/10 dark:bg-zinc-800/40">
                    <div className="flex items-start justify-between gap-2">
                      <p className="min-w-0 flex-1 text-[10px] font-semibold uppercase leading-tight tracking-wide text-crece-muted">
                        {t('dashboard.sourcesNamingBrand')}
                      </p>
                      <DashboardKpiIcon>
                        <IconKpiTarget />
                      </DashboardKpiIcon>
                    </div>
                    <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
                      {scanLive && sourcesUrlCount == null
                        ? t('dashboard.sectionLoading')
                        : sourcesLoading && !data?.visibility_override_active
                        ? '—'
                        : sourcesUrlCount != null
                          ? sourcesUrlCount
                          : '—'}
                    </p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </RevealOnScroll>

        <RevealOnScroll className="min-w-0" delayMs={70}>
          <div data-onboarding="dashboard-quick-summary" className="crece-card p-4 sm:p-5">
            {byProviderForCards && Object.keys(byProviderForCards).length > 0 ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
                {[...Object.entries(byProviderForCards)]
                  .sort((a, b) => providerOrder(a[0], b[0]))
                  .map(([prov, d]) => {
                    const waiting = scanLive && pendingProviders.includes(prov)
                    return (
                    <div key={prov} className="rounded-xl border border-gray-100 bg-white px-3 py-3 shadow-sm dark:bg-zinc-900/60 dark:border-zinc-700/60">
                      <div className="flex items-center justify-between gap-3">
                        <div className="min-w-0 flex items-center gap-2.5">
                          <LlmProviderIcon provider={prov} size="sm" />
                          <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100 truncate">
                            {providerLabels[prov] || prov}
                          </p>
                        </div>
                        {waiting ? (
                          <span className="text-xs font-semibold text-crece-muted">{t('dashboard.sectionLoading')}</span>
                        ) : (
                          <span className={providerMentionBadgeClasses(d.mentioned, d.total)}>{d.mentioned}/{d.total}</span>
                        )}
                      </div>
                      <p className="text-[11px] text-crece-muted mt-2 leading-snug">
                        {waiting
                          ? t('dashboard.sectionLoading')
                          : (() => {
                              const subKey = `dashboard.providerSubtitles.${prov}`
                              const tr = t(subKey)
                              return tr !== subKey ? tr : providerQuickSummarySubtitles[prov] || t('dashboard.mentions')
                            })()}
                      </p>
                    </div>
                    )
                  })}
                {pendingProviders
                  .filter((p) => !byProviderForCards?.[p])
                  .map((prov) => (
                    <div key={`pending-${prov}`} className="rounded-xl border border-dashed border-crece-mint/40 bg-crece-mint/5 px-3 py-3">
                      <div className="flex items-center justify-between gap-3">
                        <div className="min-w-0 flex items-center gap-2.5">
                          <LlmProviderIcon provider={prov} size="sm" />
                          <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100 truncate">
                            {providerLabels[prov] || prov}
                          </p>
                        </div>
                        <span className="h-4 w-4 rounded-full border-2 border-crece-mint/30 border-t-crece-mint animate-spin" aria-hidden />
                      </div>
                      <p className="text-[11px] font-semibold text-crece-muted mt-2 leading-snug">
                        {t('dashboard.sectionLoading')}
                      </p>
                    </div>
                  ))}
              </div>
            ) : scanLive ? (
              <ScanSectionLoading />
            ) : (
              <p className="text-sm text-crece-muted">{t('dashboard.noSummaryYet')}</p>
            )}
          </div>
        </RevealOnScroll>

        {!scanLive ? (
        <RevealOnScroll className="min-w-0" delayMs={90}>
          <div className="crece-card p-4 sm:p-5 flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center sm:gap-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted sm:mr-1">
              {t('dashboard.quickActionsTitle')}
            </p>
            <button
              type="button"
              onClick={() => setSimpleSummaryOpen(true)}
              disabled={!data?.scan_id}
              className="w-full rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold text-crece-ink shadow-sm hover:bg-gray-50 disabled:opacity-40 sm:w-auto sm:py-2 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800"
            >
              {t('dashboard.quickActionSimpleSummary')}
            </button>
            <button
              type="button"
              onClick={() => setWhatChangedOpen(true)}
              className="w-full rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold text-crece-ink shadow-sm hover:bg-gray-50 sm:w-auto sm:py-2 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800"
            >
              {t('dashboard.quickActionWhatChanged')}
            </button>
            {data?.can_export_analysis_pdf ? (
              <button
                type="button"
                onClick={() => {
                  setPdfError('')
                  setPdfBusy(true)
                  downloadAnalysisPdf({ scanId: data?.scan_id, lang: locale })
                    .catch(() => setPdfError(t('dashboard.downloadPdfError')))
                    .finally(() => setPdfBusy(false))
                }}
                disabled={!data?.scan_id || pdfBusy}
                className="w-full rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold text-crece-ink shadow-sm hover:bg-gray-50 disabled:opacity-40 sm:w-auto sm:py-2 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800"
              >
                {pdfBusy ? t('dashboard.downloadPdfBusy') : t('dashboard.downloadPdf')}
              </button>
            ) : null}
            {pdfError ? (
              <p className="w-full text-sm text-red-700 dark:text-red-300" role="alert">{pdfError}</p>
            ) : null}
            {geoQuickSnapshot && !data?.geo_trial_locked ? (
              <Link
                to={data.scan_id ? `/accionables-geo?scan_id=${encodeURIComponent(data.scan_id)}` : '/accionables-geo'}
                className="inline-flex w-full items-center justify-center rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-900 hover:opacity-95 sm:w-auto sm:py-2"
              >
                {t('dashboard.quickGeoLinkAccionables')}
              </Link>
            ) : null}
          </div>
        </RevealOnScroll>
        ) : null}
      </div>

      <RevealOnScroll className="min-w-0" delayMs={0}>
      <div data-onboarding="dashboard-prompts-results" className="crece-card overflow-hidden min-h-[200px]">
        <div className="crece-card-header px-6 sm:px-9 py-6 sm:py-7 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2.5">
            <h2 className="flex flex-nowrap items-center gap-2 text-lg font-semibold text-crece-ink">
              <GeoTooltip
                label={`${t('common.readExplanation')} — ${t('dashboard.resultsByPromptTitle')}`}
                triggerContent={t('dashboard.resultsByPrompt')}
                buttonClassName="min-w-0 text-lg font-semibold leading-snug text-crece-ink"
                maxWidth={340}
              >
                <GeoTooltipTitle>{t('dashboard.resultsByPromptTitle')}</GeoTooltipTitle>
                <p>{t('dashboard.resultsByPromptP1')}</p>
                <p>{t('dashboard.resultsByPromptP2')}</p>
              </GeoTooltip>
            </h2>
            {user?.is_platform_admin ? (
              <PromptSummaryActions
                onOpenSummary={() => setPromptSummaryOpen(true)}
                onDownloadCsv={downloadPromptSummaryCsv}
                canDownload={resultsByPromptMeasured.length > 0}
              />
            ) : null}
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-x-5 gap-y-1 sm:justify-end">
            {scanStartedAt ? (
              <p className="text-sm text-crece-muted whitespace-nowrap">
                <span className="font-medium text-crece-ink dark:text-zinc-200">{t('prompts.table.lastScan')} </span>
                <time dateTime={scanStartedAt}>{formatDashboardScanDate(scanStartedAt, localeTag)}</time>
              </p>
            ) : null}
            <ArrowLink to={data.scan_id ? `/prompts?scan_id=${encodeURIComponent(data.scan_id)}` : '/prompts'}>
              {t('dashboard.seeDetails')}
            </ArrowLink>
          </div>
        </div>
        {scanLive && resultsByPromptMeasured.length === 0 ? (
          <ScanSectionLoading />
        ) : (
        <PromptResultsByPromptTable
          results_by_prompt={resultsByPromptVisible}
          providers={displayProviders}
          scanId={data.scan_id}
          scanStartedAt={scanStartedAt}
          showLastScanLine={false}
          runsPerLlm={data.runs_per_llm ?? 2}
          showVisibilityChange
          defaultVisibilitySortDesc
          scanLive={scanLive}
        />
        )}
      </div>
      </RevealOnScroll>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 lg:gap-5 items-stretch">
        <RevealOnScroll className="min-w-0" delayMs={0}>
        <DashboardTopRelevantSources
          sources={dashboardSources}
          scanId={sourcesPayload?.scan_id || data?.scan_id}
          loading={sourcesCardLoading}
          excludeUrlCategories={DASHBOARD_TOP_SOURCES_EXCLUDE_URL_CATEGORIES}
          compact
          previewRowCount={dashboardPreviewRowCount}
        />
        </RevealOnScroll>
        <RevealOnScroll className="min-w-0" delayMs={80}>
        <div className="crece-card px-4 sm:px-5 pt-4 sm:pt-5 pb-2 h-full flex flex-col min-h-0">
          <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
            <div className="min-w-0">
              <h2 className="flex flex-nowrap items-center gap-2 text-lg font-semibold text-crece-ink">
                <GeoTooltip
                  label={`${t('common.readExplanation')} — ${t('dashboard.competitorsTitle')}`}
                  triggerContent={t('dashboard.yourCompetitors')}
                  buttonClassName="min-w-0 text-lg font-semibold leading-snug text-crece-ink"
                >
                  <GeoTooltipTitle>{t('dashboard.competitorsTitle')}</GeoTooltipTitle>
                  <p>{t('dashboard.competitorsP1')}</p>
                  <p>{t('dashboard.competitorsP2')}</p>
                </GeoTooltip>
              </h2>
            </div>
            <ArrowLink to={competitorsAllHref} className="shrink-0">
              {t('dashboard.seeAll')}
            </ArrowLink>
          </div>
          <div className="flex-1 flex flex-col min-h-0">
            {!competitorsReady ? (
              <ScanSectionLoading />
            ) : (
            <CompetitorsTable
              rows={competitorRows}
              sortBy={sortBy}
              sortDesc={sortDesc}
              onToggleSort={toggleSort}
              brandDisplayName={data?.brand_display_name}
              compact
              previewRowCount={dashboardPreviewRowCount}
            />
            )}
          </div>
        </div>
        </RevealOnScroll>
      </div>

      {showAccionablesReviewStrip ? (
        <RevealOnScroll className="min-w-0" delayMs={0}>
          <div
            className="crece-actionables-pending-shell relative overflow-hidden rounded-3xl border border-rose-200/90 bg-gradient-to-br from-rose-50/95 via-white to-orange-50/70 px-6 py-7 shadow-sm dark:border-rose-800/40 dark:from-rose-950/30 dark:via-zinc-900 dark:to-zinc-900/95 sm:px-8 sm:py-9 lg:px-10 lg:py-10"
            role="status"
          >
            <div
              className="pointer-events-none absolute inset-0 overflow-hidden rounded-[1.35rem]"
              aria-hidden
            >
              <div className="crece-actionables-pending-shine-track absolute -left-[45%] top-0 h-full w-[45%] bg-gradient-to-r from-transparent via-white/40 to-transparent opacity-45 dark:via-white/[0.05]" />
            </div>
            <div className="pointer-events-none absolute -right-16 -top-20 h-44 w-44 rounded-full bg-rose-300/14 blur-3xl motion-safe:animate-pulse dark:bg-rose-600/12" aria-hidden />
            <div className="pointer-events-none absolute -bottom-16 -left-12 h-36 w-36 rounded-full bg-orange-200/18 blur-3xl motion-safe:animate-pulse dark:bg-orange-900/10" aria-hidden />

            <div className="relative flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between lg:gap-10">
              <div className="flex min-w-0 flex-1 gap-4 sm:gap-5">
                <span
                  className="crece-actionables-pending-dot mt-1.5 flex h-3.5 w-3.5 shrink-0 rounded-full bg-rose-500/90 sm:mt-2 sm:h-4 sm:w-4"
                  aria-hidden
                />
                <div className="min-w-0 space-y-2 sm:space-y-3">
                  <p className="text-sm font-bold uppercase tracking-[0.12em] text-rose-700/95 dark:text-rose-300/90 sm:text-base">
                    {t('dashboard.actionablesReviewTitle')}
                  </p>
                  <p className="text-base font-medium leading-snug text-rose-950/88 dark:text-rose-50/88 sm:text-lg lg:text-xl lg:leading-snug">
                    {t('dashboard.actionablesReviewBody', {
                      n: pendingAccionablesCount,
                      contentCount: CONTENT_RECOMMENDATIONS_COUNT,
                    })}
                  </p>
                </div>
              </div>
              <Link
                to="/accionables-geo"
                className="group relative inline-flex min-h-[3rem] shrink-0 items-center justify-center overflow-hidden rounded-2xl bg-crece-mint px-6 py-3.5 text-base font-bold text-zinc-950 shadow-md shadow-black/5 ring-1 ring-black/8 transition hover:bg-crece-mint-hover hover:shadow-lg hover:ring-rose-300/35 motion-safe:duration-300 dark:ring-white/12 dark:hover:ring-rose-400/25"
              >
                <span className="relative z-10 flex items-center gap-2">
                  {t('dashboard.actionablesReviewCta')}
                  <span
                    className="inline-block transition-transform motion-safe:duration-300 group-hover:translate-x-0.5"
                    aria-hidden
                  >
                    →
                  </span>
                </span>
              </Link>
            </div>
          </div>
        </RevealOnScroll>
      ) : null}

      {showSeoBlock ? (
        <RevealOnScroll className="min-w-0" delayMs={0}>
        <div className="crece-card p-7 sm:p-9 space-y-8">
          <div>
            <h2 className="text-lg font-semibold text-crece-ink mb-1">{t('dashboard.seoSection')}</h2>
          </div>
          {!ahrefs.configured && (
            <p className="text-sm text-amber-900 bg-amber-50 border border-amber-200/80 rounded-xl p-4">
              {ahrefs.message || t('dashboard.seoNotConfigured')}
            </p>
          )}
          {ahrefs.configured && ahrefs.error && (
            <p className="text-sm text-red-800 bg-red-50 border border-red-200 rounded-xl p-4">{ahrefs.error}</p>
          )}
          {ahrefs.configured && !ahrefs.error && ahrefs.pending_refresh && (
            <p className="text-sm text-crece-muted bg-zinc-100/80 dark:bg-zinc-800/80 border border-black/5 dark:border-white/10 rounded-xl p-4">
              {ahrefs.message || t('dashboard.seoPendingRefresh')}
            </p>
          )}
          {ahrefs.configured && !ahrefs.error && !ahrefs.pending_refresh && (
            <>
              {ahrefs.keyword_stats?.api_error && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
                  <strong>{t('dashboard.seoKeywordsLabel')}</strong> {ahrefs.keyword_stats.api_error}
                </div>
              )}
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 lg:gap-8 items-stretch">
                <div className="rounded-xl border border-black/5 bg-gray-50/50 p-5 flex flex-col items-center justify-between min-w-0 min-h-[280px] sm:min-h-[300px] lg:col-span-1">
                  <p className="mb-2 flex w-full flex-wrap items-center gap-2 text-left text-xs font-semibold uppercase tracking-wide text-crece-muted">
                    <span>Domain Rating</span>
                    <GeoTooltip
                      label={`${t('common.readExplanation')} — Domain Rating`}
                      readExplanation
                      maxWidth={340}
                    >
                      <GeoTooltipTitle>Domain Rating</GeoTooltipTitle>
                      <p>{t('dashboard.drTooltipP1')}</p>
                      <p>{t('dashboard.drTooltipP2')}</p>
                    </GeoTooltip>
                  </p>
                  <div className="flex flex-1 flex-col items-center justify-center py-2 min-h-0 w-full">
                    <DrColoredRing value={ahrefs.domain_rating} />
                  </div>
                  <p className="text-xs text-crece-muted mt-3 truncate max-w-full text-center" title={ahrefs.target}>
                    {ahrefs.target}
                  </p>
                </div>
                <div className="rounded-xl border border-black/5 bg-gray-50/50 p-5 flex flex-col min-w-0 min-h-[280px] sm:min-h-[300px] lg:col-span-2">
                  <AhrefsDrHistoryChart history={ahrefs.domain_rating_history} />
                </div>
              </div>
              {ahrefs.keyword_stats &&
                Array.isArray(ahrefs.keyword_stats.non_branded_keywords) &&
                ahrefs.keyword_stats.non_branded_keywords.length > 0 && (
                  <div className="rounded-xl border border-black/5 p-5">
                    <p className="text-sm font-medium text-crece-ink dark:text-zinc-100 leading-snug mb-2">
                      {t('dashboard.nonBrandedSample')}
                    </p>
                    <ul className="text-sm text-crece-ink list-disc list-inside space-y-1 columns-1 sm:columns-2">
                      {ahrefs.keyword_stats.non_branded_keywords.map((kw) => (
                        <li key={kw} className="break-words">
                          {kw}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
            </>
          )}
        </div>
        </RevealOnScroll>
      ) : null}

      <RevealOnScroll className="min-w-0" delayMs={0}>
      <section
        className="group/ga4 relative mt-8 sm:mt-10 w-full min-w-0 overflow-hidden rounded-2xl border border-orange-200/45 dark:border-orange-500/20 bg-gradient-to-br from-orange-50/90 via-white to-sky-50/40 dark:from-zinc-900 dark:via-zinc-900 dark:to-orange-950/25 shadow-sm px-5 py-6 sm:px-7 sm:py-8 transition-[box-shadow,border-color] duration-300 hover:shadow-lg hover:shadow-orange-500/10 dark:hover:shadow-orange-400/5"
        aria-labelledby="dashboard-ga4-heading"
      >
        <div
          className="pointer-events-none absolute -right-10 -top-10 h-36 w-36 rounded-full bg-gradient-to-br from-orange-400/20 to-sky-400/15 blur-2xl motion-safe:animate-pulse"
          aria-hidden
        />
        <div className="relative flex flex-col gap-3 lg:flex-row lg:flex-nowrap lg:items-center lg:justify-between lg:gap-x-5">
          <div
            className={`flex min-w-0 flex-1 items-center gap-3 sm:gap-4 ${
              showGa4Connect ? 'flex-col sm:flex-row' : 'flex-row'
            }`}
          >
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white dark:bg-zinc-800 shadow-sm ring-1 ring-orange-200/60 dark:ring-orange-500/25 transition-transform duration-300 group-hover/ga4:scale-[1.03]">
              <Ga4LogoMark className="h-6 w-6" />
            </div>
            <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3 flex-wrap">
              <h2
                id="dashboard-ga4-heading"
                className={`${GA4_HEADING_CLASS} ${
                  showGa4Connect ? 'text-center sm:text-left' : 'text-left'
                }`}
              >
                {t('dashboard.ga4Title')}
              </h2>
              {ga4MetricsRefreshing ? (
                <span
                  className={`${GA4_MUTED_CLASS} font-medium shrink-0 animate-pulse`}
                  role="status"
                  aria-live="polite"
                >
                  {t('dashboard.ga4Refreshing')}
                </span>
              ) : null}
            </div>
          </div>
          {showGa4Connect ? (
            <button
              type="button"
              onClick={() => startGa4OAuth()}
              className={`inline-flex w-full shrink-0 items-center justify-center gap-2 self-center rounded-2xl bg-crece-mint px-5 py-2.5 ${GA4_BODY_SM} font-semibold text-zinc-950 shadow-md shadow-crece-mint/20 ring-1 ring-black/10 transition hover:bg-crece-mint-hover dark:ring-white/15 sm:w-auto sm:px-6 sm:py-3`}
            >
              {t('dashboard.ga4Connect')}
            </button>
          ) : null}
          {!ga4State.loading && !ga4State.err && ga4State.data?.connected && ga4PickerAccounts.length > 0 ? (
            <div className="flex w-full shrink-0 flex-wrap items-center gap-x-3 gap-y-2 lg:w-auto">
              <label className="flex min-w-0 items-center gap-2">
                <span className={`${GA4_BODY_SM} shrink-0 font-semibold text-crece-muted dark:text-zinc-400`}>
                  {t('dashboard.ga4PickerAccount')}
                </span>
                <select
                  id="dashboard-ga4-account"
                  aria-label={t('dashboard.ga4PickerAccount')}
                  value={ga4PickerAccountId}
                  onChange={(e) => {
                    const aid = e.target.value
                    setGa4PickerAccountId(aid)
                    setGa4PickerFeedback(null)
                    const props = ga4PickerAccounts.find((a) => a.id === aid)?.properties || []
                    setGa4PickerPropertyId(props[0]?.id || '')
                  }}
                  className={GA4_PICKER_SELECT_CLASS}
                >
                  {ga4PickerAccounts.map((a) => (
                    <option key={a.id} value={a.id} title={a.name}>
                      {a.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex min-w-0 items-center gap-2">
                <span className={`${GA4_BODY_SM} shrink-0 font-semibold text-crece-muted dark:text-zinc-400`}>
                  {t('dashboard.ga4PickerProperty')}
                </span>
                <select
                  id="dashboard-ga4-property"
                  aria-label={t('dashboard.ga4PickerProperty')}
                  value={ga4PickerPropertyId}
                  onChange={(e) => {
                    setGa4PickerPropertyId(e.target.value)
                    setGa4PickerFeedback(null)
                  }}
                  disabled={!ga4PropertiesForAccount.length}
                  className={GA4_PICKER_SELECT_CLASS}
                >
                  {ga4PropertiesForAccount.map((p) => (
                    <option key={p.id} value={p.id} title={p.name}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                disabled={
                  ga4PickerSaving ||
                  !ga4PickerPropertyId ||
                  ga4PickerPropertyId === (ga4State.data?.ga4_property_id || '')
                }
                onClick={async () => {
                  setGa4PickerFeedback(null)
                  setGa4PickerSaving(true)
                  try {
                    await selectGa4Property(ga4PickerPropertyId)
                    setGa4PickerFeedback({ kind: 'ok', text: t('dashboard.ga4PickerSaved') })
                    await loadGa4()
                  } catch (e) {
                    setGa4PickerFeedback({
                      kind: 'err',
                      text: e?.message || t('dashboard.ga4PickerSaveError'),
                    })
                  } finally {
                    setGa4PickerSaving(false)
                  }
                }}
                className={`inline-flex h-10 items-center rounded-xl bg-crece-mint px-4 ${GA4_BODY_SM} font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 transition hover:bg-crece-mint-hover disabled:opacity-50 dark:ring-white/15`}
              >
                {ga4PickerSaving ? '…' : t('dashboard.ga4PickerSaveShort')}
              </button>
            </div>
          ) : null}
        </div>
        {!ga4State.loading && !ga4State.err && ga4State.data?.connected && ga4PickerAccounts.length > 0 && (ga4PickerLoading || ga4PickerErr || ga4PickerFeedback) ? (
          <div className="relative mt-2 flex w-full flex-col gap-2">
              {ga4PickerLoading ? (
                <p className={GA4_MUTED_CLASS}>{t('dashboard.ga4PickerLoading')}</p>
              ) : null}
              {ga4PickerErr ? (
                <p role="alert" className={`${GA4_BODY_SM} text-left text-red-700 dark:text-red-300`}>
                  {ga4PickerErr}
                </p>
              ) : null}
              {ga4PickerFeedback ? (
                <p
                  role={ga4PickerFeedback.kind === 'err' ? 'alert' : 'status'}
                  className={`${GA4_BODY_SM} text-left ${
                    ga4PickerFeedback.kind === 'err'
                      ? 'text-red-700 dark:text-red-300'
                      : 'text-emerald-800 dark:text-emerald-200'
                  }`}
                >
                  {ga4PickerFeedback.text}
                </p>
              ) : null}
            </div>
          ) : null}
        {showGa4Connect ? (
          <p className={`relative mt-3 w-full text-left ${GA4_MUTED_CLASS}`}>{t('dashboard.ga4AdminPerBrandHint')}</p>
        ) : null}
        {ga4OAuthBanner?.kind === 'err' && (
          <p
            role="alert"
            className={`mt-4 w-full text-left ${GA4_BODY_SM} text-red-800 dark:text-red-200 bg-red-50 dark:bg-red-950/30 border border-red-200/80 dark:border-red-900/50 rounded-xl px-4 py-3`}
          >
            {ga4OAuthErrorLabel(t, ga4OAuthBanner.code)}
          </p>
        )}
        {!ga4State.loading && !ga4State.err && ga4State.data?.connected ? (
          ga4State.data.gsc_site_url ? (
            ga4State.data.gsc_error && !ga4State.data.gsc ? (
              <p className={`mt-4 w-full text-left ${GA4_BODY_SM} text-amber-950 dark:text-amber-100`}>
                {t('dashboard.gscReadError')}
              </p>
            ) : null
          ) : (
            <div className="mt-4 flex w-full min-w-0 flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
              <p className={`w-full min-w-0 flex-1 text-left ${GA4_BODY_SM} text-amber-950 dark:text-amber-100 bg-amber-50 dark:bg-amber-950/35 border border-amber-200/80 dark:border-amber-800/50 rounded-xl px-4 py-3`}>
                {t(
                  gscConnectResult === 'no_scope'
                    ? 'dashboard.gscNoScope'
                    : gscConnectResult === 'no_site'
                      ? 'dashboard.gscNoSite'
                      : 'dashboard.gscMissing',
                )}
              </p>
              <button
                type="button"
                onClick={() => startGa4OAuth()}
                className={`inline-flex items-center justify-center rounded-2xl border border-crece-mint/60 bg-crece-mint-soft px-5 py-2.5 ${GA4_BODY_SM} font-semibold text-crece-ink dark:text-zinc-100 dark:bg-emerald-950/40 dark:border-emerald-500/40 shrink-0`}
              >
                {t('dashboard.ga4Reconnect')}
              </button>
            </div>
          )
        ) : null}
        {ga4State.loading && (
          <p className={`mt-6 w-full text-left ${GA4_MUTED_CLASS}`}>{t('dashboard.ga4Loading')}</p>
        )}
        {!ga4State.loading && ga4State.err && (
          <p className={`mt-6 w-full text-left ${GA4_BODY_SM} text-red-700 dark:text-red-300`}>{ga4State.err}</p>
        )}
        {!ga4State.loading && !ga4State.err && ga4State.data?.connected && !ga4PickerAccounts.length && !ga4PickerLoading ? (
          <p className={`mt-4 ${GA4_MUTED_CLASS}`}>{t('dashboard.ga4PickerEmpty')}</p>
        ) : null}
        {!ga4State.loading && !ga4State.err && ga4State.data?.connected && !ga4State.data.configured && (
          <div className="mt-6 flex w-full min-w-0 flex-col sm:flex-row sm:flex-wrap gap-3 sm:items-center">
            <p className={`w-full min-w-0 flex-1 text-left ${GA4_BODY_SM} text-amber-950 dark:text-amber-100 bg-amber-50 dark:bg-amber-950/35 border border-amber-200/80 dark:border-amber-800/50 rounded-xl px-4 py-3`}>
              {ga4State.data.message || t('dashboard.ga4ConfiguredFalse')}
            </p>
            <button
              type="button"
              onClick={() => startGa4OAuth()}
              className={`inline-flex items-center justify-center rounded-2xl border border-crece-mint/60 bg-crece-mint-soft px-5 py-2.5 ${GA4_BODY_SM} font-semibold text-crece-ink dark:text-zinc-100 dark:bg-emerald-950/40 dark:border-emerald-500/40 shrink-0`}
            >
              {t('dashboard.ga4Reconnect')}
            </button>
          </div>
        )}
        {!ga4State.loading && ga4State.data?.connected && ga4State.data.configured && (
          <div className={`mt-6 w-full min-w-0 space-y-5 transition-opacity duration-200 ${ga4MetricsRefreshing ? 'opacity-70' : ''}`}>
            {ga4State.data.error && (
              <p className={`w-full text-left ${GA4_BODY_SM} text-red-700 dark:text-red-300 bg-red-50 dark:bg-red-950/25 border border-red-200/80 dark:border-red-900/40 rounded-xl px-4 py-3`}>
                {ga4State.data.error}
              </p>
            )}
            {!ga4State.data.error && (
              <>
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className={`grid gap-2 w-full min-w-0 shrink ${ga4State.data.gsc ? 'grid-cols-2 lg:grid-cols-4 max-w-4xl' : 'grid-cols-3 max-w-lg'}`}>
                    <div className="rounded-lg border border-black/5 dark:border-white/10 bg-white/90 dark:bg-zinc-800/50 px-2.5 py-2 min-w-0 text-left shadow-sm">
                      <p className={`w-full ${GA4_LABEL_CLASS} leading-tight`}>
                        {t('dashboard.ga4TotalSessions')}
                      </p>
                      <p className={GA4_KPI_VALUE_CLASS}>
                        {formatIntLocale(ga4State.data.total_sessions, localeTag)}
                      </p>
                      <Ga4KpiYoY
                        delta={ga4State.data.yoy?.total_sessions_delta}
                        localeTag={localeTag}
                        hint={t('dashboard.ga4YoYHint')}
                      />
                    </div>
                    <div className="rounded-lg border border-orange-200/40 dark:border-orange-500/20 bg-gradient-to-br from-orange-50/80 to-white dark:from-orange-950/30 dark:to-zinc-800/50 px-2.5 py-2 min-w-0 text-left shadow-sm">
                      <p className={`w-full ${GA4_LABEL_CLASS} text-orange-900/80 dark:text-orange-200/90 leading-tight`}>
                        {t('dashboard.ga4AiSessions')}
                      </p>
                      <p className={GA4_KPI_VALUE_CLASS}>
                        {formatIntLocale(ga4State.data.ai_sessions, localeTag)}
                      </p>
                      <Ga4KpiYoY
                        delta={ga4State.data.yoy?.ai_sessions_delta}
                        localeTag={localeTag}
                        hint={t('dashboard.ga4YoYHint')}
                      />
                    </div>
                    <div className="rounded-lg border border-orange-200/40 dark:border-orange-500/20 bg-gradient-to-br from-sky-50/70 to-white dark:from-sky-950/25 dark:to-zinc-800/50 px-2.5 py-2 min-w-0 text-left shadow-sm">
                      <p className={`w-full ${GA4_LABEL_CLASS} text-sky-900/75 dark:text-sky-200/85 leading-tight`}>
                        {t('dashboard.ga4AiPct')}
                      </p>
                      <p className={GA4_KPI_VALUE_CLASS}>
                        {ga4State.data.ai_sessions_pct != null && !Number.isNaN(Number(ga4State.data.ai_sessions_pct))
                          ? `${Number(ga4State.data.ai_sessions_pct).toLocaleString(localeTag, { minimumFractionDigits: 0, maximumFractionDigits: 1 })} %`
                          : '—'}
                      </p>
                      <Ga4KpiYoY
                        delta={ga4State.data.yoy?.ai_sessions_pct_delta}
                        localeTag={localeTag}
                        pctPoints
                        hint={t('dashboard.ga4YoYHint')}
                      />
                    </div>
                    {ga4State.data.gsc ? (
                      <div className="rounded-lg border border-black/5 dark:border-white/10 bg-white/90 dark:bg-zinc-800/50 px-2.5 py-2 min-w-0 text-left shadow-sm">
                        <p className={`w-full ${GA4_LABEL_CLASS} leading-tight`}>
                          {t('dashboard.gscGoogleImpressions')}
                        </p>
                        <p className={GA4_KPI_VALUE_CLASS}>
                          {formatIntLocale(ga4State.data.gsc.impressions, localeTag)}
                        </p>
                        <p className="mt-1 text-[11px] font-normal leading-tight text-crece-muted dark:text-zinc-500">
                          {t('dashboard.gscIncludesAi')}
                        </p>
                      </div>
                    ) : null}
                  </div>
                  <div
                    className="flex flex-wrap items-end gap-2 self-start sm:justify-end"
                    role="group"
                    aria-label={t('dashboard.ga4PeriodSelect')}
                  >
                    <label className="flex flex-col gap-0.5">
                      <span className={`${GA4_BODY_SM} font-semibold text-crece-muted dark:text-zinc-400`}>
                        {t('dashboard.ga4DateFrom')}
                      </span>
                      <input
                        type="date"
                        value={ga4StartDraft}
                        max={ga4EndDraft}
                        disabled={ga4MetricsRefreshing}
                        onChange={(e) => setGa4StartDraft(e.target.value)}
                        onBlur={commitGa4StartDate}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.currentTarget.blur()
                          }
                        }}
                        className={GA4_DATE_INPUT_CLASS}
                      />
                    </label>
                    <label className="flex flex-col gap-0.5">
                      <span className={`${GA4_BODY_SM} font-semibold text-crece-muted dark:text-zinc-400`}>
                        {t('dashboard.ga4DateTo')}
                      </span>
                      <input
                        type="date"
                        value={ga4EndDraft}
                        min={ga4StartDraft}
                        max={new Date().toISOString().slice(0, 10)}
                        disabled={ga4MetricsRefreshing}
                        onChange={(e) => setGa4EndDraft(e.target.value)}
                        onBlur={commitGa4EndDate}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.currentTarget.blur()
                          }
                        }}
                        className={GA4_DATE_INPUT_CLASS}
                      />
                    </label>
                  </div>
                </div>
                <Ga4TrafficChart
                  timeseries={ga4State.data.sessions_timeseries}
                  localeTag={localeTag}
                />
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 w-full min-w-0 lg:items-start">
                  <div className="w-full min-w-0 flex flex-col rounded-xl border border-orange-200/35 dark:border-orange-500/20 bg-white/85 dark:bg-zinc-800/55 p-3 sm:p-4 shadow-sm">
                    <p className={`w-full text-left ${GA4_LABEL_CLASS} mb-3 shrink-0`}>
                      {t('dashboard.ga4AiTrafficBySource')}
                    </p>
                    {(ga4State.data.ai_traffic_by_source || []).length === 0 ? (
                      <p className={`w-full text-left ${GA4_MUTED_CLASS}`}>{t('dashboard.ga4AiTrafficBySourceEmpty')}</p>
                    ) : (
                      <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2 content-start">
                        {ga4State.data.ai_traffic_by_source.map((row) => (
                          <li
                            key={row.llm_key || row.session_source}
                            className={`flex items-center justify-between gap-2 rounded-lg border border-orange-200/55 dark:border-orange-500/25 bg-white/95 dark:bg-zinc-800/85 px-2.5 py-2 ${GA4_BODY_SM} shadow-sm`}
                          >
                            <span className="flex items-center gap-2.5 min-w-0">
                              <LlmProviderIcon provider={ga4LlmProvider(row.llm_key)} size="sm" />
                              <span className="font-medium text-crece-ink dark:text-zinc-100 truncate">
                                {ga4LlmLabel(t, row.llm_key, row.session_source)}
                              </span>
                            </span>
                            <span className={`${GA4_BODY_SM} font-bold tabular-nums text-crece-ink dark:text-zinc-100 shrink-0`}>
                              {formatIntLocale(row.sessions, localeTag)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div className="w-full min-w-0 flex flex-col rounded-xl border border-black/5 dark:border-white/10 bg-white/80 dark:bg-zinc-800/45 p-3 sm:p-4 shadow-sm">
                    <p className={`w-full text-left ${GA4_LABEL_CLASS} mb-3 shrink-0`}>
                      {t('dashboard.ga4TopPages')}
                    </p>
                    {(ga4State.data.top_pages || []).length === 0 ? (
                      <p className={`w-full text-left ${GA4_MUTED_CLASS}`}>{t('dashboard.ga4TopPagesEmpty')}</p>
                    ) : (
                      <ol className={`w-full flex-1 space-y-3 pl-4 list-decimal ${GA4_BODY_SM} text-crece-ink dark:text-zinc-100`}>
                        {ga4State.data.top_pages.map((pg, i) => {
                          const brandBase = brandUrlApi || summary?.brand_url
                          const pageHref = ga4PageHref(brandBase, pg)
                          const canLink = typeof pageHref === 'string' && pageHref.startsWith('http')
                          const detail = ga4PageDetail(pg)
                          const title = pg.title || pg.path
                          const showDetail = Boolean(detail) && detail !== title
                          return (
                            <li key={`${pg.host || ''}-${pg.path}-${i}`} className="break-words text-left pl-0.5">
                              {canLink ? (
                                <a
                                  href={pageHref}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="group block leading-snug hover:underline underline-offset-2 decoration-orange-400/70 dark:decoration-orange-400/50"
                                >
                                  <span className="block font-medium line-clamp-2">{title}</span>
                                  {showDetail ? (
                                    <span className="mt-0.5 block truncate text-xs font-normal text-crece-muted no-underline dark:text-zinc-500">
                                      {detail}
                                    </span>
                                  ) : null}
                                </a>
                              ) : (
                                <span className="block leading-snug">
                                  <span className="block font-medium line-clamp-2">{title}</span>
                                  {showDetail ? (
                                    <span className="mt-0.5 block truncate text-xs font-normal text-crece-muted dark:text-zinc-500">
                                      {detail}
                                    </span>
                                  ) : null}
                                </span>
                              )}
                            </li>
                          )
                        })}
                      </ol>
                    )}
                  </div>
                </div>
              </>
            )}
            <button
              type="button"
              disabled={ga4Disconnecting}
              onClick={async () => {
                setGa4Disconnecting(true)
                try {
                  await disconnectGa4()
                  await loadGa4()
                } catch (e) {
                  setGa4State((s) => ({ ...s, err: e?.message || t('dashboard.ga4DisconnectError') }))
                } finally {
                  setGa4Disconnecting(false)
                }
              }}
              className={`block w-full text-left ${GA4_BODY_SM} font-medium text-crece-muted hover:text-crece-ink dark:text-zinc-400 dark:hover:text-zinc-200 underline-offset-2 hover:underline disabled:opacity-50`}
            >
              {ga4Disconnecting ? t('dashboard.ga4Disconnecting') : t('dashboard.ga4DisconnectThisBrand')}
            </button>
          </div>
        )}
      </section>
      </RevealOnScroll>

      <RevealOnScroll className="min-w-0" delayMs={0}>
      <section className="crece-card relative mt-8 sm:mt-10 overflow-hidden border border-black/[0.07] dark:border-white/[0.1] bg-gradient-to-b from-white via-crece-mint-soft/25 to-white dark:from-zinc-900 dark:via-emerald-950/25 dark:to-zinc-900 shadow-[0_20px_50px_-24px_rgba(42,254,183,0.35)] dark:shadow-[0_24px_60px_-28px_rgba(42,254,183,0.12)]">
        <div
          className="pointer-events-none absolute -top-16 left-1/2 h-40 w-[min(100%,28rem)] -translate-x-1/2 rounded-full bg-crece-mint/30 blur-3xl dark:bg-crece-mint/15"
          aria-hidden
        />
        <div className="relative flex flex-col items-center text-center px-6 py-10 sm:px-10 sm:py-14 max-w-xl mx-auto">
          <p className="text-[11px] sm:text-xs font-semibold uppercase tracking-[0.14em] text-crece-muted dark:text-zinc-400">
            {t('dashboard.geoRankerImplementationKicker')}
          </p>
          <h2 className="mt-3 text-xl sm:text-2xl font-bold text-crece-ink dark:text-zinc-100 leading-tight tracking-tight text-balance">
            {t('dashboard.geoRankerImplementationTitle')}
          </h2>
          <p className="mt-4 text-sm sm:text-[0.9375rem] text-crece-muted dark:text-zinc-400 leading-relaxed text-balance">
            {t('dashboard.geoRankerImplementationBody')}
          </p>
          <a
            href="https://rankerstudio.com/es/contacto/?utm_source=crecerank&utm_medium=referral&utm_campaign=dashboard_geo_accionables"
            target="_blank"
            rel="noopener noreferrer"
            className="group mt-8 inline-flex items-center justify-center gap-2 rounded-2xl bg-crece-mint px-7 py-3.5 text-sm font-semibold text-zinc-950 shadow-md shadow-crece-mint/25 ring-1 ring-black/10 transition duration-200 hover:bg-crece-mint-hover hover:shadow-lg hover:shadow-crece-mint/30 hover:-translate-y-0.5 active:translate-y-0 active:shadow-md focus:outline-none focus-visible:ring-2 focus-visible:ring-crece-mint focus-visible:ring-offset-2 focus-visible:ring-offset-white dark:ring-white/15 dark:focus-visible:ring-offset-zinc-900"
          >
            <span>{t('dashboard.geoRankerImplementationButton')}</span>
            <svg
              className="h-4 w-4 shrink-0 transition-transform duration-200 group-hover:translate-x-0.5"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <path d="M7 17L17 7M17 7H7M17 7v10" />
            </svg>
          </a>
          <p className="mt-5 text-xs text-crece-muted/90 dark:text-zinc-500 tabular-nums">
            {t('dashboard.geoRankerImplementationDomain')}
          </p>
        </div>
      </section>
      </RevealOnScroll>
      </>
      )}

      <OnboardingTour
        storageKey={ONBOARDING_DASHBOARD_KEY}
        steps={DASHBOARD_TOUR_STEPS}
        enabled={dashboardTourEnabled}
        allowMobile={manualDashboardTour}
      />
    </div>
  )
}

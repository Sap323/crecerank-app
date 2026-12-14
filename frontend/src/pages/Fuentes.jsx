import { Fragment, useState, useEffect, useLayoutEffect, useMemo } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router-dom'
import { useSourcesPanel, sourcesListFromPayload } from '../hooks/useSourcesPanel.js'
import PageLoadingSplash from '../components/PageLoadingSplash.jsx'
import { sourceUrlWithUtm } from '../utils/sourceLinks.js'
import { textIncludesSourceQuery } from '../utils/sourceSearch.js'
import { getPanel, getPromptsRaw, getSources } from '../api'
import { readScanBundle, writeScanBundlePatch } from '../utils/scanBundleCache.js'
import { useAnalysisProviderCacheKey, useEffectiveViewProviders } from '../hooks/useAnalysisProviderCacheKey.js'
import {
  mergeSourcesByUrl,
  mergeSourcesByDomain,
  countSourcesByUrlCategory,
  urlDedupeKey,
} from '../utils/mergeSourcesByUrl.js'
import { formatGlobalRelevanceTooltip } from '../utils/relevanceTooltip.js'
import { useI18n } from '../i18n/I18nContext.jsx'
import { useAnalysisProvider } from '../context/AnalysisProviderContext.jsx'
import { usePromptSet } from '../context/PromptSetContext.jsx'
import { searchParamsKeepingPromptSet } from '../utils/promptSetStorage.js'
import { AnalysisProviderMultiSelect } from '../components/AnalysisProviderMultiSelect.jsx'
import {
  clampViewProvidersToScan,
  readStoredViewProviders,
  writeStoredViewProviders,
} from '../utils/analysisViewProvidersStorage.js'
import { GeoTooltip, GeoTooltipTitle } from '../components/GeoTooltip.jsx'
import {
  categoryLabel,
  UrlCategoryBadge,
} from '../components/SourceUrlCategoryBadge.jsx'
import { DomainRelevanceHistoryEmbed } from '../components/DomainRelevanceHistoryView.jsx'
import { downloadSourcesCsv } from '../utils/sourcesExportCsv.js'
import FaviconWithFallbacks from '../components/FaviconWithFallbacks.jsx'

/** Pestañas del bloque «Fuentes agrupadas por dominio» (alineado al diseño del panel). */
const DOMAIN_TYPE_TABS = ['', 'reference', 'corporate', 'ugc', 'editorial']

const PIE_CATEGORY_ORDER = ['own_brand', 'corporate', 'editorial', 'ugc', 'reference', 'other']
const SOURCES_PAGE_SIZE = 20

function visiblePageNumbers(page, pageCount) {
  if (pageCount <= 7) return Array.from({ length: pageCount }, (_, i) => i + 1)
  const picked = new Set([1, pageCount, page - 1, page, page + 1])
  const nums = [...picked].filter((n) => n >= 1 && n <= pageCount).sort((a, b) => a - b)
  const items = []
  for (const n of nums) {
    if (items.length && n - items[items.length - 1] > 1) items.push('ellipsis')
    items.push(n)
  }
  return items
}

function SourcesPagination({ page, pageCount, onChange, t }) {
  if (pageCount <= 1) return null
  return (
    <nav
      className="mt-4 flex flex-wrap items-center justify-center gap-1.5"
      aria-label={t('fuentes.paginationAria')}
    >
      <button
        type="button"
        disabled={page <= 1}
        onClick={() => onChange(page - 1)}
        className="rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-crece-ink hover:border-crece-mint disabled:cursor-not-allowed disabled:opacity-40 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
      >
        {t('fuentes.paginationPrev')}
      </button>
      {visiblePageNumbers(page, pageCount).map((item, index) =>
        item === 'ellipsis' ? (
          <span key={`e-${index}`} className="px-1 text-xs text-crece-muted" aria-hidden>
            …
          </span>
        ) : (
          <button
            key={item}
            type="button"
            aria-label={t('fuentes.paginationPage', { n: item })}
            aria-current={item === page ? 'page' : undefined}
            onClick={() => onChange(item)}
            className={`min-w-8 rounded-lg px-2.5 py-1.5 text-xs font-semibold tabular-nums ${
              item === page
                ? 'bg-crece-mint text-zinc-950'
                : 'border border-zinc-200 bg-white text-crece-ink hover:border-crece-mint dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100'
            }`}
          >
            {item}
          </button>
        ),
      )}
      <button
        type="button"
        disabled={page >= pageCount}
        onClick={() => onChange(page + 1)}
        className="rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-crece-ink hover:border-crece-mint disabled:cursor-not-allowed disabled:opacity-40 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
      >
        {t('fuentes.paginationNext')}
      </button>
    </nav>
  )
}

function formatScanOptionLabel(startedAt, visibilityPct, localeTag, noDateLabel) {
  let dateStr = noDateLabel
  if (startedAt) {
    try {
      dateStr = new Date(startedAt).toLocaleString(localeTag, {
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
  const v =
    visibilityPct != null && !Number.isNaN(Number(visibilityPct))
      ? `${Number(visibilityPct) % 1 === 0 ? Math.round(Number(visibilityPct)) : Number(visibilityPct).toFixed(1)}%`
      : '—'
  return `${dateStr} · ${v}`
}

function formatPublishedDate(value, localeTag) {
  const raw = value == null ? '' : String(value).trim()
  if (!raw) return '—'
  try {
    const date = /^\d{4}-\d{2}-\d{2}$/.test(raw) ? new Date(`${raw}T00:00:00`) : new Date(raw)
    if (Number.isNaN(date.getTime())) return '—'
    return date.toLocaleDateString(localeTag, { day: '2-digit', month: 'short', year: 'numeric' })
  } catch {
    return '—'
  }
}

function SearchIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" className="h-4 w-4 shrink-0 text-crece-muted">
      <circle cx="9" cy="9" r="6" stroke="currentColor" strokeWidth="1.6" />
      <path d="M13.5 13.5L17 17" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

/** Misma familia que el anillo de visibilidad (#2AFEB7); resto: tonos distintos, luminosidad similar (~58–62%). */
const PIE_SLICE_COLORS = {
  own_brand: '#2AFEB7',
  corporate: '#F47296',
  editorial: '#F59E42',
  ugc: '#B794F6',
  reference: '#5EC8F2',
  other: '#A8B0BA',
}

function domainFromUrl(url) {
  const u = (url || '').trim()
  if (!u) return null
  try {
    const parsed = new URL(u.startsWith('http') ? u : `https://${u}`)
    return (parsed.hostname || '').replace(/^www\./i, '') || null
  } catch {
    return null
  }
}

/** Nombre para mostrar: título de la cita o sitio derivado del dominio. */
function sourceDisplayName(s) {
  const lab = (s.label || '').trim()
  if (lab && !/^https?:\/\//i.test(lab) && lab.length > 1) return lab
  const raw = (s.url || '').trim()
  if (!raw) return '—'
  try {
    const url = new URL(raw.startsWith('http') ? raw : `https://${raw}`)
    const host = url.hostname.replace(/^www\./i, '')
    if (!host) return raw.slice(0, 48)
    const seg = host.split('.').filter(Boolean)
    const main = seg.length >= 2 ? seg[seg.length - 2] : seg[0]
    if (!main) return host
    return main.charAt(0).toUpperCase() + main.slice(1)
  } catch {
    return raw.slice(0, 48)
  }
}

function SourceFavicon({ domain }) {
  const { t } = useI18n()
  return (
    <FaviconWithFallbacks
      hostOrUrl={domain}
      size={16}
      sources="cdn"
      title={t('fuentes.faviconTitle')}
      className="inline-flex h-4 w-4 shrink-0 items-center justify-center overflow-hidden"
      imgClassName="h-4 w-4 object-contain"
      fallback={<span className="text-[9px] font-bold leading-none text-crece-muted">?</span>}
    />
  )
}

const PAGE_PATH_DISPLAY_MAX = 96

/** Ruta/host completo para tooltips (sin recortar). */
function fullPageDisplayPath(s) {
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

/** Si el payload viejo no trae page_display (cache), derivar de la URL. Texto largo se recorta; el `title` de la fila muestra el completo. */
function pageDisplayForSource(s) {
  const full = fullPageDisplayPath(s)
  if (!full) return '—'
  return full.length > PAGE_PATH_DISPLAY_MAX ? full.slice(0, PAGE_PATH_DISPLAY_MAX) : full
}

function sourceMatchesQuery(s, q, categoryLabelFn) {
  const hay = [
    s.page_display,
    pageDisplayForSource(s),
    sourceDisplayName(s),
    s.page_key,
    s.url,
    s.label,
    s.description,
    s.url_category,
    categoryLabelFn(s.url_category),
  ]
    .filter(Boolean)
    .join(' ')
  return textIncludesSourceQuery(hay, q)
}

function sourceMatchesType(s, typeFilter) {
  if (!typeFilter) return true
  const c = (s.url_category || 'other').toLowerCase()
  return c === String(typeFilter).toLowerCase()
}

function sourceMatchesFilters(s, q, typeFilter, categoryLabelFn) {
  return sourceMatchesQuery(s, q, categoryLabelFn) && sourceMatchesType(s, typeFilter)
}

function urlMatchesProvider(urlKey, providerFilter, sourceKeysByProvider) {
  if (!providerFilter) return true
  const set = sourceKeysByProvider?.get(providerFilter)
  if (!set || set.size === 0) return false
  return set.has(urlKey)
}

/** URLs de un dominio que cumplen búsqueda + tipo + modelo IA. */
function urlsForGroupDisplay(group, filterQ, typeFilter, providerFilter, sourceKeysByProvider, categoryLabelFn) {
  const base = group.urls || []
  let out = base.filter((u) => sourceMatchesType(u, typeFilter))
  if (providerFilter) {
    out = out.filter((u) => urlMatchesProvider(urlDedupeKey(u), providerFilter, sourceKeysByProvider))
  }
  const needle = (filterQ || '').trim().toLowerCase()
  if (!needle) return out
  const domainHit = (group.domain || '').toLowerCase().includes(needle)
  if (domainHit) return out
  return out.filter((u) => sourceMatchesQuery(u, filterQ, categoryLabelFn))
}

const PROVIDER_ORDER = ['chatgpt', 'aioverview', 'gemini', 'perplexity', 'bingaimode', 'copilot', 'aimode', 'claude', 'google']

function normalizeProviderForSources(p) {
  const k = String(p || '').trim().toLowerCase()
  if (k === 'google') return 'aioverview'
  return k
}

function providerLabel(provider, t) {
  const key = normalizeProviderForSources(provider)
  const i18nKey = `fuentes.modelCard.providers.${key}`
  const tr = t(i18nKey)
  if (tr !== i18nKey) return tr
  const labels = {
    chatgpt: 'ChatGPT',
    perplexity: 'Perplexity',
    gemini: 'Gemini',
    aioverview: 'Google AI',
    bingaimode: 'Bing AI Mode',
    copilot: 'Copilot',
    aimode: 'Google AI Mode',
    claude: 'Claude',
  }
  return labels[key] || key
}

function providerDotClass(provider) {
  const key = normalizeProviderForSources(provider)
  if (key === 'chatgpt') return 'bg-emerald-400'
  if (key === 'perplexity') return 'bg-cyan-400'
  if (key === 'gemini') return 'bg-violet-400'
  if (key === 'aioverview') return 'bg-blue-400'
  if (key === 'bingaimode') return 'bg-blue-600'
  if (key === 'copilot') return 'bg-indigo-400'
  if (key === 'aimode') return 'bg-sky-400'
  if (key === 'claude') return 'bg-orange-400'
  return 'bg-zinc-400'
}

function SourcesTypeBreakdownCard({ mergedByUrl, filterType, onSelectTypeFilter, t }) {
  const { counts, total } = useMemo(() => countSourcesByUrlCategory(mergedByUrl), [mergedByUrl])
  if (total <= 0) return null
  const legend = PIE_CATEGORY_ORDER.map((cat) => {
    const n = counts[cat] || 0
    const p = total > 0 ? (n / total) * 100 : 0
    return { cat, n, p }
  })
    .filter((x) => x.n > 0)
    .sort((a, b) => b.p - a.p)
  if (legend.length === 0) return null
  return (
    <section className="crece-card overflow-hidden">
      <div className="border-b border-black/6 px-4 py-3 dark:border-white/10">
        <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('fuentes.typeCardTitle')}</h3>
      </div>
      <ul className="space-y-2 p-4">
        {legend.map(({ cat, p }) => {
          const pct = Math.max(2, Math.round(p))
          const active = String(filterType || '').toLowerCase() === String(cat)
          return (
            <li key={cat}>
              <button
                type="button"
                title={t('fuentes.typeFilterFromChart')}
                aria-pressed={active}
                onClick={() => onSelectTypeFilter?.(cat)}
                className={`grid w-full grid-cols-[1fr_5.5rem_2.5rem] items-center gap-2 rounded-lg px-1 py-1 text-left transition-colors ${
                  active ? 'bg-gray-50 dark:bg-zinc-800/60' : 'hover:bg-gray-50/80 dark:hover:bg-zinc-800/40'
                }`}
              >
                <span className="flex min-w-0 items-center gap-2">
                  <span
                    className="h-2.5 w-2.5 shrink-0 rounded-full"
                    style={{ backgroundColor: PIE_SLICE_COLORS[cat] || PIE_SLICE_COLORS.other }}
                    aria-hidden
                  />
                  <span className="truncate text-sm text-crece-ink dark:text-zinc-100">{categoryLabel(cat, t)}</span>
                </span>
                <span className="h-1.5 w-full overflow-hidden rounded-full bg-gray-200/90 dark:bg-zinc-800">
                  <span
                    className="block h-full rounded-full"
                    style={{ width: `${pct}%`, backgroundColor: PIE_SLICE_COLORS[cat] || PIE_SLICE_COLORS.other }}
                  />
                </span>
                <span className="text-right text-sm font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
                  {Math.round(p)}%
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function SourcesByModelCard({ rows, loading, t }) {
  return (
    <section className="crece-card overflow-hidden">
      <div className="border-b border-black/6 px-4 py-3 dark:border-white/10">
        <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('fuentes.modelCard.title')}</h3>
      </div>
      {loading ? (
        <p className="p-4 text-sm text-crece-muted dark:text-zinc-400">{t('fuentes.modelCard.loading')}</p>
      ) : rows.length === 0 ? (
        <p className="p-4 text-sm text-crece-muted dark:text-zinc-400">{t('fuentes.modelCard.empty')}</p>
      ) : (
        <ul className="space-y-2 p-4">
          {rows.map((row) => {
            const max = Math.max(1, rows[0]?.count || 1)
            const pct = Math.max(6, Math.round((row.count / max) * 100))
            return (
              <li key={row.provider}>
                <div className="grid grid-cols-[1fr_5.5rem_2.5rem] items-center gap-2 px-1 py-1">
                  <span className="flex min-w-0 items-center gap-2">
                    <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${providerDotClass(row.provider)}`} aria-hidden />
                    <span className="truncate text-sm text-crece-ink dark:text-zinc-100">
                      {providerLabel(row.provider, t)}
                    </span>
                  </span>
                  <span className="h-1.5 w-full overflow-hidden rounded-full bg-gray-200/90 dark:bg-zinc-800">
                    <span className="block h-full rounded-full bg-crece-mint" style={{ width: `${pct}%` }} />
                  </span>
                  <span className="text-right text-sm font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
                    {row.count}
                  </span>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function SortColumnHeader({
  sortBy,
  sortDesc,
  sortKey,
  label,
  title,
  onToggleSort,
  align = 'center',
  className = '',
  tooltipLabel,
  tooltipTitle,
  tooltipBody,
}) {
  const active = sortBy === sortKey
  const icon = active ? (sortDesc ? '↓' : '↑') : '↕'
  const thAlign =
    align === 'center' ? 'text-center' : align === 'right' ? 'text-right' : 'text-left'
  const btnAlign =
    align === 'center' ? 'justify-center' : align === 'right' ? 'justify-end' : 'justify-start'
  const labelNode =
    tooltipLabel && tooltipBody ? (
      <GeoTooltip
        label={tooltipLabel}
        triggerContent={label}
        buttonClassName="text-[11px] font-medium text-crece-muted dark:text-zinc-400"
        maxWidth={300}
      >
        {tooltipTitle ? <GeoTooltipTitle>{tooltipTitle}</GeoTooltipTitle> : null}
        <p className="text-sm text-crece-ink dark:text-zinc-100">{tooltipBody}</p>
      </GeoTooltip>
    ) : (
      <span>{label}</span>
    )
  return (
    <th
      className={`${thAlign} py-2.5 font-medium text-crece-muted dark:text-zinc-400 text-[11px] align-middle ${className}`.trim()}
    >
      <span className={`inline-flex w-full min-h-[1.25rem] items-center ${btnAlign} gap-1.5`}>
        {labelNode}
        <button
          type="button"
          onClick={() => onToggleSort(sortKey)}
          title={title}
          aria-label={title}
          className="group inline-flex items-center font-medium text-crece-muted dark:text-zinc-400 text-[11px] hover:text-crece-ink dark:hover:text-zinc-200"
        >
          <span
            className="inline-flex h-4 w-4 shrink-0 items-center justify-center text-[0.7rem] font-normal leading-none text-crece-muted/80 dark:text-zinc-500 group-hover:text-crece-ink/80 dark:group-hover:text-zinc-300"
            aria-hidden
          >
            {icon}
          </span>
        </button>
      </span>
    </th>
  )
}

function SourcesTableHead({ sortBy, sortDesc, onToggleSort, grouped }) {
  const { t } = useI18n()
  return (
    <thead>
      <tr className="bg-zinc-50/85 dark:bg-zinc-900/90 border-b border-zinc-200/75 dark:border-white/10">
        <th className="text-left py-2.5 px-3 font-medium text-crece-muted dark:text-zinc-400 text-[11px] min-w-0 align-middle">
          {grouped ? (
            <GeoTooltip
              label={t('fuentes.colDomainInfoLabel')}
              triggerContent={t('fuentes.colDomain')}
              buttonClassName="text-[11px] font-medium text-crece-muted dark:text-zinc-400"
              maxWidth={300}
            >
              <GeoTooltipTitle>{t('fuentes.colDomainInfoTitle')}</GeoTooltipTitle>
              <p className="text-sm text-crece-ink dark:text-zinc-100">{t('fuentes.colDomainInfoP1')}</p>
            </GeoTooltip>
          ) : (
            <GeoTooltip
              label={t('fuentes.colUrlTitle')}
              triggerContent={t('fuentes.colUrl')}
              buttonClassName="text-[11px] font-medium text-crece-muted dark:text-zinc-400"
              maxWidth={300}
            >
              <GeoTooltipTitle>{t('fuentes.colUrl')}</GeoTooltipTitle>
              <p className="text-sm text-crece-ink dark:text-zinc-100">{t('fuentes.colUrlTitle')}</p>
            </GeoTooltip>
          )}
        </th>
        <SortColumnHeader
          sortBy={sortBy}
          sortDesc={sortDesc}
          sortKey="relevance"
          label={t('fuentes.colRelevance')}
          align="center"
          onToggleSort={onToggleSort}
          title={t('fuentes.colRelevanceSortTitle')}
          className="shrink-0 px-1.5 w-[4.7rem] min-w-[4.7rem]"
          tooltipLabel={t('fuentes.colRelevanceInfoLabel')}
          tooltipTitle={t('fuentes.colRelevanceInfoTitle')}
          tooltipBody={t('fuentes.colRelevanceInfoP1')}
        />
        <SortColumnHeader
          sortBy={sortBy}
          sortDesc={sortDesc}
          sortKey="citations"
          label={t('fuentes.colCitations')}
          align="center"
          onToggleSort={onToggleSort}
          title={t('fuentes.colCitationsSortTitle')}
          className="shrink-0 px-1.5 w-[7.4rem]"
          tooltipLabel={grouped ? t('fuentes.colCitationsTitle') : t('fuentes.colUrlCitationsTitle')}
          tooltipTitle={t('fuentes.colCitations')}
          tooltipBody={grouped ? t('fuentes.colCitationsTitle') : t('fuentes.colUrlCitationsTitle')}
        />
        {grouped ? null : (
          <th className="text-center py-2.5 px-1.5 font-medium text-crece-muted dark:text-zinc-400 text-[11px] shrink-0 align-middle">
            <GeoTooltip
              label={t('fuentes.colDateTitle')}
              triggerContent={t('fuentes.colDate')}
              buttonClassName="text-[11px] font-medium text-crece-muted dark:text-zinc-400"
              maxWidth={300}
            >
              <GeoTooltipTitle>{t('fuentes.colDate')}</GeoTooltipTitle>
              <p className="text-sm text-crece-ink dark:text-zinc-100">{t('fuentes.colDateTitle')}</p>
            </GeoTooltip>
          </th>
        )}
        <th className="text-center py-2.5 px-2 font-medium text-crece-muted dark:text-zinc-400 text-[11px] shrink-0 align-middle">
          <GeoTooltip
            label={t('fuentes.colTypeInfoLabel')}
            triggerContent={t('fuentes.colType')}
            buttonClassName="text-[11px] font-medium text-crece-muted dark:text-zinc-400"
            maxWidth={300}
          >
            <GeoTooltipTitle>{t('fuentes.colTypeInfoTitle')}</GeoTooltipTitle>
            <p className="text-sm text-crece-ink dark:text-zinc-100">{t('fuentes.colTypeInfoP1')}</p>
          </GeoTooltip>
        </th>
        <SortColumnHeader
          sortBy={sortBy}
          sortDesc={sortDesc}
          sortKey="mentions"
          label={t('fuentes.colYourBrand')}
          align="center"
          onToggleSort={onToggleSort}
          title={t('fuentes.colYourBrandSortTitle')}
          className="shrink-0 px-2 leading-tight"
        />
      </tr>
    </thead>
  )
}

function BrandMentionBadge({ mentions, t, pending = false }) {
  if (pending) {
    return (
      <span
        className="inline-block text-[11px] font-semibold px-2 py-0.5 rounded-full bg-gray-100 text-crece-muted dark:bg-zinc-800 dark:text-zinc-300 dark:border dark:border-white/10"
        title={t('fuentes.mentionsPendingTitle')}
      >
        {t('dashboard.sectionLoading')}
      </span>
    )
  }
  const state = mentions === true ? 'yes' : mentions === false ? 'no' : 'unknown'
  const label =
    state === 'yes' ? t('common.yes') : state === 'no' ? t('common.no') : t('fuentes.mentionsUnverified')
  const title = state === 'unknown' ? t('fuentes.mentionsUnverifiedTitle') : t('fuentes.mentionsRowTitle')
  const tone =
    state === 'yes'
      ? 'bg-crece-mint-soft text-crece-ink dark:bg-emerald-950/55 dark:text-emerald-100 dark:border dark:border-emerald-500/30'
      : state === 'unknown'
        ? 'bg-amber-50 text-amber-950 dark:bg-amber-950/40 dark:text-amber-100 dark:border dark:border-amber-500/30'
        : 'bg-gray-100 text-crece-muted dark:bg-zinc-800 dark:text-zinc-300 dark:border dark:border-white/10'
  return (
    <span className={`inline-block text-[11px] font-semibold px-2 py-0.5 rounded-full ${tone}`} title={title}>
      {label}
    </span>
  )
}

function TypeOrPendingBadge({ cat, pending, t }) {
  if (pending) {
    return (
      <span
        className="inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold bg-zinc-100 text-zinc-700 border-zinc-200/90 dark:bg-zinc-800/70 dark:text-zinc-200 dark:border-white/12"
        title={t('fuentes.typePendingTitle')}
      >
        {t('dashboard.sectionLoading')}
      </span>
    )
  }
  return <UrlCategoryBadge cat={cat} />
}

function urlCitationCount(u) {
  const meta = u?.relevance_meta
  const n = meta?.citations_url_scan ?? meta?.citations_url
  if (n != null && !Number.isNaN(Number(n))) return Math.max(0, Number(n))
  return 1
}

function ExpandedUrlRow({ u, t, mentionsPending = false }) {
  const uh = sourceUrlWithUtm(u.url)
  const urel =
    u.relevance_score != null && !Number.isNaN(Number(u.relevance_score))
      ? Math.round(Number(u.relevance_score))
      : null
  const cites = urlCitationCount(u)
  const title = sourceDisplayName(u)
  const subtitle = pageDisplayForSource(u)
  return (
    <tr className="bg-zinc-50/65 dark:bg-zinc-900/60 border-b border-zinc-200/70 dark:border-white/10">
      <td className="py-2.5 px-3 min-w-0 align-middle">
        <a
          href={uh}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-2 min-w-0 pl-9 sm:pl-10 group"
          title={`${u.url || ''}${t('fuentes.rowLinkTitleSuffix')}`}
        >
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-semibold text-crece-ink dark:text-zinc-100 group-hover:underline">
              {title}
            </span>
            {subtitle && subtitle !== title ? (
              <span className="block truncate text-xs font-normal text-zinc-400 dark:text-zinc-500">
                {subtitle}
              </span>
            ) : null}
          </span>
        </a>
      </td>
      <td className="py-2.5 px-2 text-center tabular-nums font-semibold text-crece-ink dark:text-zinc-100 align-middle whitespace-nowrap">
        <span title={formatGlobalRelevanceTooltip(u.relevance_meta)}>{urel != null ? `${urel}%` : '—'}</span>
      </td>
      <td className="py-2.5 px-2 text-center tabular-nums font-semibold text-crece-ink dark:text-zinc-100 align-middle whitespace-nowrap">
        <span title={t('fuentes.colCitationsTitle')}>{cites}</span>
      </td>
      <td className="py-2.5 px-3 text-left whitespace-nowrap align-middle">
        <TypeOrPendingBadge cat={u.url_category} pending={mentionsPending} t={t} />
      </td>
      <td className="py-2.5 px-3 text-center align-middle">
        <BrandMentionBadge mentions={u.mentions_brand} t={t} pending={mentionsPending} />
      </td>
    </tr>
  )
}

function FlatUrlRow({ source, t, localeTag, mentionsPending = false }) {
  const domain = domainFromUrl(source.url)
  const href = sourceUrlWithUtm(source.url)
  const relevance =
    source.relevance_score != null && !Number.isNaN(Number(source.relevance_score))
      ? Math.round(Number(source.relevance_score))
      : null
  const title = sourceDisplayName(source)
  const subtitle = pageDisplayForSource(source)
  return (
    <tr className="border-b border-zinc-200/75 dark:border-white/10 hover:bg-zinc-50/70 dark:hover:bg-zinc-800/60 transition-colors">
      <td className="py-3 px-3 min-w-0 align-middle">
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-2.5 min-w-0 group"
          title={`${source.url || ''}${t('fuentes.rowLinkTitleSuffix')}`}
        >
          <SourceFavicon domain={domain} />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-semibold text-crece-ink dark:text-zinc-100 group-hover:underline">
              {title}
            </span>
            {subtitle && subtitle !== title ? (
              <span className="block truncate text-xs font-normal text-zinc-400 dark:text-zinc-500">
                {subtitle}
              </span>
            ) : null}
          </span>
        </a>
      </td>
      <td className="py-3 px-2 text-center tabular-nums font-semibold text-crece-ink dark:text-zinc-100 align-middle whitespace-nowrap">
        <span title={formatGlobalRelevanceTooltip(source.relevance_meta)}>
          {relevance != null ? `${relevance}%` : '—'}
        </span>
      </td>
      <td className="py-3 px-2 text-center tabular-nums font-semibold text-crece-ink dark:text-zinc-100 align-middle whitespace-nowrap">
        <span title={t('fuentes.colUrlCitationsTitle')}>{urlCitationCount(source)}</span>
      </td>
      <td className="py-3 px-2 text-center text-xs text-crece-muted dark:text-zinc-300 align-middle whitespace-nowrap">
        <span title={source.published_at || undefined}>{formatPublishedDate(source.published_at, localeTag)}</span>
      </td>
      <td className="py-3 px-3 text-left whitespace-nowrap align-middle">
        <TypeOrPendingBadge cat={source.url_category} pending={mentionsPending} t={t} />
      </td>
      <td className="py-3 px-3 text-center align-middle">
        <BrandMentionBadge mentions={source.mentions_brand} t={t} pending={mentionsPending} />
      </td>
    </tr>
  )
}

function SourcesDomainFilters({
  filterType,
  onTypeChange,
  filterQ,
  onSearchChange,
  grouped = true,
  t,
}) {
  return (
    <div className="rounded-xl border border-zinc-200/80 bg-zinc-50/90 dark:border-white/10 dark:bg-zinc-900/50 px-2.5 py-2 sm:px-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:flex-nowrap sm:items-center sm:gap-2">
        <div
          className="flex flex-wrap items-center gap-1 sm:shrink-0"
          role="tablist"
          aria-label={grouped ? t('fuentes.domainFilters.typeTabsAria') : t('fuentes.domainFilters.urlTypeTabsAria')}
        >
          {DOMAIN_TYPE_TABS.map((value) => {
            const active = filterType === value
            const label = value ? t(`fuentes.categoryTabs.${value}`) : t('fuentes.categoryTabs.all')
            return (
              <button
                key={value || 'all'}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => onTypeChange(value)}
                className={`shrink-0 rounded-lg px-2.5 py-1 text-xs font-semibold whitespace-nowrap transition-colors ${
                  active
                    ? 'bg-crece-mint-soft text-crece-ink shadow-sm dark:bg-emerald-950/70 dark:text-emerald-100'
                    : 'text-crece-muted hover:text-crece-ink hover:bg-white/80 dark:text-zinc-400 dark:hover:text-zinc-100 dark:hover:bg-zinc-800/80'
                }`}
              >
                {label}
              </button>
            )
          })}
        </div>
        <label
          className="relative w-full sm:min-w-[10rem] sm:flex-1"
          htmlFor="fuentes-domain-search"
        >
          <span className="sr-only">{t('fuentes.searchLabel')}</span>
          <span className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2">
            <SearchIcon />
          </span>
          <input
            id="fuentes-domain-search"
            type="search"
            value={filterQ}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder={grouped ? t('fuentes.searchPlaceholderDomain') : t('fuentes.searchPlaceholderUrl')}
            title={t('fuentes.searchInputTitle')}
            className="w-full rounded-lg border border-gray-200 bg-white py-1.5 pl-7 pr-2 text-xs text-crece-ink placeholder:text-crece-muted focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15"
          />
        </label>
      </div>
    </div>
  )
}

function DomainGroupRows({ group, urlsToShow, expanded, onToggle, rowKey, t, mentionsPending = false }) {
  const urls = urlsToShow != null ? urlsToShow : group.urls || []
  const s = group
  const rel = s.relevance_score != null && !Number.isNaN(Number(s.relevance_score)) ? Math.round(Number(s.relevance_score)) : null
  const dom = s.domain || domainFromUrl(s.url)
  const href = sourceUrlWithUtm(s.url)
  const linkTitle = `${s.url || ''}${t('fuentes.rowLinkTitleSuffix')}`
  const canExpand = urls.length > 0

  return (
    <>
      <tr className="border-b border-zinc-200/75 dark:border-white/10 hover:bg-zinc-50/70 dark:hover:bg-zinc-800/60 transition-colors">
        <td className="py-3 px-3 min-w-0 align-middle">
          <div className="flex gap-2 items-center min-w-0 overflow-hidden">
            <button
              type="button"
              onClick={onToggle}
              disabled={!canExpand}
              className={`shrink-0 h-8 w-8 flex items-center justify-center rounded-lg border border-zinc-200 dark:border-white/10 text-crece-muted hover:bg-white dark:hover:bg-zinc-800 hover:text-crece-ink dark:hover:text-zinc-100 transition-colors ${!canExpand ? 'opacity-40 cursor-not-allowed' : ''}`}
              aria-expanded={expanded}
              aria-controls={`fuentes-urls-${rowKey}`}
              id={`fuentes-expand-${rowKey}`}
              title={expanded ? t('fuentes.collapseUrls') : t('fuentes.expandUrls')}
            >
              <span className="text-[10px] font-bold" aria-hidden>
                {expanded ? '▼' : '▶'}
              </span>
            </button>
            <SourceFavicon domain={dom} />
            <div className="min-w-0 flex-1">
              <a
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="text-crece-ink dark:text-zinc-100 font-semibold text-[14px] hover:text-crece-mint-hover hover:underline block truncate"
                title={linkTitle}
              >
                {dom || sourceDisplayName(s)}
              </a>
            </div>
          </div>
        </td>
        <td className="py-3 px-2 text-center tabular-nums font-semibold text-crece-ink dark:text-zinc-100 align-middle whitespace-nowrap">
          <span title={formatGlobalRelevanceTooltip(s.relevance_meta)}>{rel != null ? `${rel}%` : '—'}</span>
        </td>
        <td className="py-3 px-2 text-center tabular-nums font-semibold text-crece-ink dark:text-zinc-100 align-middle whitespace-nowrap">
          <span title={t('fuentes.colCitationsTitle')}>{s.citation_count ?? urls.length}</span>
        </td>
        <td className="py-3 px-3 text-left whitespace-nowrap align-middle">
          <TypeOrPendingBadge cat={s.url_category} pending={mentionsPending} t={t} />
        </td>
        <td className="py-3 px-3 text-center align-middle">
          <BrandMentionBadge mentions={s.mentions_brand} t={t} pending={mentionsPending} />
        </td>
      </tr>
      {expanded && canExpand ? (
        <>
          <tr
            className="bg-zinc-50/65 dark:bg-zinc-900/60 border-b border-zinc-200/70 dark:border-white/10"
            id={`fuentes-urls-${rowKey}`}
            role="region"
            aria-labelledby={`fuentes-expand-${rowKey}`}
          >
            <td colSpan={5} className="px-3 py-2">
              <p className="text-[10px] font-bold uppercase tracking-wide text-crece-muted dark:text-zinc-500">
                {t('fuentes.urlsForDomain', { n: urls.length })}
              </p>
            </td>
          </tr>
          {urls.map((u, j) => (
            <ExpandedUrlRow
              key={urlDedupeKey(u) || `${rowKey}-${j}`}
              u={u}
              t={t}
              mentionsPending={mentionsPending}
            />
          ))}
        </>
      ) : null}
    </>
  )
}

export default function Fuentes() {
  const { t, localeTag } = useI18n()
  const { user } = useOutletContext() || {}
  const canExportSources = Boolean(user?.is_platform_admin || user?.actor_is_platform_admin)
  const {
    enabled: analysisProviderEnabled,
    activeBrandId,
    setViewProviders,
    setScanViewProviders,
  } = useAnalysisProvider()
  const { promptSet } = usePromptSet()
  const [searchParams, setSearchParams] = useSearchParams()
  const scanId = searchParams.get('scan_id')?.trim() || null
  const globalViewProviders = useEffectiveViewProviders(scanId)
  const providerCacheKey = useAnalysisProviderCacheKey(scanId)
  const panelViewProviders = globalViewProviders.length > 0 ? globalViewProviders : null

  const { payload: data, loading } = useSourcesPanel(scanId, 0, providerCacheKey)
  const mentionsPending = Boolean(data?.brand_mentions_pending)
  const [panelMeta, setPanelMeta] = useState(() => readScanBundle(scanId, providerCacheKey)?.panel ?? null)
  const [promptsRaw, setPromptsRaw] = useState(null)
  const [modelsLoading, setModelsLoading] = useState(false)
  const [filterQ, setFilterQ] = useState('')
  const [filterType, setFilterType] = useState('')
  const [sortBy, setSortBy] = useState('citations')
  const [sortDesc, setSortDesc] = useState(true)
  const [expandedDomainKeys, setExpandedDomainKeys] = useState(() => new Set())
  const [sourceView, setSourceView] = useState('grouped')
  const [newSourcesOnly, setNewSourcesOnly] = useState(false)
  const [previousComparison, setPreviousComparison] = useState(null)
  const [newSourcesLoading, setNewSourcesLoading] = useState(false)
  const [newSourcesError, setNewSourcesError] = useState('')
  const [showTrends, setShowTrends] = useState(false)
  const [page, setPage] = useState(1)

  const onScanSelectChange = (nextScanId) => {
    setSourceView('grouped')
    setNewSourcesOnly(false)
    setPreviousComparison(null)
    setNewSourcesError('')
    setShowTrends(false)
    setPage(1)
    setSearchParams(searchParamsKeepingPromptSet(searchParams, { scanId: nextScanId || '' }), { replace: true })
  }

  useEffect(() => {
    if (!activeBrandId) return
    setViewProviders(readStoredViewProviders(activeBrandId, scanId))
  }, [activeBrandId, scanId, setViewProviders])

  useLayoutEffect(() => {
    let cancelled = false
    const cached = readScanBundle(scanId, providerCacheKey)?.panel
    if (cached) setPanelMeta(cached)
    getPanel(scanId, panelViewProviders)
      .then((d) => {
        if (!cancelled) {
          setPanelMeta(d || null)
          writeScanBundlePatch(scanId, { panel: d }, providerCacheKey)
        }
      })
      .catch(() => {
        if (!cancelled && !cached) setPanelMeta(null)
      })
    return () => {
      cancelled = true
    }
  }, [scanId, providerCacheKey, panelViewProviders, promptSet])

  useEffect(() => {
    const scanProvidersFromPanel = panelMeta?.scan_providers || panelMeta?.providers
    if (!activeBrandId || !Array.isArray(scanProvidersFromPanel) || scanProvidersFromPanel.length === 0) {
      return
    }
    const scanList = scanProvidersFromPanel.filter(Boolean)
    setScanViewProviders(scanList)
    setViewProviders((current) => {
      const source = current.length > 0 ? current : readStoredViewProviders(activeBrandId, scanId)
      const clamped = clampViewProvidersToScan(source, scanList)
      if (clamped.length === (current.length > 0 ? current.length : 0) && clamped.every((p, i) => p === current[i])) {
        return current
      }
      if (clamped.length !== source.length || clamped.some((p, i) => p !== source[i])) {
        writeStoredViewProviders(activeBrandId, scanId, clamped)
      }
      return clamped
    })
  }, [
    activeBrandId,
    scanId,
    panelMeta?.scan_providers,
    panelMeta?.providers,
    panelMeta?.scan_id,
    setScanViewProviders,
    setViewProviders,
  ])

  const mergedByUrl = useMemo(() => mergeSourcesByUrl(sourcesListFromPayload(data)), [data])

  const domainGroups = useMemo(() => mergeSourcesByDomain(mergedByUrl), [mergedByUrl])

  const topStats = useMemo(() => {
    const domains = domainGroups.length
    const urls = mergedByUrl.length
    const competitorPages = mergedByUrl.filter((u) => String(u.url_category || '').toLowerCase() === 'corporate').length
    const brandMentions = mergedByUrl.filter((u) => Boolean(u.mentions_brand)).length
    return { domains, urls, competitorPages, brandMentions }
  }, [domainGroups, mergedByUrl])

  useEffect(() => {
    const effectiveScanId = scanId || data?.scan_id || null
    let cancelled = false
    setModelsLoading(true)
    getPromptsRaw(effectiveScanId, panelViewProviders)
      .then((d) => {
        if (!cancelled) setPromptsRaw(d)
      })
      .catch(() => {
        if (!cancelled) setPromptsRaw(null)
      })
      .finally(() => {
        if (!cancelled) setModelsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scanId, data?.scan_id, providerCacheKey, panelViewProviders])

  const sourceKeysByProvider = useMemo(() => {
    const map = new Map()
    const prompts = Array.isArray(promptsRaw?.prompts) ? promptsRaw.prompts : []
    for (const prompt of prompts) {
      const byProvider = prompt?.by_provider || {}
      for (const [providerRaw, runs] of Object.entries(byProvider)) {
        const provider = normalizeProviderForSources(providerRaw)
        if (!map.has(provider)) map.set(provider, new Set())
        const bucket = map.get(provider)
        for (const run of runs || []) {
          for (const src of run?.sources || []) {
            const key = urlDedupeKey(src) || `${src?.url || ''}|${src?.label || ''}`
            if (key) bucket.add(key)
          }
        }
      }
    }
    return map
  }, [promptsRaw])

  const sourcesByModel = useMemo(() => {
    const providersWithData = [...sourceKeysByProvider.entries()]
      .filter(([, set]) => set && set.size > 0)
      .map(([provider]) => provider)
    const rows = providersWithData.map((provider) => ({
      provider,
      count: sourceKeysByProvider.get(provider)?.size ?? 0,
    }))
    rows.sort((a, b) => {
      if (b.count !== a.count) return b.count - a.count
      return (
        (PROVIDER_ORDER.indexOf(a.provider) === -1 ? 999 : PROVIDER_ORDER.indexOf(a.provider)) -
        (PROVIDER_ORDER.indexOf(b.provider) === -1 ? 999 : PROVIDER_ORDER.indexOf(b.provider))
      )
    })
    return rows
  }, [sourceKeysByProvider])

  const effectiveFilterProvider = ''
  const trendsViewProviders = globalViewProviders.length ? globalViewProviders : []
  const scanProviders = Array.isArray(panelMeta?.scan_providers)
    ? panelMeta.scan_providers.filter(Boolean)
    : Array.isArray(panelMeta?.providers)
      ? panelMeta.providers.filter(Boolean)
      : []
  const fuentesViewSelection =
    globalViewProviders.length > 0 ? globalViewProviders : scanProviders

  const handleFuentesViewChange = (nextProviders) => {
    const scanSet = new Set(scanProviders)
    const list = (nextProviders || []).filter((p) => scanSet.has(p))
    const clamped = clampViewProvidersToScan(list, scanProviders)
    if (activeBrandId) {
      writeStoredViewProviders(activeBrandId, scanId, clamped)
    }
    setViewProviders(clamped)
  }

  const scanOptions = Array.isArray(panelMeta?.completed_scans_select)
    ? panelMeta.completed_scans_select
    : []
  const scanSelectValue =
    scanId && scanOptions.some((s) => s.scan_id === scanId) ? scanId : ''
  const currentScanId = data?.scan_id || null
  const currentScanIndex = scanOptions.findIndex((option) => option.scan_id === currentScanId)
  const previousScanId =
    currentScanIndex >= 0 ? scanOptions[currentScanIndex + 1]?.scan_id || null : scanOptions[1]?.scan_id || null
  const isLatestAnalysis = !scanId && Boolean(currentScanId) && currentScanIndex === 0
  const comparisonIsCurrent =
    previousComparison?.currentScanId === currentScanId &&
    previousComparison?.previousScanId === previousScanId &&
    previousComparison?.providerCacheKey === providerCacheKey

  const domainViewRows = useMemo(() => {
    const labelFn = (cat) => categoryLabel(cat, t)
    return domainGroups
      .map((g, i) => {
        let displayUrls = urlsForGroupDisplay(
          g,
          filterQ,
          filterType,
          effectiveFilterProvider,
          sourceKeysByProvider,
          labelFn,
        )
        if (newSourcesOnly) {
          const previousKeys = comparisonIsCurrent ? previousComparison?.sourceKeys : null
          displayUrls = previousKeys
            ? displayUrls.filter((source) => !previousKeys.has(urlDedupeKey(source)))
            : []
        }
        if (!displayUrls.length) return null
        const hasFilter = Boolean(filterQ.trim() || filterType || effectiveFilterProvider || newSourcesOnly)
        const head =
          hasFilter && displayUrls.length
            ? {
                ...g,
                url: displayUrls[0].url,
                label: displayUrls[0].label,
                description: displayUrls[0].description,
                relevance_score: g.relevance_score ?? displayUrls[0].relevance_score,
                relevance_meta: g.relevance_meta ?? displayUrls[0].relevance_meta,
                url_category: displayUrls[0].url_category,
                mentions_brand: displayUrls.some((u) => u.mentions_brand),
                citation_count: displayUrls.length,
              }
            : g
        const rk = g.domain || urlDedupeKey(g.urls?.[0] || {}) || `g-${i}`
        return { rk, head, urlsToShow: hasFilter ? displayUrls : undefined }
      })
      .filter(Boolean)
  }, [
    domainGroups,
    filterQ,
    filterType,
    effectiveFilterProvider,
    sourceKeysByProvider,
    newSourcesOnly,
    comparisonIsCurrent,
    previousComparison,
    t,
  ])

  const sortedDomainViewRows = useMemo(() => {
    const arr = [...domainViewRows]
    arr.sort((a, b) => {
      const x = a.head
      const y = b.head
      let va
      let vb
      if (sortBy === 'relevance') {
        va = Number(x.relevance_score) || 0
        vb = Number(y.relevance_score) || 0
      } else if (sortBy === 'citations') {
        va = Number(x.citation_count) || 0
        vb = Number(y.citation_count) || 0
      } else {
        va = x.mentions_brand ? 1 : 0
        vb = y.mentions_brand ? 1 : 0
      }
      if (va !== vb) {
        const cmp = va < vb ? -1 : 1
        return sortDesc ? -cmp : cmp
      }
      const ra = Number(x.relevance_score) || 0
      const rb = Number(y.relevance_score) || 0
      if (ra !== rb) return rb - ra
      return String(x.domain || x.url || '').localeCompare(String(y.domain || y.url || ''))
    })
    return arr
  }, [domainViewRows, sortBy, sortDesc])

  const sortedUrlViewRows = useMemo(() => {
    const labelFn = (cat) => categoryLabel(cat, t)
    const previousKeys =
      newSourcesOnly && comparisonIsCurrent ? previousComparison?.sourceKeys : null
    const rows = mergedByUrl.filter(
      (source) =>
        (!newSourcesOnly || (previousKeys && !previousKeys.has(urlDedupeKey(source)))) &&
        sourceMatchesFilters(source, filterQ, filterType, labelFn) &&
        urlMatchesProvider(urlDedupeKey(source), effectiveFilterProvider, sourceKeysByProvider),
    )
    rows.sort((a, b) => {
      let va
      let vb
      if (sortBy === 'citations') {
        va = urlCitationCount(a)
        vb = urlCitationCount(b)
      } else if (sortBy === 'mentions') {
        va = a.mentions_brand ? 1 : 0
        vb = b.mentions_brand ? 1 : 0
      } else {
        va = Number(a.relevance_score) || 0
        vb = Number(b.relevance_score) || 0
      }
      if (va !== vb) {
        const cmp = va < vb ? -1 : 1
        return sortDesc ? -cmp : cmp
      }
      const relevanceDiff = (Number(b.relevance_score) || 0) - (Number(a.relevance_score) || 0)
      if (relevanceDiff) return relevanceDiff
      return String(a.url || '').localeCompare(String(b.url || ''))
    })
    return rows
  }, [
    mergedByUrl,
    newSourcesOnly,
    comparisonIsCurrent,
    previousComparison,
    filterQ,
    filterType,
    effectiveFilterProvider,
    sourceKeysByProvider,
    sortBy,
    sortDesc,
    t,
  ])

  const toggleUngroupedView = () => {
    setSourceView((current) => (current === 'grouped' ? 'all' : 'grouped'))
    setSortBy('relevance')
    setSortDesc(true)
    setPage(1)
  }

  const showNewSources = async () => {
    if (!isLatestAnalysis || newSourcesLoading) return
    if (newSourcesOnly) {
      setNewSourcesOnly(false)
      setNewSourcesError('')
      return
    }
    setNewSourcesOnly(true)
    setSortBy('relevance')
    setSortDesc(true)
    setNewSourcesError('')
    if (!previousScanId) {
      setPreviousComparison({
        currentScanId,
        previousScanId: null,
        providerCacheKey,
        sourceKeys: new Set(),
      })
      return
    }
    if (comparisonIsCurrent) return
    setNewSourcesLoading(true)
    try {
      const previousPayload = await getSources(previousScanId, providerCacheKey)
      const previousKeys = new Set(
        mergeSourcesByUrl(sourcesListFromPayload(previousPayload))
          .map((source) => urlDedupeKey(source))
          .filter(Boolean),
      )
      setPreviousComparison({
        currentScanId,
        previousScanId,
        providerCacheKey,
        sourceKeys: previousKeys,
      })
    } catch {
      setNewSourcesError(t('fuentes.newSourcesLoadError'))
      setNewSourcesOnly(false)
    } finally {
      setNewSourcesLoading(false)
    }
  }

  const toggleDomainExpanded = (rowKey) => {
    setExpandedDomainKeys((prev) => {
      const next = new Set(prev)
      if (next.has(rowKey)) next.delete(rowKey)
      else next.add(rowKey)
      return next
    })
  }

  const toggleSort = (key) => {
    if (sortBy === key) setSortDesc((d) => !d)
    else {
      setSortBy(key)
      setSortDesc(true)
    }
    setPage(1)
  }

  /** Mismo tipo otra vez (gráfica o leyenda) quita el filtro de tipo. */
  const selectOrClearTypeFilter = (cat) => {
    if (!cat) return
    setFilterType((prev) => (String(prev).toLowerCase() === String(cat).toLowerCase() ? '' : cat))
    setPage(1)
  }

  const exportSources = useMemo(() => {
    const rows = []
    for (const row of sortedDomainViewRows) {
      const urls = row.urlsToShow || row.head?.urls || []
      for (const source of urls) rows.push(source)
    }
    return rows
  }, [sortedDomainViewRows])

  const groupedView = sourceView === 'grouped'
  const visibleRows = groupedView ? sortedDomainViewRows : sortedUrlViewRows
  const pageCount = Math.max(1, Math.ceil(visibleRows.length / SOURCES_PAGE_SIZE))
  const safePage = Math.min(page, pageCount)
  const pagedRows = visibleRows.slice(
    (safePage - 1) * SOURCES_PAGE_SIZE,
    safePage * SOURCES_PAGE_SIZE,
  )

  useEffect(() => {
    setPage(1)
  }, [filterQ, filterType, effectiveFilterProvider, newSourcesOnly, scanId])

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])

  if (loading) {
    return (
      <PageLoadingSplash
        ariaLabel={t('fuentes.loadingAria')}
        title={t('fuentes.loadingTitle')}
        quipIntervalMs={5600}
      />
    )
  }
  const hasData = mergedByUrl.length > 0
  if (!hasData && data?.sources_rebuilding) {
    return (
      <div className="text-crece-muted py-12 flex flex-col items-center gap-3" role="status" aria-live="polite">
        <span
          className="h-8 w-8 rounded-full border-2 border-crece-mint/30 border-t-crece-mint animate-spin"
          aria-hidden
        />
        <p className="text-sm text-center max-w-sm">{t('fuentes.rebuilding')}</p>
      </div>
    )
  }
  if (!hasData) {
    return (
      <div className="text-crece-muted py-8">
        {t('fuentes.empty')}
      </div>
    )
  }

  const activeFilters = Boolean(filterQ.trim()) || Boolean(filterType) || Boolean(effectiveFilterProvider)

  return (
    <div className="w-full max-w-[1400px] mx-auto space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between lg:gap-8">
        <div className="min-w-0 max-w-2xl">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl sm:text-2xl font-bold text-crece-ink tracking-tight">{t('fuentes.title')}</h1>
            {analysisProviderEnabled && scanProviders.length > 1 ? (
              <div className="hidden md:block">
                <AnalysisProviderMultiSelect
                  viewOnly
                  savedProviders={fuentesViewSelection}
                  availableProviders={scanProviders}
                  onViewChange={handleFuentesViewChange}
                />
              </div>
            ) : null}
          </div>
          <p className="text-xs sm:text-sm text-crece-muted dark:text-zinc-400 mt-2 leading-relaxed">{t('fuentes.intro')}</p>
          {mentionsPending ? (
            <p className="text-xs text-crece-muted dark:text-zinc-400 mt-2" role="status">
              {t('fuentes.brandMentionsPending')}
            </p>
          ) : null}
          {scanId ? (
            <p className="text-xs text-crece-muted mt-2">
              {t('fuentes.scanByUrl')}{' '}
              <Link to="/fuentes" className="font-semibold text-crece-ink underline">
                {t('fuentes.viewLatest')}
              </Link>
            </p>
          ) : null}
        </div>
        {scanOptions.length > 0 ? (
          <div className="flex w-full shrink-0 flex-col gap-2 sm:w-auto sm:min-w-[min(100%,20rem)] lg:items-end">
            <label
              htmlFor="fuentes-scan-filter"
              className="text-xs font-semibold text-crece-muted dark:text-zinc-400 lg:text-right"
            >
              {t('dashboard.scanLabel')}
            </label>
            <select
              id="fuentes-scan-filter"
              value={scanSelectValue}
              onChange={(e) => onScanSelectChange(e.target.value)}
              className="w-full max-w-md rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15 dark:text-zinc-100 lg:ml-auto"
            >
              <option value="">{t('prompts.scanDefault')}</option>
              {scanOptions.map((s) => (
                <option key={s.scan_id} value={s.scan_id}>
                  {formatScanOptionLabel(s.started_at, s.visibility_pct, localeTag, t('dashboard.noDate'))}
                </option>
              ))}
            </select>
          </div>
        ) : null}
      </div>

      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label={t('fuentes.stats.sectionAria')}>
        <div className="rounded-xl border border-black/8 bg-white px-3 py-3 shadow-sm dark:border-white/10 dark:bg-zinc-900/85">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted dark:text-zinc-400">
            {t('fuentes.stats.domains')}
          </p>
          <p className="mt-1 text-2xl font-bold leading-none text-crece-ink dark:text-zinc-100 tabular-nums">
            {topStats.domains.toLocaleString()}
          </p>
          <p className="mt-1 text-[11px] text-crece-muted dark:text-zinc-500">{t('fuentes.stats.domainsSub')}</p>
        </div>

        <div className="rounded-xl border border-black/8 bg-white px-3 py-3 shadow-sm dark:border-white/10 dark:bg-zinc-900/85">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted dark:text-zinc-400">
            {t('fuentes.stats.urls')}
          </p>
          <p className="mt-1 text-2xl font-bold leading-none text-crece-ink dark:text-zinc-100 tabular-nums">
            {topStats.urls.toLocaleString()}
          </p>
          <p className="mt-1 text-[11px] text-crece-muted dark:text-zinc-500">{t('fuentes.stats.urlsSub')}</p>
        </div>

        <div className="rounded-xl border border-black/8 bg-white px-3 py-3 shadow-sm dark:border-white/10 dark:bg-zinc-900/85">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted dark:text-zinc-400">
            {t('fuentes.stats.competitorPages')}
          </p>
          <p className="mt-1 text-2xl font-bold leading-none text-crece-ink dark:text-zinc-100 tabular-nums">
            {mentionsPending ? t('dashboard.sectionLoading') : topStats.competitorPages.toLocaleString()}
          </p>
          <p className="mt-1 text-[11px] text-crece-muted dark:text-zinc-500">{t('fuentes.stats.competitorPagesSub')}</p>
        </div>

        <div className="rounded-xl border border-black/8 bg-white px-3 py-3 shadow-sm dark:border-white/10 dark:bg-zinc-900/85">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted dark:text-zinc-400">
            {t('fuentes.stats.brandMentions')}
          </p>
          <p className="mt-1 text-2xl font-bold leading-none text-crece-ink dark:text-zinc-100 tabular-nums">
            {mentionsPending ? t('dashboard.sectionLoading') : topStats.brandMentions.toLocaleString()}
          </p>
          <p className="mt-1 text-[11px] text-crece-muted dark:text-zinc-500">{t('fuentes.stats.brandMentionsSub')}</p>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-4 lg:items-start">
        <div className="lg:col-span-3">
          <div className="crece-card overflow-hidden p-4 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
              <div className="flex flex-wrap items-center gap-2.5">
                <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
                  {groupedView
                    ? newSourcesOnly
                      ? t('fuentes.sectionNewSourcesByDomain')
                      : t('fuentes.sectionByDomain')
                    : newSourcesOnly
                      ? t('fuentes.sectionNewSources')
                      : t('fuentes.sectionAllUrls')}
                </h3>
                <button
                  type="button"
                  onClick={toggleUngroupedView}
                  className="rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-crece-ink shadow-sm transition-colors hover:border-crece-mint hover:bg-crece-mint-soft dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:border-crece-mint/60 dark:hover:bg-emerald-950/50"
                >
                  {groupedView ? t('fuentes.viewAllUrls') : t('fuentes.groupByDomain')}
                </button>
                <button
                  type="button"
                  onClick={showNewSources}
                  disabled={!isLatestAnalysis || newSourcesLoading}
                  aria-pressed={newSourcesOnly}
                  title={!isLatestAnalysis ? t('fuentes.newSourcesLatestOnlyTitle') : undefined}
                  className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold shadow-sm transition-colors ${
                    newSourcesOnly
                      ? 'border-crece-mint bg-crece-mint-soft text-crece-ink dark:border-crece-mint/60 dark:bg-emerald-950/60 dark:text-emerald-100'
                      : 'border-zinc-200 bg-white text-crece-ink hover:border-crece-mint hover:bg-crece-mint-soft dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:border-crece-mint/60 dark:hover:bg-emerald-950/50'
                  } disabled:cursor-not-allowed disabled:opacity-45`}
                >
                  {newSourcesLoading ? t('fuentes.loadingNewSources') : t('fuentes.viewNewSources')}
                </button>
                <button
                  type="button"
                  onClick={() => setShowTrends((open) => !open)}
                  aria-pressed={showTrends}
                  className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold shadow-sm transition-colors ${
                    showTrends
                      ? 'border-crece-mint bg-crece-mint-soft text-crece-ink dark:border-crece-mint/60 dark:bg-emerald-950/60 dark:text-emerald-100'
                      : 'border-zinc-200 bg-white text-crece-ink hover:border-crece-mint hover:bg-crece-mint-soft dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:border-crece-mint/60 dark:hover:bg-emerald-950/50'
                  }`}
                >
                  {t('fuentes.trends')}
                </button>
                {canExportSources ? (
                  <button
                    type="button"
                    onClick={() => downloadSourcesCsv(exportSources, { t, scanId: currentScanId })}
                    disabled={exportSources.length === 0}
                    title={t('fuentes.exportCsvTitle')}
                    className="rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-crece-ink shadow-sm transition-colors hover:border-crece-mint hover:bg-crece-mint-soft disabled:cursor-not-allowed disabled:opacity-45 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:border-crece-mint/60 dark:hover:bg-emerald-950/50"
                  >
                    {t('fuentes.exportCsv')}
                  </button>
                ) : null}
              </div>
              <p className="shrink-0 text-xs font-medium text-crece-muted dark:text-zinc-400 tabular-nums">
                {groupedView
                  ? t('fuentes.domainCount', { n: sortedDomainViewRows.length })
                  : t('fuentes.urlCount', { n: sortedUrlViewRows.length })}
              </p>
            </div>
              <SourcesDomainFilters
              filterType={filterType}
              onTypeChange={(value) => {
                setFilterType(value)
                setPage(1)
              }}
              filterQ={filterQ}
              onSearchChange={(value) => {
                setFilterQ(value)
                setPage(1)
              }}
              grouped={groupedView}
              t={t}
            />
            <DomainRelevanceHistoryEmbed open={showTrends} viewProviders={trendsViewProviders} />
            {newSourcesError ? (
              <p className="mt-4 text-sm text-red-600 dark:text-red-400">{newSourcesError}</p>
            ) : null}
            {newSourcesLoading && newSourcesOnly ? (
              <p className="py-4 mt-4 text-sm text-crece-muted">{t('fuentes.loadingNewSources')}</p>
            ) : visibleRows.length === 0 ? (
              <p className="text-sm text-crece-muted py-4 mt-4">
                {newSourcesOnly && comparisonIsCurrent
                  ? activeFilters
                    ? t('fuentes.noMatchUrlFilters')
                    : t('fuentes.noNewSources')
                  : activeFilters
                    ? groupedView
                      ? t('fuentes.noMatchFilters')
                      : t('fuentes.noMatchUrlFilters')
                    : t('fuentes.noSourcesListed')}
              </p>
            ) : (
              <>
              <div className="overflow-x-auto rounded-xl border border-zinc-200/80 dark:border-white/10 bg-white/70 dark:bg-zinc-900/40 -mx-1 px-1 sm:mx-0 sm:px-0 mt-4">
                <table className="w-full min-w-[780px] text-sm table-fixed">
                  <colgroup>
                    <col />
                    <col style={{ width: '4.7rem' }} />
                    <col style={{ width: '7.4rem' }} />
                    <col style={{ width: '7.2rem' }} />
                    <col style={{ width: '9.35rem' }} />
                    <col style={{ width: '6.4rem' }} />
                  </colgroup>
                  <SourcesTableHead
                    sortBy={sortBy}
                    sortDesc={sortDesc}
                    onToggleSort={toggleSort}
                    grouped={groupedView}
                  />
                  <tbody>
                    {groupedView
                      ? pagedRows.map((row) => (
                          <Fragment key={row.rk}>
                            <DomainGroupRows
                              group={row.head}
                              urlsToShow={row.urlsToShow}
                              expanded={expandedDomainKeys.has(row.rk)}
                              onToggle={() => toggleDomainExpanded(row.rk)}
                              rowKey={row.rk}
                              t={t}
                              mentionsPending={mentionsPending}
                            />
                          </Fragment>
                        ))
                      : pagedRows.map((source, index) => (
                          <FlatUrlRow
                            key={urlDedupeKey(source) || `${source.url || 'url'}-${index}`}
                            source={source}
                            t={t}
                            localeTag={localeTag}
                            mentionsPending={mentionsPending}
                          />
                        ))}
                  </tbody>
                </table>
              </div>
              <SourcesPagination
                page={safePage}
                pageCount={pageCount}
                onChange={setPage}
                t={t}
              />
              </>
            )}
          </div>
        </div>
        <aside className="lg:col-span-1">
          <div className="sticky top-4 space-y-4">
            <SourcesTypeBreakdownCard
              mergedByUrl={mergedByUrl}
              filterType={filterType}
              onSelectTypeFilter={selectOrClearTypeFilter}
              t={t}
            />
            <SourcesByModelCard rows={sourcesByModel} loading={modelsLoading} t={t} />
          </div>
        </aside>
      </div>
    </div>
  )
}

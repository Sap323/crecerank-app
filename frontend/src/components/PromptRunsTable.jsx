import { useMemo, useState } from 'react'
import { providerLabels } from '../api'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'
import { PREVIEW_LEN_TABLE } from '../utils/promptTable.js'
import { llmResponsePreviewHtml, prepareLlmMarkdownForDisplay } from '../utils/llmMarkdownParse.js'
import { sortedProviderEntries } from '../utils/promptMetrics.js'
import { chatgptAdsWereShown } from '../utils/chatgptAds.js'
import { useI18n } from '../i18n/I18nContext.jsx'

function formatRelativeCreated(iso, localeTag, t) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  const now = new Date()
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const startOfDate = new Date(d.getFullYear(), d.getMonth(), d.getDate())
  const diffDays = Math.round((startOfToday - startOfDate) / 86400000)
  if (diffDays <= 0) return t('prompts.detail.runsCreatedToday')
  if (diffDays === 1) return t('prompts.detail.runsCreatedOneDay')
  if (diffDays < 7) return t('prompts.detail.runsCreatedDaysAgo', { n: diffDays })
  return d.toLocaleDateString(localeTag, { day: 'numeric', month: 'short' })
}

function SortHeader({ label, active, desc, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex items-center gap-1 font-medium uppercase tracking-wide hover:text-crece-ink dark:hover:text-zinc-100 transition-colors"
    >
      <span>{label}</span>
      <span className="text-[10px] text-crece-muted/80 tabular-nums" aria-hidden>
        {active ? (desc ? '↓' : '↑') : '↕'}
      </span>
    </button>
  )
}

export function PromptRunsTable({
  byProvider,
  variations,
  brandDomain,
  scanStartedAt,
  onOpenRun,
}) {
  const { t, localeTag } = useI18n()
  const [llmFilter, setLlmFilter] = useState('all')
  const [mentionFilter, setMentionFilter] = useState('all')
  const [sortBy, setSortBy] = useState('created')
  const [sortDesc, setSortDesc] = useState(true)

  const providerEntries = useMemo(() => {
    const entries = sortedProviderEntries(byProvider)
    return entries
      .map(([provider, runs]) => {
        const withText = (runs || []).filter((run) => {
          const text = prepareLlmMarkdownForDisplay(run.response_text || '', {
            provider,
            extracts: run.cloro_extracts,
            variations,
          })
          return Boolean(text.trim())
        })
        return withText.length ? [provider, withText] : null
      })
      .filter(Boolean)
  }, [byProvider])

  const allRuns = useMemo(() => {
    const rows = []
    for (const [provider, runs] of providerEntries) {
      for (const run of runs || []) {
        rows.push({ provider, run })
      }
    }
    return rows
  }, [providerEntries])

  const filteredRuns = useMemo(() => {
    let rows = allRuns
    if (llmFilter !== 'all') {
      rows = rows.filter(({ provider }) => provider === llmFilter)
    }
    if (mentionFilter === 'yes') {
      rows = rows.filter(({ run }) => {
        const hasContent = Boolean((run.response_text || '').trim())
        return hasContent && run.brand_mentioned === true
      })
    } else if (mentionFilter === 'no') {
      rows = rows.filter(({ run }) => {
        const hasContent = Boolean((run.response_text || '').trim())
        return !hasContent || run.brand_mentioned !== true
      })
    }
    const dir = sortDesc ? -1 : 1
    rows = [...rows].sort((a, b) => {
      if (sortBy === 'position') {
        const pa = a.run.position != null && !Number.isNaN(Number(a.run.position)) ? Number(a.run.position) : null
        const pb = b.run.position != null && !Number.isNaN(Number(b.run.position)) ? Number(b.run.position) : null
        if (pa == null && pb == null) return 0
        if (pa == null) return 1
        if (pb == null) return -1
        return (pa - pb) * dir
      }
      const oa = providerEntries.findIndex(([p]) => p === a.provider)
      const ob = providerEntries.findIndex(([p]) => p === b.provider)
      if (oa !== ob) return (oa - ob) * dir
      return ((a.run.run_index || 0) - (b.run.run_index || 0)) * dir
    })
    return rows
  }, [allRuns, llmFilter, mentionFilter, sortBy, sortDesc, providerEntries])

  const toggleSort = (key) => {
    if (sortBy === key) setSortDesc((d) => !d)
    else {
      setSortBy(key)
      setSortDesc(key === 'position')
    }
  }

  if (!allRuns.length) {
    return (
      <p className="text-sm text-crece-muted py-6 text-center">{t('prompts.detail.runsEmpty')}</p>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 sm:gap-3">
        <label className="inline-flex items-center gap-2 text-xs font-semibold text-crece-muted dark:text-zinc-400">
          <span>{t('prompts.detail.runsFilterLlm')}</span>
          <select
            value={llmFilter}
            onChange={(e) => setLlmFilter(e.target.value)}
            className="rounded-lg border border-gray-200 bg-white px-2.5 py-1.5 text-xs font-medium text-crece-ink focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15 dark:text-zinc-100"
          >
            <option value="all">{t('prompts.detail.runsFilterAll')}</option>
            {providerEntries.map(([provider]) => (
              <option key={provider} value={provider}>
                {providerLabels[provider] || provider}
              </option>
            ))}
          </select>
        </label>
        <label className="inline-flex items-center gap-2 text-xs font-semibold text-crece-muted dark:text-zinc-400">
          <span>{t('prompts.detail.runsFilterMention')}</span>
          <select
            value={mentionFilter}
            onChange={(e) => setMentionFilter(e.target.value)}
            className="rounded-lg border border-gray-200 bg-white px-2.5 py-1.5 text-xs font-medium text-crece-ink focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15 dark:text-zinc-100"
          >
            <option value="all">{t('prompts.detail.runsFilterAll')}</option>
            <option value="yes">{t('prompts.detail.runsFilterMentionYes')}</option>
            <option value="no">{t('prompts.detail.runsFilterMentionNo')}</option>
          </select>
        </label>
        <span className="text-[11px] text-crece-muted tabular-nums ml-auto">
          {t('prompts.detail.runsShowingCount', { n: filteredRuns.length, total: allRuns.length })}
        </span>
      </div>

      <div className="overflow-x-hidden rounded-2xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-zinc-900 shadow-[0_1px_3px_rgba(15,23,42,0.05)] dark:shadow-none">
        <table className="w-full min-w-0 text-xs table-fixed">
          <thead>
            <tr className="border-b border-gray-100 dark:border-white/10 bg-gray-50/60 dark:bg-zinc-800/50 text-crece-muted dark:text-zinc-400">
              <th className="w-11 py-2.5 px-2 sm:px-3" aria-label={t('prompts.detail.runsColLlm')} />
              <th className="text-left font-medium py-2.5 pl-2 sm:pl-3 pr-6 sm:pr-12 text-[11px] uppercase tracking-wide leading-snug">
                {t('prompts.detail.runsColPreview')}
              </th>
              <th className="text-left font-medium py-2.5 pl-0.5 pr-2 w-[5.25rem] text-[11px] uppercase tracking-wide leading-snug">
                {t('prompts.detail.runsColMentionsShort')}
              </th>
              <th className="text-left font-medium py-2.5 px-1.5 w-[4.75rem] text-[11px] uppercase tracking-wide leading-snug">
                <SortHeader
                  label={t('prompts.detail.runsColPosition')}
                  active={sortBy === 'position'}
                  desc={sortDesc}
                  onClick={() => toggleSort('position')}
                />
              </th>
              <th
                className="text-left font-medium py-2.5 px-1.5 w-[3.75rem] text-[11px] uppercase tracking-wide leading-snug"
                title={t('prompts.detail.runsColAdsTitle')}
              >
                {t('prompts.detail.runsColAds')}
              </th>
              <th className="text-left font-medium py-2.5 px-1.5 w-[5rem] text-[11px] uppercase tracking-wide leading-snug">
                <SortHeader
                  label={t('prompts.detail.runsColCreated')}
                  active={sortBy === 'created'}
                  desc={sortDesc}
                  onClick={() => toggleSort('created')}
                />
              </th>
            </tr>
          </thead>
          <tbody>
            {filteredRuns.map(({ provider, run }, idx) => {
              const prepared = prepareLlmMarkdownForDisplay(run.response_text || '', {
                provider,
                extracts: run.cloro_extracts,
                variations,
              })
              const hasContent = Boolean(prepared.trim())
              const brandMentioned = hasContent && run.brand_mentioned === true
              const previewVariations = Array.isArray(run.variation_hits)
                ? variations.filter((_, i) => run.variation_hits[i] === true)
                : variations
              const previewHtml = hasContent
                ? llmResponsePreviewHtml(run.response_text || '', {
                    provider,
                    extracts: run.cloro_extracts,
                    variations: previewVariations,
                    maxLen: PREVIEW_LEN_TABLE,
                  })
                : ''
              const posCell =
                run.position != null && !Number.isNaN(Number(run.position)) ? String(Number(run.position)) : '—'
              const createdLabel = formatRelativeCreated(scanStartedAt, localeTag, t)
              const rowKey = `${provider}-${run.run_index ?? idx}`
              const adsShown = provider === 'chatgpt' && chatgptAdsWereShown(run.cloro_extracts)

              return (
                <tr
                  key={rowKey}
                  role="button"
                  tabIndex={0}
                  onClick={() => onOpenRun(provider, run)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      onOpenRun(provider, run)
                    }
                  }}
                  className="border-b border-gray-100 dark:border-white/10 last:border-0 hover:bg-gray-50/70 dark:hover:bg-zinc-800/50 align-middle cursor-pointer"
                >
                  <td className="py-2.5 px-2 sm:px-3">
                    <LlmProviderIcon provider={provider} size="sm" />
                  </td>
                  <td className="py-2.5 pl-2 sm:pl-3 pr-6 sm:pr-12 min-w-0">
                    {!hasContent ? (
                      <span className="text-[11px] text-amber-800 dark:text-amber-200/90">
                        {t('prompts.detail.runsNoText')}
                      </span>
                    ) : (
                      <p
                        className="text-[12px] sm:text-[13px] text-crece-ink dark:text-zinc-200 leading-snug line-clamp-1"
                        dangerouslySetInnerHTML={{ __html: previewHtml }}
                      />
                    )}
                  </td>
                  <td className="py-2.5 px-1.5">
                    {brandMentioned && brandDomain ? (
                      <FaviconWithFallbacks
                        hostOrUrl={brandDomain}
                        size={20}
                        className="inline-flex h-5 w-5 items-center justify-center overflow-hidden rounded"
                        imgClassName="h-5 w-5 rounded object-contain"
                      />
                    ) : (
                      <span className="text-crece-muted/60" aria-hidden>
                        —
                      </span>
                    )}
                  </td>
                  <td className="py-2.5 px-1.5 tabular-nums font-semibold text-crece-ink dark:text-zinc-100">
                    {posCell}
                  </td>
                  <td className="py-2.5 px-1.5 text-center" title={adsShown ? t('prompts.detail.runsAdsYes') : undefined}>
                    {provider !== 'chatgpt' ? (
                      <span className="text-crece-muted/50" aria-hidden>
                        —
                      </span>
                    ) : adsShown ? (
                      <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-amber-100 text-amber-900 text-[11px] font-bold dark:bg-amber-950/60 dark:text-amber-200" aria-label={t('prompts.detail.runsAdsYes')}>
                        ✓
                      </span>
                    ) : (
                      <span className="text-crece-muted/60" aria-hidden>
                        —
                      </span>
                    )}
                  </td>
                  <td className="py-2.5 px-1.5 text-crece-muted dark:text-zinc-400 whitespace-nowrap">
                    {createdLabel}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {!filteredRuns.length ? (
          <p className="text-sm text-crece-muted py-8 text-center border-t border-gray-100 dark:border-white/10">
            {t('prompts.detail.runsFilterEmpty')}
          </p>
        ) : null}
      </div>
    </div>
  )
}

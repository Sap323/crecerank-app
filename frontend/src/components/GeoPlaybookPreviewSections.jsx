import { useEffect, useState } from 'react'
import PlaybookTaskIcon, { geoCheckIconVariant } from './PlaybookTaskIcon.jsx'
import { adminPlaybookContentBrief, fetchPlaybookRedditThread } from '../api.js'
import {
  fortnightDisplayIndex,
  playbookCheckTitle,
  playbookContentTitle,
  playbookExtraTitle,
  sanitizePlaybookCopy,
} from '../utils/geoPlaybookLabels.js'
import { localizeActionableText } from '../utils/geoActionableI18n.js'
import {
  playbookTaskAnchorId,
  resolveLearnForContentItem,
  resolveLearnForExtra,
  resolveLearnForGeoCategory,
} from '../utils/geoPlaybookUtils.js'

function IconChevron({ open }) {
  return (
    <svg
      className={`h-4 w-4 transition-transform ${open ? 'rotate-180' : 'rotate-0'}`}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      aria-hidden
    >
      <path d="M5 8l5 5 5-5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function ProgressRing({ done, total, size = 'md' }) {
  const safeTotal = total || 1
  const pct = Math.max(0, Math.min(100, Math.round((done / safeTotal) * 100)))
  const radius = size === 'sm' ? 16 : 20
  const box = size === 'sm' ? 'h-11 w-11' : 'h-14 w-14'
  const text = size === 'sm' ? 'text-sm' : 'text-lg'
  const c = 2 * Math.PI * radius
  const dash = (pct / 100) * c
  const cx = size === 'sm' ? 22 : 24
  const view = size === 'sm' ? '0 0 44 44' : '0 0 48 48'
  return (
    <div className={`relative ${box} shrink-0`}>
      <svg viewBox={view} className={`${box} -rotate-90`}>
        <circle cx={cx} cy={cx} r={radius} className="fill-none stroke-zinc-200 dark:stroke-zinc-700" strokeWidth="4" />
        <circle
          cx={cx}
          cy={cx}
          r={radius}
          className="fill-none stroke-emerald-400"
          strokeWidth="4"
          strokeDasharray={`${dash} ${c}`}
          strokeLinecap="round"
        />
      </svg>
      <span className={`absolute inset-0 flex items-center justify-center ${text} font-bold text-crece-ink dark:text-zinc-100`}>
        {done}/{total}
      </span>
    </div>
  )
}

const TESTING_ROW_CLASS = 'bg-white dark:bg-zinc-900/70'

function redditBriefFromItem(item, isEn) {
  if (!item || typeof item !== 'object') return null
  const summary = String(item.suggested_comment || item.subtitle || item.objective || '').trim()
  if (!summary) return null
  const threadUrl = String(item.thread_url || item.playbook_brief?.thread_url || '').trim()
  const threadTitle = String(item.thread_title || item.playbook_brief?.thread_title || '').trim()
  return {
    content_type: isEn ? 'Reddit participation' : 'Participar en Reddit con valor',
    format: String(item.format || (isEn ? 'Comment' : 'Comentario')).trim(),
    summary,
    draft_excerpt: String(item.suggested_comment || summary).trim(),
    ...(threadUrl ? { thread_url: threadUrl } : {}),
    ...(threadTitle ? { thread_title: threadTitle } : {}),
  }
}

function RedditThreadButton({ url, isEn }) {
  if (!url) return null
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1.5 rounded-xl border border-orange-300 bg-orange-50 px-3 py-1.5 text-sm font-semibold text-orange-800 transition-colors hover:bg-orange-100 hover:text-orange-900 dark:border-orange-500/40 dark:bg-orange-950/50 dark:text-orange-100 dark:hover:bg-orange-900/70 dark:hover:text-orange-50"
    >
      {isEn ? 'Open recommended Reddit thread' : 'Ir al hilo de Reddit recomendado'}
    </a>
  )
}

function ContentBriefBlock({ brief, isEn, loading, error, onRetry }) {
  if (loading) {
    return <p className="text-xs text-crece-muted animate-pulse">{isEn ? 'Generating recommendation…' : 'Generando recomendación…'}</p>
  }
  if (error) {
    return (
      <div className="space-y-2">
        <p className="text-xs text-rose-600 dark:text-rose-300">{error}</p>
        {onRetry ? (
          <button type="button" onClick={onRetry} className="text-xs font-semibold text-sky-700 underline dark:text-sky-300">
            {isEn ? 'Retry' : 'Reintentar'}
          </button>
        ) : null}
      </div>
    )
  }
  if (!brief || typeof brief !== 'object') return null
  const typeLine = [brief.content_type, brief.format].filter(Boolean).join(' · ')
  return (
    <div className="space-y-2 rounded-xl border border-black/8 dark:border-white/10 bg-zinc-50/80 dark:bg-zinc-800/40 p-3">
      {typeLine ? <p className="text-xs font-semibold text-crece-ink dark:text-zinc-100">{typeLine}</p> : null}
      {brief.summary ? <p className="text-sm leading-relaxed text-crece-muted">{brief.summary}</p> : null}
      {Array.isArray(brief.outline) && brief.outline.length > 0 ? (
        <ul className="list-disc pl-5 text-sm text-crece-muted space-y-0.5">
          {brief.outline.slice(0, 4).map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
      ) : null}
      {brief.draft_excerpt && brief.draft_excerpt !== brief.summary ? (
        <p className="text-sm leading-relaxed whitespace-pre-wrap text-crece-muted">{brief.draft_excerpt}</p>
      ) : null}
    </div>
  )
}

function categoryLabel(category, t) {
  const key = `geoAccionables.categoryV2.${String(category || 'other').toLowerCase()}`
  const tr = t(key)
  return tr !== key ? tr : t('geoAccionables.categoryV2.other')
}

function actionCategoryV2(check) {
  const id = String(check?.id || '').toLowerCase()
  const title = String(check?.title || '').toLowerCase()
  const detail = String(check?.detail || '').toLowerCase()
  const url = String(check?.primary_url || '').toLowerCase()
  const text = `${id} ${title} ${detail} ${url}`
  if (id.startsWith('src_geo_')) return 'custom_mentions'
  const relevantHints = ['wikipedia', 'reddit', 'linkedin', 'g2', 'clutch', 'designrush', 'agency spotter', 'youtube']
  if (relevantHints.some((h) => text.includes(h))) return 'relevant_mentions'
  if (String(check?.category || '').toLowerCase() === 'technical') return 'technical'
  return 'other'
}

function displayStatus(check, categoryKey) {
  const st = String(check?.status || 'unknown').toLowerCase()
  if (categoryKey === 'custom_mentions' && st !== 'pass') return 'fail'
  return st
}

function hasUserDoneOverride(doneMap, taskId) {
  if (!taskId) return false
  return Object.prototype.hasOwnProperty.call(doneMap || {}, taskId)
}

function isCheckDone(check, doneMap, categoryKey) {
  const id = check?.id
  if (hasUserDoneOverride(doneMap, id)) return Boolean(doneMap[id])
  return displayStatus(check, categoryKey || actionCategoryV2(check)) === 'pass'
}

function isTaskDone(taskId, doneMap) {
  if (!taskId) return false
  if (hasUserDoneOverride(doneMap, taskId)) return Boolean(doneMap[taskId])
  return false
}

function categoryProgress(items, doneMap, categoryKey) {
  const total = items?.length || 0
  if (!total) return { total: 0, done: 0 }
  const done = items.reduce((acc, item) => acc + (isCheckDone(item, doneMap, categoryKey) ? 1 : 0), 0)
  return { total, done }
}

function contentItemKey(type, item, idx) {
  return `${type}:${item?.playbook_task_id || item?.idea_id || `${idx}-${String(item?.title || '').slice(0, 48)}`}`
}

function categoryHeaderIcon(sectionKey, firstCheck) {
  const key = String(sectionKey || '').toLowerCase()
  if (key === 'technical' || key === 'custom_mentions' || key === 'relevant_mentions') return key
  return geoCheckIconVariant(firstCheck, sectionKey)
}

function contentBlockProgress(items, doneMap, idKey = 'playbook_task_id') {
  const total = items?.length || 0
  if (!total) return { total: 0, done: 0, pending: 0 }
  const done = items.reduce((acc, item) => acc + (isTaskDone(item?.[idKey], doneMap) ? 1 : 0), 0)
  return { total, done, pending: Math.max(0, total - done) }
}

function ContentBlockHeader({ icon, title, progress, t }) {
  return (
    <div className="px-4 sm:px-5 py-4 border-b border-black/8 dark:border-white/10 flex items-start justify-between gap-3">
      <div className="min-w-0 flex items-start gap-3">
        <PlaybookTaskIcon variant={icon} />
        <div className="min-w-0">
          <h4 className="text-base font-semibold text-crece-ink dark:text-zinc-100">{title}</h4>
          <p className="text-sm text-crece-muted mt-0.5">
            <span className="font-semibold text-amber-700 dark:text-amber-300">{progress.pending}</span>{' '}
            {t('geoAccionables.pendingLower')} ·{' '}
            <span className="font-semibold text-zinc-700 dark:text-zinc-300">{progress.done}</span>{' '}
            {t('geoAccionables.doneLower')}
          </p>
        </div>
      </div>
      <ProgressRing done={progress.done} total={progress.total} />
    </div>
  )
}

function GeoCheckRow({
  check,
  categoryKey,
  doneMap,
  expanded,
  onToggleExpanded,
  t,
  readOnly,
  onToggleDone,
  busy,
  isEn,
  learnByTaskType,
  testingMode = false,
  iconVariant = '',
}) {
  const done = isCheckDone(check, doneMap, categoryKey)
  const displayTitle = playbookCheckTitle(check, isEn)
  const displaySummary = localizeActionableText(sanitizePlaybookCopy(check?.summary || ''), isEn)
  const displayDetail = localizeActionableText(sanitizePlaybookCopy(check?.detail || ''), isEn)
  const interactive = Boolean(onToggleDone) && !readOnly
  const variant = iconVariant || categoryHeaderIcon(categoryKey, check)
  const rowAlign = testingMode && !expanded ? 'items-center' : 'items-start'
  const checkboxClass = testingMode ? 'shrink-0 h-5 w-5 rounded-full border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-white/20 dark:bg-zinc-800' : 'mt-1.5 h-5 w-5 rounded-full border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-white/20 dark:bg-zinc-800'
  const titleRowAlign = testingMode && !expanded ? 'items-center' : 'items-start'

  return (
    <li
      id={testingMode ? playbookTaskAnchorId(check?.id) : undefined}
      className={`border-b border-black/8 dark:border-white/10 last:border-b-0${testingMode ? ` scroll-mt-28 ${TESTING_ROW_CLASS}` : ''}`}
    >
      <div className={testingMode ? 'px-4 sm:px-5 py-3' : 'px-4 sm:px-5 py-3.5'}>
        <div className={`flex gap-3 ${rowAlign}`}>
          <input
            type="checkbox"
            checked={done}
            readOnly={!interactive}
            disabled={!interactive || busy}
            onChange={() => {
              if (interactive) onToggleDone(check.id, !done)
            }}
            className={checkboxClass}
          />
          {testingMode ? <PlaybookTaskIcon variant={variant} colored className="shrink-0" /> : null}
          <div className="min-w-0 flex-1">
            <div className={`flex ${titleRowAlign} justify-between gap-2`}>
              <button type="button" onClick={onToggleExpanded} className="text-left min-w-0 flex-1">
                <p
                  className={`text-[1.03rem] leading-snug font-semibold text-crece-ink dark:text-zinc-100 ${done ? 'line-through opacity-70' : ''}`}
                >
                  {displayTitle}
                </p>
                {!expanded && displaySummary && !testingMode ? (
                  <p className="text-sm text-crece-muted mt-1 line-clamp-1">{displaySummary}</p>
                ) : null}
              </button>
              <button
                type="button"
                onClick={onToggleExpanded}
                className="h-8 w-8 shrink-0 rounded-lg border border-black/10 dark:border-white/10 text-crece-muted inline-flex items-center justify-center leading-none"
                aria-label={expanded ? t('geoAccionables.collapse') : t('geoAccionables.expand')}
              >
                <IconChevron open={expanded} />
              </button>
            </div>
            {expanded ? (
              <div className="mt-4 space-y-2">
                {displaySummary ? (
                  <p className="text-sm text-crece-muted leading-relaxed">
                    <span className="font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.whyImportant')}:</span>{' '}
                    {displaySummary}
                  </p>
                ) : null}
                {displayDetail ? (
                  <p className="text-sm text-crece-ink dark:text-zinc-100 leading-relaxed whitespace-pre-line">{displayDetail}</p>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </li>
  )
}

function ContentIdeaRow({
  item,
  type,
  idx,
  isEn,
  t,
  expanded,
  onToggleExpanded,
  doneMap,
  readOnly,
  onToggleDone,
  busy,
  learnByTaskType,
  testingMode = false,
  brandId = '',
  fortnightId = '',
  fortnightTitle = '',
  contentBriefFn = adminPlaybookContentBrief,
}) {
  const itemKey = contentItemKey(type, item, idx)
  const isOpen = Boolean(expanded[itemKey])
  const taskId = item?.playbook_task_id || ''
  const done = isTaskDone(taskId, doneMap)
  const title = playbookContentTitle(item, isEn)
  const playbookSlot = item?.playbook_slot || ''
  const cachedBrief =
    item?.playbook_brief && typeof item.playbook_brief === 'object' ? item.playbook_brief : null
  const subtitleRaw = item?.subtitle || item?.objective || item?.format || ''
  const briefSummary =
    typeof cachedBrief?.summary === 'string' && cachedBrief.summary.trim() ? cachedBrief.summary.trim() : ''
  const subtitle =
    sanitizePlaybookCopy(briefSummary || subtitleRaw) || t('geoAccionables.recommendedContent')
  const interactive = Boolean(onToggleDone && taskId) && !readOnly
  const rowAlign = testingMode && !isOpen ? 'items-center' : 'items-start'
  const checkboxClass = testingMode ? 'shrink-0 h-5 w-5 rounded-full border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-white/20 dark:bg-zinc-800' : 'mt-1.5 h-5 w-5 rounded-full border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-white/20 dark:bg-zinc-800'
  const titleRowAlign = testingMode && !isOpen ? 'items-center' : 'items-start'

  const [briefState, setBriefState] = useState(() => ({
    loading: false,
    brief: cachedBrief,
    error: '',
  }))

  useEffect(() => {
    if (item?.playbook_brief && typeof item.playbook_brief === 'object') {
      setBriefState((s) => ({ ...s, brief: item.playbook_brief }))
    }
  }, [item?.playbook_task_id, item?.playbook_brief])

  const [lazyThread, setLazyThread] = useState({
    url: '',
    title: '',
    loading: false,
    checked: false,
  })

  useEffect(() => {
    if (type !== 'reddit' || !brandId || !taskId || !isOpen) return undefined
    let cancelled = false
    setLazyThread({ url: '', title: '', loading: true, checked: false })
    fetchPlaybookRedditThread({ brandId, taskId, ideaContext: item })
      .then((data) => {
        if (cancelled) return
        const url = data?.ok ? String(data.thread_url || '').trim() : ''
        setLazyThread({
          url,
          title: url ? String(data.thread_title || '').trim() : '',
          loading: false,
          checked: true,
        })
      })
      .catch(() => {
        if (!cancelled) setLazyThread({ url: '', title: '', loading: false, checked: true })
      })
    return () => {
      cancelled = true
    }
  }, [type, brandId, taskId, isOpen, item])

  useEffect(() => {
    if (!isOpen || !testingMode || !brandId || !taskId) return
    let cancelled = false
    const load = async () => {
      setBriefState((s) => ({ ...s, loading: !s.brief, error: '' }))
      try {
        const data = await contentBriefFn({
          brandId,
          taskId,
          channel: type,
          fortnightId,
          playbookSlot,
          fortnightTitle,
          ideaContext: item,
        })
        if (!cancelled) {
          setBriefState({ loading: false, brief: data?.brief || null, error: '' })
        }
      } catch (e) {
        if (!cancelled) {
          setBriefState((s) => ({
            loading: false,
            brief: s.brief,
            error: e?.message || (isEn ? 'Error loading brief' : 'Error al cargar brief'),
          }))
        }
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [isOpen, testingMode, brandId, taskId, type, fortnightId, playbookSlot, fortnightTitle, isEn, contentBriefFn, item])

  const retryBrief = async () => {
    if (!brandId || !taskId) return
    setBriefState({ loading: true, brief: null, error: '' })
    try {
      const data = await contentBriefFn({
        brandId,
        taskId,
        channel: type,
        fortnightId,
        playbookSlot,
        fortnightTitle,
        ideaContext: item,
        regenerate: true,
      })
      setBriefState({ loading: false, brief: data?.brief || null, error: '' })
    } catch (e) {
      setBriefState({ loading: false, brief: null, error: e?.message || (isEn ? 'Error loading brief' : 'Error al cargar brief') })
    }
  }

  const instantRedditBrief = type === 'reddit' ? redditBriefFromItem(item, isEn) : null
  const displayBrief = briefState.brief || instantRedditBrief
  const briefLoading = briefState.loading && !displayBrief

  const redditThreadUrl = type === 'reddit' && lazyThread.checked ? lazyThread.url : ''
  const redditThreadTitle = type === 'reddit' && lazyThread.checked ? lazyThread.title : ''
  const redditThreadLoading = type === 'reddit' && isOpen && Boolean(brandId && taskId) && !lazyThread.checked

  return (
    <li
      id={testingMode && taskId ? playbookTaskAnchorId(taskId) : undefined}
      className={`border-b border-black/8 dark:border-white/10 last:border-b-0${testingMode ? ` scroll-mt-28 ${TESTING_ROW_CLASS}` : ''}`}
    >
      <div className={testingMode ? 'px-4 sm:px-5 py-3' : 'px-4 sm:px-5 py-3.5'}>
        <div className={`flex gap-3 ${rowAlign}`}>
          <input
            type="checkbox"
            checked={done}
            readOnly={!interactive}
            disabled={!interactive || busy}
            onChange={() => {
              if (interactive) onToggleDone(taskId, !done)
            }}
            className={checkboxClass}
          />
          {testingMode ? <PlaybookTaskIcon variant={type === 'social_media' ? 'social' : type} colored className="shrink-0" /> : null}
          <div className="min-w-0 flex-1">
            <div className={`flex ${titleRowAlign} justify-between gap-2`}>
              <button type="button" onClick={() => onToggleExpanded(itemKey)} className="text-left min-w-0 flex-1">
                <p className={`text-[1.03rem] leading-snug font-semibold text-crece-ink dark:text-zinc-100 ${done ? 'line-through opacity-70' : ''}`}>
                  {title}
                </p>
                {((testingMode ? !isOpen : true) && type !== 'reddit') ? (
                  <p className="text-sm text-crece-muted mt-1 line-clamp-2">{subtitle}</p>
                ) : null}
              </button>
              <button
                type="button"
                onClick={() => onToggleExpanded(itemKey)}
                className="h-8 w-8 shrink-0 rounded-lg border border-black/10 dark:border-white/10 text-crece-muted inline-flex items-center justify-center leading-none"
              >
                <IconChevron open={isOpen} />
              </button>
            </div>
            {isOpen ? (
              <div className="mt-4 space-y-3 text-sm text-crece-muted">
                {type === 'reddit' && (subtitle || briefState.brief?.summary) ? (
                  <p className="text-sm text-crece-muted">{subtitle}</p>
                ) : null}
                {type === 'reddit' ? (
                  <div className="space-y-1">
                    {redditThreadLoading ? (
                      <p className="text-xs text-crece-muted animate-pulse">
                        {isEn ? 'Finding an open thread…' : 'Buscando un hilo donde se pueda comentar…'}
                      </p>
                    ) : null}
                    {redditThreadTitle ? (
                      <p className="text-xs text-crece-muted line-clamp-2">{redditThreadTitle}</p>
                    ) : null}
                    {redditThreadUrl ? <RedditThreadButton url={redditThreadUrl} isEn={isEn} /> : null}
                    {!redditThreadLoading && !redditThreadUrl ? (
                      <p className="text-xs text-crece-muted">
                        {isEn
                          ? 'No open Reddit thread to comment on right now.'
                          : 'No hay un hilo de Reddit abierto para comentar.'}
                      </p>
                    ) : null}
                  </div>
                ) : null}
                {!testingMode && sanitizePlaybookCopy(item?.format) ? (
                  <p>
                    <span className="font-semibold text-crece-ink dark:text-zinc-100">{isEn ? 'Format:' : 'Formato:'}</span>{' '}
                    {sanitizePlaybookCopy(item.format)}
                  </p>
                ) : null}
                {!testingMode && sanitizePlaybookCopy(item?.objective) ? (
                  <p>
                    <span className="font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.whyImportant')}:</span>{' '}
                    {sanitizePlaybookCopy(item.objective)}
                  </p>
                ) : null}
                {!testingMode && item?.suggested_comment ? (
                  <p>
                    <span className="font-semibold text-crece-ink dark:text-zinc-100">
                      {isEn ? 'Suggested comment:' : 'Comentario sugerido:'}
                    </span>{' '}
                    {item.suggested_comment}
                  </p>
                ) : null}
                {testingMode ? (
                  <ContentBriefBlock
                    brief={displayBrief}
                    isEn={isEn}
                    loading={briefLoading}
                    error={briefState.error}
                    onRetry={retryBrief}
                  />
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </li>
  )
}

function ExtraTaskRow({
  extra,
  doneMap,
  readOnly,
  onToggleDone,
  busy,
  t,
  learnByTaskType,
  expanded,
  onToggleExpanded,
  isEn,
}) {
  const taskId = extra.id
  const done = isTaskDone(taskId, doneMap)
  const interactive = Boolean(onToggleDone && taskId) && !readOnly
  const title = playbookExtraTitle(extra, isEn)
  const description = extra.description || ''

  return (
    <li
      id={taskId ? playbookTaskAnchorId(taskId) : undefined}
      className={`border-b border-black/8 dark:border-white/10 last:border-b-0 scroll-mt-28 ${TESTING_ROW_CLASS}`}
    >
      <div className="px-4 sm:px-5 py-3">
        <div className={`flex gap-3 ${expanded ? 'items-start' : 'items-center'}`}>
          <input
            type="checkbox"
            checked={done}
            readOnly={!interactive}
            disabled={!interactive || busy}
            onChange={() => interactive && onToggleDone(taskId, !done)}
            className="shrink-0 h-5 w-5 rounded-full border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-white/20 dark:bg-zinc-800"
          />
          <PlaybookTaskIcon variant="linkedin" colored className="shrink-0" />
          <div className="min-w-0 flex-1">
            <div className={`flex ${expanded ? 'items-start' : 'items-center'} justify-between gap-2`}>
              <button type="button" onClick={onToggleExpanded} className="text-left min-w-0 flex-1">
                <p className={`text-[1.03rem] leading-snug font-semibold text-crece-ink dark:text-zinc-100 ${done ? 'line-through opacity-70' : ''}`}>
                  {title}
                </p>
              </button>
              <button
                type="button"
                onClick={onToggleExpanded}
                className="h-8 w-8 shrink-0 rounded-lg border border-black/10 dark:border-white/10 text-crece-muted inline-flex items-center justify-center leading-none"
              >
                <IconChevron open={expanded} />
              </button>
            </div>
            {expanded ? (
              <div className="mt-4 space-y-2">
                {description ? <p className="text-sm text-crece-muted leading-relaxed">{description}</p> : null}
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </li>
  )
}

function collectFortnightTasks(fortnight) {
  const items = []
  for (const section of fortnight?.geo_sections || []) {
    const categoryKey = section.key
    for (const check of section.items || []) {
      items.push({
        key: String(check.id),
        variant: categoryHeaderIcon(categoryKey, check),
        kind: 'geo',
        check,
        categoryKey,
      })
    }
  }
  const content = fortnight?.content_integrated || {}
  for (const type of ['reddit', 'youtube', 'linkedin', 'gmb', 'social_media']) {
    for (const [idx, item] of (content[type] || []).entries()) {
      items.push({
        key: contentItemKey(type, item, idx),
        variant: type === 'social_media' ? 'social' : type,
        kind: 'content',
        item,
        type,
        idx,
      })
    }
  }
  for (const extra of content.extras || []) {
    items.push({
      key: String(extra.id),
      variant: 'linkedin',
      kind: 'extra',
      extra,
    })
  }
  return items
}

/** Lista plana de tareas para Admin Testing (sin titulares de categoría). */
export function PlaybookTestingFortnightTasks({
  fortnight,
  doneMap = {},
  t,
  isEn = false,
  readOnly = true,
  onToggleDone,
  savingId = '',
  learnByTaskType = {},
  brandId = '',
  contentBriefFn = adminPlaybookContentBrief,
}) {
  const [expandedById, setExpandedById] = useState({})
  const items = collectFortnightTasks(fortnight)

  if (!items.length) {
    return <p className="px-4 sm:px-5 py-4 text-sm text-crece-muted">{t('geoPlaybook.emptyFortnight')}</p>
  }

  const toggleExpanded = (id) => setExpandedById((prev) => ({ ...prev, [id]: !prev[id] }))

  return (
    <ul>
      {items.map((entry) => {
        if (entry.kind === 'geo') {
          return (
            <GeoCheckRow
              key={entry.key}
              check={entry.check}
              categoryKey={entry.categoryKey}
              doneMap={doneMap}
              expanded={Boolean(expandedById[entry.key])}
              onToggleExpanded={() => toggleExpanded(entry.key)}
              t={t}
              readOnly={readOnly}
              onToggleDone={onToggleDone}
              busy={savingId === entry.check.id}
              isEn={isEn}
              learnByTaskType={learnByTaskType}
              testingMode
              iconVariant={entry.variant}
            />
          )
        }
        if (entry.kind === 'content') {
          return (
            <ContentIdeaRow
              key={entry.key}
              item={entry.item}
              type={entry.type}
              idx={entry.idx}
              isEn={isEn}
              t={t}
              expanded={expandedById}
              onToggleExpanded={toggleExpanded}
              doneMap={doneMap}
              readOnly={readOnly}
              onToggleDone={onToggleDone}
              busy={savingId === entry.item?.playbook_task_id}
              learnByTaskType={learnByTaskType}
              testingMode
              brandId={brandId}
              fortnightId={fortnight?.fortnight_id || ''}
              fortnightTitle={fortnight?.title || ''}
              contentBriefFn={contentBriefFn}
            />
          )
        }
        return (
          <ExtraTaskRow
            key={entry.key}
            extra={entry.extra}
            doneMap={doneMap}
            readOnly={readOnly}
            onToggleDone={onToggleDone}
            busy={savingId === entry.extra.id}
            t={t}
            learnByTaskType={learnByTaskType}
            expanded={Boolean(expandedById[entry.key])}
            onToggleExpanded={() => toggleExpanded(entry.key)}
            isEn={isEn}
          />
        )
      })}
    </ul>
  )
}

export function PlaybookPreviewGeoSections({
  sections = [],
  doneMap = {},
  t,
  embedded = false,
  readOnly = true,
  onToggleDone,
  savingId = '',
  isEn = false,
  learnByTaskType = {},
  testingMode = false,
}) {
  const [expandedById, setExpandedById] = useState({})

  if (!sections.length) {
    return embedded ? null : <p className="text-sm text-crece-muted">Sin accionables GEO seleccionados para esta quincena.</p>
  }

  return (
    <div className={embedded ? 'space-y-0' : 'space-y-4'}>
      {sections.map((section) => {
        const progress = categoryProgress(section.items, doneMap, section.key)
        const toDoCount = section.items.reduce((acc, it) => acc + (isCheckDone(it, doneMap, section.key) ? 0 : 1), 0)
        const headerIcon = categoryHeaderIcon(section.key, section.items?.[0])
        return (
          <section
            key={section.key}
            className={
              embedded
                ? 'border-t border-black/6 dark:border-white/8 bg-white dark:bg-zinc-900/70 overflow-hidden'
                : 'rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900/70 overflow-hidden'
            }
          >
            <div className="px-4 sm:px-5 py-4 border-b border-black/8 dark:border-white/10 flex items-start justify-between gap-3">
              <div className="min-w-0 flex items-start gap-3">
                <PlaybookTaskIcon variant={headerIcon} />
                <div className="min-w-0">
                  <h3 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{categoryLabel(section.key, t)}</h3>
                  <p className="text-sm text-crece-muted mt-0.5">
                    <span className="font-semibold text-amber-700 dark:text-amber-300">{toDoCount}</span>{' '}
                    {t('geoAccionables.pendingLower')} ·{' '}
                    <span className="font-semibold text-zinc-700 dark:text-zinc-300">{progress.done}</span>{' '}
                    {t('geoAccionables.doneLower')}
                  </p>
                </div>
              </div>
              <ProgressRing done={progress.done} total={progress.total} />
            </div>
            <ul>
              {section.items.map((check) => (
                <GeoCheckRow
                  key={check.id}
                  check={check}
                  categoryKey={section.key}
                  doneMap={doneMap}
                  expanded={Boolean(expandedById[check.id])}
                  onToggleExpanded={() => setExpandedById((prev) => ({ ...prev, [check.id]: !prev[check.id] }))}
                  t={t}
                  readOnly={readOnly}
                  onToggleDone={onToggleDone}
                  busy={savingId === check.id}
                  isEn={isEn}
                  learnByTaskType={learnByTaskType}
                  testingMode={testingMode}
                />
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}

export function PlaybookPreviewContentIntegrated({
  content = {},
  t,
  isEn = false,
  embedded = false,
  doneMap = {},
  readOnly = true,
  onToggleDone,
  savingId = '',
  learnByTaskType = {},
  testingMode = false,
}) {
  const [expanded, setExpanded] = useState({})
  const reddit = Array.isArray(content.reddit) ? content.reddit : []
  const youtube = Array.isArray(content.youtube) ? content.youtube : []
  const linkedin = Array.isArray(content.linkedin) ? content.linkedin : []
  const gmb = Array.isArray(content.gmb) ? content.gmb : []
  const social = Array.isArray(content.social_media) ? content.social_media : []
  const extras = Array.isArray(content.extras) ? content.extras : []
  const hasAny = reddit.length + youtube.length + linkedin.length + gmb.length + social.length + extras.length > 0

  const toggleExpanded = (key) => setExpanded((prev) => ({ ...prev, [key]: !prev[key] }))

  if (!hasAny) {
    return embedded ? null : <p className="text-sm text-crece-muted">Sin contenido integrado seleccionado para esta quincena.</p>
  }

  const blocks = [
    { key: 'reddit', title: 'Reddit', items: reddit, type: 'reddit', icon: 'reddit' },
    { key: 'youtube', title: 'YouTube', items: youtube, type: 'youtube', icon: 'youtube' },
    { key: 'linkedin', title: 'LinkedIn', items: linkedin, type: 'linkedin', icon: 'linkedin' },
    { key: 'gmb', title: isEn ? 'Google Business' : 'Google Business', items: gmb, type: 'gmb', icon: 'gmb' },
    { key: 'social_media', title: isEn ? 'Social' : 'RRSS', items: social, type: 'social_media', icon: 'social' },
  ].filter((b) => b.items.length > 0)

  const linkedinTitle = isEn ? 'LinkedIn' : 'LinkedIn'
  const linkedinProgress = contentBlockProgress(extras, doneMap, 'id')

  return (
    <div className={embedded ? 'space-y-0' : 'space-y-4'}>
      {blocks.map((block) => {
        const progress = contentBlockProgress(block.items, doneMap)
        return (
          <section
            key={block.key}
            className={
              embedded
                ? 'border-t border-black/6 dark:border-white/8 bg-white dark:bg-zinc-900/70 overflow-hidden'
                : 'rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900/70 overflow-hidden'
            }
          >
            {testingMode ? (
              <ContentBlockHeader icon={block.icon} title={block.title} progress={progress} t={t} />
            ) : (
              <div className="px-4 sm:px-5 py-4 border-b border-black/8 dark:border-white/10 flex items-center gap-3">
                <PlaybookTaskIcon variant={block.icon} />
                <h4 className="text-base font-semibold text-crece-ink dark:text-zinc-100">{block.title}</h4>
              </div>
            )}
            <ul>
              {block.items.map((item, idx) => (
                <ContentIdeaRow
                  key={contentItemKey(block.type, item, idx)}
                  item={item}
                  type={block.type}
                  idx={idx}
                  isEn={isEn}
                  t={t}
                  expanded={expanded}
                  onToggleExpanded={toggleExpanded}
                  doneMap={doneMap}
                  readOnly={readOnly}
                  onToggleDone={onToggleDone}
                  busy={savingId === item?.playbook_task_id}
                  learnByTaskType={learnByTaskType}
                  testingMode={testingMode}
                />
              ))}
            </ul>
          </section>
        )
      })}

      {extras.length > 0 ? (
        <section
          className={
            embedded
              ? 'border-t border-black/6 dark:border-white/8 bg-white dark:bg-zinc-900/70 overflow-hidden'
              : 'rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900/70 overflow-hidden'
          }
        >
          {testingMode ? (
            <ContentBlockHeader icon="linkedin" title={linkedinTitle} progress={linkedinProgress} t={t} />
          ) : (
            <div className="px-4 sm:px-5 py-4 border-b border-black/8 dark:border-white/10 flex items-center gap-3">
              <PlaybookTaskIcon variant="linkedin" />
              <h4 className="text-base font-semibold text-crece-ink dark:text-zinc-100">{linkedinTitle}</h4>
            </div>
          )}
          <ul>
            {extras.map((extra) => {
              const taskId = extra.id
              const done = isTaskDone(taskId, doneMap)
              const interactive = Boolean(onToggleDone && taskId) && !readOnly
              return (
                <li
                  key={extra.id}
                  id={testingMode && taskId ? playbookTaskAnchorId(taskId) : undefined}
                  className={`border-b border-black/6 dark:border-white/8 last:border-b-0${testingMode ? ' scroll-mt-28' : ''}`}
                >
                  <div className="px-4 sm:px-5 py-3.5 flex items-start gap-3">
                    <input
                      type="checkbox"
                      checked={done}
                      readOnly={!interactive}
                      disabled={!interactive || savingId === taskId}
                      onChange={() => interactive && onToggleDone(taskId, !done)}
                      className="mt-1.5 h-5 w-5 rounded-full"
                    />
                    <div className="min-w-0 flex-1">
                      <p className={`text-[1.03rem] font-semibold text-crece-ink dark:text-zinc-100 ${done ? 'line-through opacity-70' : ''}`}>
                        {playbookExtraTitle(extra, isEn)}
                      </p>
                      {extra.description ? <p className="text-sm text-crece-muted mt-1">{extra.description}</p> : null}
                    </div>
                  </div>
                </li>
              )
            })}
          </ul>
        </section>
      ) : null}
    </div>
  )
}

export { fortnightDisplayIndex, ProgressRing }

export { computeFortnightProgressLive, computeMonthProgressLive } from '../utils/geoPlaybookUtils.js'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, Navigate, useOutletContext, useSearchParams } from 'react-router-dom'
import { fetchContentRecommendationsPlan, listBrands } from '../api'
import { useScanRunning } from '../ScanRunningContext.jsx'
import { CRECE_SCAN_COMPLETED_EVENT } from '../utils/scanCompleteCelebration.js'
import { useI18n } from '../i18n/I18nContext.jsx'
import { sourceUrlWithUtm } from '../utils/sourceLinks.js'
import GeoPlaybookAccionablesPanel from '../components/GeoPlaybookAccionablesPanel.jsx'
import GeoBusinessOpportunitiesPanel from '../components/GeoBusinessOpportunitiesPanel.jsx'
import GeoGenerateActionablesPanel from '../components/GeoGenerateActionablesPanel.jsx'
import GeoPilotoActionsPanel from '../components/GeoPilotoActionsPanel.jsx'
import AdminContentStudio from './AdminContentStudio.jsx'
import { isTrialPlanRestricted } from '../utils/planAccess.js'
import { profilePaymentsPath } from '../utils/profilePaymentsNav.js'
import { statusStyles } from '../utils/geoActionablesShared.js'
import {
  localizeActionableText,
  localizedActionableTitle,
  priorityLabel,
} from '../utils/geoActionableI18n.js'

const CONTENT_TARGET_PER_CHANNEL = 4

/** URL de hilo Reddit con /comments/{id}; excluye búsqueda y enlaces rotos de SERP. */
function isValidRedditThreadUrl(raw) {
  if (!raw || typeof raw !== 'string') return false
  try {
    const u = new URL(raw.startsWith('http') ? raw : `https://${raw}`)
    const h = (u.hostname || '').toLowerCase()
    const p = (u.pathname || '').toLowerCase()
    const isRedditHost = h === 'reddit.com' || h.endsWith('.reddit.com')
    if (!isRedditHost) return false
    if (p.includes('/search')) return false
    if (!/\/comments\/[a-z0-9]+/i.test(u.pathname)) return false
    return true
  } catch {
    return false
  }
}

function redditCanonicalPostKey(rawUrl) {
  if (!rawUrl) return ''
  try {
    const u = new URL(rawUrl.startsWith('http') ? rawUrl : `https://${rawUrl}`)
    const m = u.pathname.match(/(\/r\/[^/]+\/comments\/[^/]+)/i)
    return m ? m[1].toLowerCase() : ''
  } catch {
    return ''
  }
}

function firstValidRedditThreadUrl(idea) {
  const candidates = []
  if (typeof idea?.thread_url === 'string' && idea.thread_url.trim()) candidates.push(idea.thread_url.trim())
  const evid = Array.isArray(idea?.evidence) ? idea.evidence : []
  for (const e of evid) {
    const ru = typeof e?.result_url === 'string' ? e.result_url.trim() : ''
    if (!ru) continue
    if (e?.kind === 'reddit_thread_result' || ru.includes('/comments/')) candidates.push(ru)
  }
  for (const c of candidates) {
    if (isValidRedditThreadUrl(c)) return c
  }
  return null
}

function statusLabel(status, t) {
  const m = {
    pass: t('dashboard.geoActionStatusPass'),
    warn: t('dashboard.geoActionStatusWarn'),
    fail: t('dashboard.geoActionStatusFail'),
    unknown: t('dashboard.geoActionStatusUnknown'),
  }
  return m[status] || status
}

function categoryLabel(category, t) {
  const key = `geoAccionables.categoryV2.${String(category || 'other').toLowerCase()}`
  const tr = t(key)
  return tr !== key ? tr : t('geoAccionables.categoryV2.other')
}

function categoryProgress(items, isDone) {
  const total = items?.length || 0
  if (!total) return { total: 0, done: 0, pct: 0 }
  const done = items.reduce((acc, item) => acc + (isDone(item) ? 1 : 0), 0)
  return { total, done, pct: Math.round((done / total) * 100) }
}

function parseHowToSteps(detailText) {
  const raw = String(detailText || '').trim()
  if (!raw) return []
  return raw
    .split(/\n+/)
    .map((s) => s.replace(/^\s*[-*]\s*/, '').trim())
    .filter(Boolean)
    .slice(0, 5)
}

function renderTextWithLinks(text) {
  const s = String(text || '')
  const re = /(https?:\/\/[^\s)]+|www\.[^\s)]+)/gi
  const parts = s.split(re)
  return parts.map((part, idx) => {
    if (!part) return null
    if (re.test(part)) {
      re.lastIndex = 0
      const href = part.startsWith('http') ? part : `https://${part}`
      return (
        <a
          key={`link-${idx}`}
          href={sourceUrlWithUtm(href)}
          target="_blank"
          rel="noopener noreferrer"
          className="underline text-sky-700 dark:text-sky-300"
        >
          {part}
        </a>
      )
    }
    return <span key={`txt-${idx}`}>{part}</span>
  })
}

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

function effortFromAction(check, categoryKey) {
  const rel = Number(check?.relevance) || 0
  const st = String(check?.status || '').toLowerCase()
  if (categoryKey === 'technical') {
    if (rel >= 85 || st === 'fail') return 'Alta'
    if (rel >= 60 || st === 'warn') return 'Media'
    return 'Baja'
  }
  if (categoryKey === 'relevant_mentions') {
    if (rel >= 85) return 'Alta'
    if (rel >= 60) return 'Media'
    return 'Baja'
  }
  if (categoryKey === 'custom_mentions') {
    if (rel >= 80) return 'Media'
    return 'Baja'
  }
  if (rel >= 80) return 'Media'
  return 'Baja'
}

function shouldForcePendingInCustom(check, categoryKey) {
  if (categoryKey !== 'custom_mentions') return false
  const txt = `${check?.summary || ''} ${check?.detail || ''} ${check?.title || ''}`.toLowerCase()
  const noBrandMentionPatterns = [
    /no hay ninguna variaci[oó]n de marca/,
    /no se detect[oó].*variaci[oó]n de marca/,
    /no brand variation/i,
    /does not mention.*brand/i,
  ]
  return noBrandMentionPatterns.some((re) => re.test(txt))
}

function displayStatus(check, categoryKey) {
  const st = String(check?.status || 'unknown').toLowerCase()
  if (categoryKey === 'custom_mentions' && st !== 'pass') return 'fail'
  if (st === 'warn' && shouldForcePendingInCustom(check, categoryKey)) return 'fail'
  return st
}

function hasUserDoneOverride(doneMap, checkId) {
  if (!checkId) return false
  return Object.prototype.hasOwnProperty.call(doneMap || {}, checkId)
}

function isCheckDone(check, doneMap, categoryKey) {
  const id = check?.id
  if (hasUserDoneOverride(doneMap, id)) return Boolean(doneMap[id])
  return displayStatus(check, categoryKey || actionCategoryV2(check)) === 'pass'
}

function effectiveStatus(check, doneMap, categoryKey) {
  const base = displayStatus(check, categoryKey || actionCategoryV2(check))
  const id = check?.id
  if (!hasUserDoneOverride(doneMap, id)) return base
  if (doneMap[id]) return 'pass'
  // Si el usuario desmarca algo que venía OK por análisis, deja de verse como OK.
  if (base === 'pass') return 'warn'
  return base
}

function ProgressRing({ done, total }) {
  const safeTotal = total || 1
  const pct = Math.max(0, Math.min(100, Math.round((done / safeTotal) * 100)))
  const radius = 20
  const c = 2 * Math.PI * radius
  const dash = (pct / 100) * c
  return (
    <div className="relative h-14 w-14 shrink-0">
      <svg viewBox="0 0 48 48" className="h-14 w-14 -rotate-90">
        <circle cx="24" cy="24" r={radius} className="fill-none stroke-zinc-200 dark:stroke-zinc-700" strokeWidth="4" />
        <circle
          cx="24"
          cy="24"
          r={radius}
          className="fill-none stroke-emerald-400"
          strokeWidth="4"
          strokeDasharray={`${dash} ${c}`}
          strokeLinecap="round"
        />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center text-lg font-bold text-crece-ink dark:text-zinc-100">
        {done}/{total}
      </span>
    </div>
  )
}

export function CategoryCard({
  section,
  isDone,
  getEffectiveStatus,
  isEn,
  expandedMap,
  onToggleExpanded,
  onToggleDone,
  savingId,
  t,
}) {
  const progress = categoryProgress(section.items, isDone)
  const toDoCount = section.items.reduce((acc, it) => acc + (isDone(it) ? 0 : 1), 0)
  return (
    <section className="rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900/70 overflow-hidden">
      <div className="px-4 sm:px-5 py-4 border-b border-black/8 dark:border-white/10 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{categoryLabel(section.key, t)}</h3>
          <p className="text-sm text-crece-muted mt-0.5">
            <span className="font-semibold text-amber-700 dark:text-amber-300">{toDoCount}</span> {t('geoAccionables.pendingLower')} ·{' '}
            <span className="font-semibold text-zinc-700 dark:text-zinc-300">{progress.done}</span> {t('geoAccionables.doneLower')}
          </p>
        </div>
        <ProgressRing done={progress.done} total={progress.total} />
      </div>
      <ul>
        {section.items.map((c) => {
          const done = isDone(c)
          const busy = savingId === c.id
          const expanded = Boolean(expandedMap[c.id])
          const displaySt = getEffectiveStatus(c, section.key)
          const displayTitle = localizedActionableTitle(c, isEn, section.key)
          const displaySummary = localizeActionableText(c.summary, isEn)
          const displayDetail = localizeActionableText(c.detail, isEn)
          const steps = parseHowToSteps(displayDetail)
          return (
            <li key={c.id} className="border-b border-black/6 dark:border-white/8 last:border-b-0">
              <div className="px-4 sm:px-5 py-3.5">
                <div className="flex items-start gap-3">
                  <input
                    type="checkbox"
                    checked={done}
                    disabled={busy}
                    onChange={() => void onToggleDone(c.id, !done)}
                    className="mt-1 h-5 w-5 rounded-full border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-white/20 dark:bg-zinc-800"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2">
                      <button type="button" onClick={() => onToggleExpanded(c.id)} className="text-left min-w-0 flex-1">
                        <p className={`text-[1.03rem] leading-snug font-semibold text-crece-ink dark:text-zinc-100 ${done ? 'line-through opacity-70' : ''}`}>
                          {displayTitle}
                        </p>
                        {!expanded ? <p className="text-sm text-crece-muted mt-1 line-clamp-1">{displaySummary}</p> : null}
                      </button>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className={`inline-flex items-center rounded-full border px-3 py-1 text-sm font-semibold ${statusStyles(displaySt)}`}>
                          {statusLabel(displaySt, t)}
                        </span>
                        <button
                          type="button"
                          onClick={() => onToggleExpanded(c.id)}
                          className="h-8 w-8 rounded-lg border border-black/10 dark:border-white/10 text-crece-muted inline-flex items-center justify-center leading-none"
                          aria-label={expanded ? t('geoAccionables.collapse') : t('geoAccionables.expand')}
                        >
                          <IconChevron open={expanded} />
                        </button>
                      </div>
                    </div>
                    {expanded ? (
                      <div className="mt-4 space-y-3">
                        <p className="text-sm text-crece-muted leading-relaxed">
                          <span className="font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.whyImportant')}:</span> {displaySummary}
                        </p>
                        {steps.length ? (
                          <div>
                            <p className="text-xs font-bold tracking-wide uppercase text-crece-muted mb-2">{t('geoAccionables.howTo')}</p>
                            <ol className="space-y-2.5">
                              {steps.map((step, idx) => (
                                <li key={`${c.id}-step-${idx}`} className="flex items-start gap-3">
                                  <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-black text-white text-sm font-bold shrink-0">
                                    {idx + 1}
                                  </span>
                                  <span className="text-sm text-crece-ink dark:text-zinc-100 leading-relaxed">{renderTextWithLinks(step)}</span>
                                </li>
                              ))}
                            </ol>
                          </div>
                        ) : null}
                        <div className="flex flex-wrap items-center gap-3 pt-1">
                          <button
                            type="button"
                            onClick={() => void onToggleDone(c.id, !done)}
                            disabled={busy}
                            className="inline-flex items-center rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-900 hover:bg-crece-mint-hover disabled:opacity-60"
                          >
                            {done ? t('geoAccionables.unmarkDone') : t('geoAccionables.markDone')}
                          </button>
                          <span className="text-sm text-crece-muted">
                            {t('geoAccionables.effortHint')} {isEn ? ({ Alta: 'High', Media: 'Medium', Baja: 'Low' }[effortFromAction(c, section.key)] || effortFromAction(c, section.key)) : effortFromAction(c, section.key)} · {t('geoAccionables.priorityLabel')} {priorityLabel(c.relevance, isEn)}
                          </span>
                        </div>
                      </div>
                    ) : null}
                  </div>
                </div>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function actionCategoryV2(check) {
  const id = String(check?.id || '').toLowerCase()
  const title = String(check?.title || '').toLowerCase()
  const detail = String(check?.detail || '').toLowerCase()
  const url = String(check?.primary_url || '').toLowerCase()
  const text = `${id} ${title} ${detail} ${url}`

  if (id.startsWith('src_geo_')) return 'custom_mentions'

  const relevantHints = [
    'wikipedia',
    'reddit',
    'linkedin',
    'g2',
    'clutch',
    'designrush',
    'agency spotter',
    'youtube',
  ]
  if (relevantHints.some((h) => text.includes(h))) return 'relevant_mentions'

  if (String(check?.category || '').toLowerCase() === 'technical') return 'technical'

  return 'other'
}

export function TopProgressStrip({ checksRaw, doneMap, t, extraTotal = 0, extraDone = 0 }) {
  const checksTotal = checksRaw.length
  const total = checksTotal + extraTotal
  const safeTotal = total || 1
  const doneCount = checksRaw.reduce((acc, c) => acc + (isCheckDone(c, doneMap, actionCategoryV2(c)) ? 1 : 0), 0)
  const pendingOnlyCount = checksRaw.reduce(
    (acc, c) =>
      acc +
      (!isCheckDone(c, doneMap, actionCategoryV2(c)) &&
      displayStatus(c, actionCategoryV2(c)) !== 'warn'
        ? 1
        : 0),
    0,
  )
  const reviewCount = checksRaw.reduce(
    (acc, c) => acc + (!isCheckDone(c, doneMap, actionCategoryV2(c)) && displayStatus(c, actionCategoryV2(c)) === 'warn' ? 1 : 0),
    0,
  )
  const doneAll = doneCount + extraDone
  const pendingCount = pendingOnlyCount + reviewCount + Math.max(0, extraTotal - extraDone)
  const donePct = Math.round((doneAll / safeTotal) * 100)
  const pendingPct = Math.round(((pendingOnlyCount + Math.max(0, extraTotal - extraDone)) / safeTotal) * 100)
  const reviewPct = Math.round((reviewCount / safeTotal) * 100)
  return (
    <section className="rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900/70 p-4 sm:p-5">
      <div className="flex items-center justify-between gap-2 mb-2.5">
        <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.progressTitle', { done: doneAll, total, pct: Math.round((doneAll / safeTotal) * 100) })}</p>
        <span className="text-base font-bold text-crece-ink dark:text-zinc-100">{Math.round((doneAll / safeTotal) * 100)}%</span>
      </div>
      <div className="h-2.5 w-full rounded-full overflow-hidden bg-zinc-200 dark:bg-zinc-700 flex">
        <div className="bg-emerald-400" style={{ width: `${donePct}%` }} />
        <div className="bg-amber-400" style={{ width: `${pendingPct}%` }} />
        <div className="bg-zinc-400" style={{ width: `${reviewPct}%` }} />
      </div>
      <div className="mt-3 flex flex-wrap gap-2 text-xs">
        <span className="rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 px-2.5 py-1">{t('geoAccionables.done')} {doneAll}</span>
        <span className="rounded-full bg-amber-50 text-amber-700 border border-amber-200 px-2.5 py-1">{t('geoAccionables.pending')} {pendingCount}</span>
        <span className="rounded-full bg-zinc-100 text-zinc-700 border border-zinc-200 px-2.5 py-1">{t('dashboard.geoActionStatusWarn')} {reviewCount}</span>
      </div>
    </section>
  )
}

function redditThreadUrl(idea) {
  const raw = firstValidRedditThreadUrl(idea)
  return raw ? sourceUrlWithUtm(raw) : null
}

function contentItemKey(type, item, idx) {
  return `${type}:${item?.idea_id || `${idx}-${String(item?.title || '').slice(0, 48)}`}`
}

function normalizeIdeaTitleKey(text) {
  return String(text || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/^recommended title:\s*/i, '')
    .replace(/^titulo recomendado:\s*/i, '')
    .replace(/^hilo de reddit:\s*/i, '')
    .replace(/^reddit thread:\s*/i, '')
    .replace(/[^\w\s]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function stripContentTitlePrefix(type, text) {
  let t = String(text || '').trim()
  if (!t) return ''
  const patterns =
    type === 'reddit'
      ? [/^hilo de reddit:\s*/i, /^reddit thread:\s*/i]
      : type === 'youtube'
      ? [/^título recomendado:\s*/i, /^titulo recomendado:\s*/i, /^recommended title:\s*/i]
      : type === 'gmb'
      ? [/^publicación sugerida:\s*/i, /^publicacion sugerida:\s*/i, /^suggested post:\s*/i]
      : [/^contenido sugerido:\s*/i, /^suggested content:\s*/i]
  let changed = true
  while (changed) {
    changed = false
    for (const re of patterns) {
      if (re.test(t)) {
        t = t.replace(re, '').trim()
        changed = true
      }
    }
  }
  return t
}

function looksLikeLazyTitleTemplate(text) {
  const t = String(text || '').trim().toLowerCase()
  if (!t) return true
  if (t.includes('esta intención de prompt') || t.includes('esta intencion de prompt')) return true
  if (t.includes('this prompt intent') || t.includes('this prompt intention')) return true
  if (t.includes('carrusel sobre esta') || t.includes('carousel about this')) return true
  if (t.includes('propuesta de valor del sitio') || t.includes('your site value proposition')) return true
  if (t.startsWith('contenido sugerido:') && (t.includes('intención') || t.includes('intencion') || t.includes('prompt'))) return true
  if (t.includes('los prompts de tu marca') || t.includes('your brand prompts')) return true
  return false
}

function IconRedditOfficial({ className = 'h-5 w-5' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <circle cx="12" cy="12" r="11" fill="#FF4500" />
      <circle cx="12" cy="13.1" r="5.6" fill="#fff" />
      <circle cx="9.8" cy="12.8" r="1.05" fill="#1a1a1a" />
      <circle cx="14.2" cy="12.8" r="1.05" fill="#1a1a1a" />
      <path d="M9.7 15.2c.7.6 1.5.9 2.3.9.8 0 1.6-.3 2.3-.9" fill="none" stroke="#1a1a1a" strokeWidth="1.1" strokeLinecap="round" />
      <circle cx="7.2" cy="10.8" r="1.05" fill="#fff" />
      <circle cx="16.8" cy="10.8" r="1.05" fill="#fff" />
      <path d="M13 7.5l.7-2.1 2 .5" fill="none" stroke="#fff" strokeWidth="1.1" strokeLinecap="round" />
      <circle cx="15.8" cy="6.2" r=".8" fill="#fff" />
    </svg>
  )
}

function IconYouTubeOfficial({ className = 'h-5 w-5' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <rect x="1.5" y="4.5" width="21" height="15" rx="3.2" fill="#FF0000" />
      <path d="M10 9.2v5.6l5-2.8-5-2.8z" fill="#fff" />
    </svg>
  )
}

function IconGoogleBusiness({ className = 'h-5 w-5' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <rect x="2.5" y="6.2" width="19" height="14.3" rx="2.6" fill="#4285F4" />
      <rect x="1.8" y="4" width="20.4" height="3.6" rx="1.8" fill="#34A853" />
      <path d="M12.2 15.8h3.5c-.3 1.6-1.7 2.8-3.6 2.8-2.2 0-3.9-1.7-3.9-3.9 0-2.2 1.7-3.9 3.9-3.9 1 0 1.9.4 2.6 1l1.1-1.1c-1-.9-2.2-1.5-3.7-1.5-3 0-5.4 2.4-5.4 5.4 0 3 2.4 5.4 5.4 5.4 3.1 0 5.1-2.2 5.1-5.3 0-.3 0-.6-.1-.9h-4.9v2z" fill="#fff" />
    </svg>
  )
}

function IconSocial({ className = 'h-5 w-5' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <circle cx="6.2" cy="12.2" r="2.7" fill="#F43F5E" />
      <circle cx="17.6" cy="6.2" r="2.4" fill="#0A66C2" />
      <circle cx="17.4" cy="17.6" r="2.6" fill="#8B5CF6" />
      <path d="M8.5 11.2l6.7-3.6M8.7 13l6.4 3.7" stroke="#475569" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  )
}

function suggestSocialChannel(idea, isEn = false) {
  const text = `${idea?.title || ''} ${idea?.subtitle || ''} ${idea?.objective || ''} ${idea?.justification?.user_intent || ''}`.toLowerCase()
  const linkedinHints = ['b2b', 'saas', 'software', 'enterprise', 'lead', 'empresa', 'negocio', 'servicio']
  const instagramHints = ['ecommerce', 'retail', 'tienda', 'moda', 'belleza', 'comida', 'restaurante', 'turismo']
  const liScore = linkedinHints.reduce((acc, h) => acc + (text.includes(h) ? 1 : 0), 0)
  const igScore = instagramHints.reduce((acc, h) => acc + (text.includes(h) ? 1 : 0), 0)
  const network = liScore >= igScore ? 'LinkedIn' : 'Instagram'
  return isEn ? `Recommended network: ${network}` : `Red recomendada: ${network}`
}

function normalizeRedditIdeasUnique(items, _isEn, targetCount, excludeKeys) {
  const list = Array.isArray(items) ? items : []
  const out = []
  const seenThreads = new Set()
  const seenTitles = new Set()
  for (const item of list) {
    const rawUrl = firstValidRedditThreadUrl(item)
    if (!rawUrl) continue
    const titleStripped = stripContentTitlePrefix('reddit', item?.title || '')
    if (looksLikeLazyTitleTemplate(titleStripped)) continue
    const titleKey = normalizeIdeaTitleKey(titleStripped)
    if (titleKey && excludeKeys.has(titleKey)) continue
    if (titleKey && seenTitles.has(titleKey)) continue
    const tk = redditCanonicalPostKey(rawUrl)
    if (!tk || seenThreads.has(tk)) continue
    seenThreads.add(tk)
    if (titleKey) seenTitles.add(titleKey)
    out.push({ ...item, title: titleStripped, thread_url: item?.thread_url || rawUrl })
    if (out.length === targetCount) return out
  }
  return out
}

function normalizeIdeasToTargetUnique(
  items,
  type,
  isEn = false,
  targetCount = CONTENT_TARGET_PER_CHANNEL,
  excludeKeys = new Set(),
) {
  if (type === 'reddit') {
    return normalizeRedditIdeasUnique(items, isEn, targetCount, excludeKeys)
  }
  const list = Array.isArray(items) ? items : []
  const out = []
  const seen = new Set(excludeKeys)
  for (const item of list) {
    const stripped = stripContentTitlePrefix(type, item?.title || '')
    if (looksLikeLazyTitleTemplate(stripped)) continue
    const key = normalizeIdeaTitleKey(stripped)
    if (!key || seen.has(key)) continue
    seen.add(key)
    out.push({ ...item, title: stripped })
    if (out.length === targetCount) return out
  }
  return out
}

function redditMetaFromIdea(idea, localeTag) {
  const rawUrl = firstValidRedditThreadUrl(idea) || ''
  const ev = Array.isArray(idea?.evidence) ? idea.evidence : []
  const hit =
    ev.find(
      (e) =>
        e?.kind === 'reddit_thread_result' &&
        typeof e?.result_url === 'string' &&
        isValidRedditThreadUrl(e.result_url.trim()),
    ) ||
    ev.find((e) => typeof e?.result_url === 'string' && isValidRedditThreadUrl(e.result_url.trim())) ||
    null
  let url = null
  try {
    const u = rawUrl || (hit?.result_url ? String(hit.result_url).trim() : '')
    url = u ? new URL(u.startsWith('http') ? u : `https://${u}`) : null
  } catch {
    url = null
  }
  const path = url?.pathname || ''
  const subredditFromUrl = (path.match(/\/r\/([^/]+)/i)?.[1] || '').trim()
  const subredditFromIdea = String(idea?.subreddit || '').replace(/^r\//i, '').trim()
  const subreddit = subredditFromUrl || subredditFromIdea
  const evidenceText = `${hit?.result_title || ''} ${hit?.result_description || ''} ${hit?.snippet || ''}`.toLowerCase()
  const isClosed = /(locked|archived|cerrado|closed)/i.test(evidenceText)
  const publishedRaw = hit?.published_at || hit?.datetime || hit?.timestamp || null
  let publishedLabel = ''
  if (publishedRaw) {
    const d = new Date(publishedRaw)
    if (!Number.isNaN(d.getTime())) {
      publishedLabel = d.toLocaleDateString(localeTag || 'es-AR', { day: '2-digit', month: 'short', year: 'numeric' })
    }
  }
  return { subreddit: subreddit ? `r/${subreddit}` : '', publishedLabel, isClosed }
}

function promptMappedToIdea(idea) {
  const ev = Array.isArray(idea?.evidence) ? idea.evidence : []
  const up = ev.find((e) => e?.source === 'user_prompt')
  return String(up?.prompt_excerpt || up?.summary || '').trim()
}

function redditEvidenceMeta(idea) {
  const ev = Array.isArray(idea?.evidence) ? idea.evidence : []
  const row = ev.find((e) => e?.source === 'dataforseo_serp' && e?.kind === 'reddit_thread_result')
  if (!row) return null
  return {
    resultTitle: String(row?.result_title || '').trim(),
    snippet: String(row?.snippet || '').trim(),
  }
}

function detectIntentFromPrompt(promptText, isEn = false) {
  const p = String(promptText || '').toLowerCase()
  if (!p) return isEn ? 'Informational intent' : 'Intención informacional'
  if (/\b(vs|versus|compar|alternativ|mejor)\b/.test(p)) return isEn ? 'Comparative intent' : 'Intención comparativa'
  if (/\b(c[oó]mo|how|paso a paso|tutorial|gu[ií]a)\b/.test(p)) return isEn ? 'How-to intent' : 'Intención de cómo hacerlo'
  if (/\b(precio|cost|cotiza|contratar|buy|comprar)\b/.test(p)) return isEn ? 'Transactional intent' : 'Intención transaccional'
  return isEn ? 'Informational intent' : 'Intención informacional'
}

function removeAuthorityContext(text) {
  return String(text || '')
    .replace(/contexto de autoridad\s*\([^)]*\)\.?/gi, '')
    .replace(/authority context\s*\([^)]*\)\.?/gi, '')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

function contentStatusClass(status) {
  if (status === 'pending') return 'bg-amber-50 text-amber-700 border-amber-200'
  if (status === 'done') return 'bg-emerald-50 text-emerald-700 border-emerald-200'
  return 'bg-zinc-100 text-zinc-700 border-zinc-200'
}

function ContentQuadrantCard({
  title,
  items,
  type,
  t,
  localeTag,
  isEn,
  checkedMap,
  onToggleChecked,
  onRequestMore,
  requestBusy,
  emptyMessage,
  partialNote,
}) {
  const [expanded, setExpanded] = useState({})
  const headerIcon =
    type === 'reddit' ? <IconRedditOfficial /> : type === 'youtube' ? <IconYouTubeOfficial /> : type === 'gmb' ? <IconGoogleBusiness /> : <IconSocial />
  return (
    <div className="rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900/70 overflow-hidden">
      <div className="px-4 sm:px-5 py-4 border-b border-black/8 dark:border-white/10 flex items-center justify-between">
        <h4 className="text-base font-semibold text-crece-ink dark:text-zinc-100 flex items-center gap-2">
          {headerIcon}
          {title}
        </h4>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onRequestMore?.(type)}
            disabled={requestBusy}
            className="inline-flex items-center rounded-lg border border-black/10 dark:border-white/15 bg-zinc-50 dark:bg-zinc-800 px-2.5 py-1 text-xs font-semibold text-crece-ink dark:text-zinc-100 hover:bg-zinc-100 dark:hover:bg-zinc-700 disabled:opacity-50"
          >
            {requestBusy ? t('geoAccionables.requestingMore') : t('geoAccionables.requestMore')}
          </button>
          <span className="text-xs font-semibold text-crece-muted">{items.length}/{CONTENT_TARGET_PER_CHANNEL}</span>
        </div>
      </div>
      {partialNote ? (
        <p className="px-4 sm:px-5 py-2 text-xs text-amber-800 bg-amber-50/80 border-b border-amber-100 dark:bg-amber-950/30 dark:text-amber-100 dark:border-amber-900/40">
          {partialNote}
        </p>
      ) : null}
      <ul>
        {items.map((item, idx) => {
          const itemKey = contentItemKey(type, item, idx)
          const isOpen = Boolean(expanded[itemKey])
          const isChecked = Boolean(checkedMap[itemKey])
          const status = isChecked ? 'done' : 'pending'
          const threadUrl = type === 'reddit' ? redditThreadUrl(item) : null
          const meta = type === 'reddit' ? redditMetaFromIdea(item, localeTag) : null
          const mappedPrompt = promptMappedToIdea(item)
          const redditMeta = type === 'reddit' ? redditEvidenceMeta(item) : null
          return (
            <li key={itemKey} className="border-b border-black/6 dark:border-white/8 last:border-b-0">
              <div className="px-4 sm:px-5 py-3.5">
                <div className="flex items-start gap-3">
                  <input
                    type="checkbox"
                    checked={isChecked}
                    onChange={() => onToggleChecked?.(itemKey)}
                    className="mt-1 h-5 w-5 rounded-full border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-white/20 dark:bg-zinc-800"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2">
                      <button type="button" onClick={() => setExpanded((prev) => ({ ...prev, [itemKey]: !prev[itemKey] }))} className="text-left min-w-0 flex-1">
                        <p className={`text-[1.03rem] leading-snug font-semibold text-crece-ink dark:text-zinc-100 ${isChecked ? 'line-through opacity-70' : ''}`}>
                          {type === 'reddit'
                            ? `${isEn ? 'Reddit thread:' : 'Hilo de Reddit:'} ${stripContentTitlePrefix('reddit', item.title)}`
                            : type === 'youtube'
                            ? `${isEn ? 'Recommended title:' : 'Título recomendado:'} ${stripContentTitlePrefix('youtube', item.title)}`
                            : type === 'gmb'
                            ? `${isEn ? 'Suggested post:' : 'Publicación sugerida:'} ${stripContentTitlePrefix('gmb', item.title)}`
                            : `${isEn ? 'Suggested content:' : 'Contenido sugerido:'} ${stripContentTitlePrefix('social_media', item.title)}`}
                        </p>
                        {!isOpen ? (
                          <p className="text-sm text-crece-muted mt-1 line-clamp-1">{item.subtitle || item.objective || t('geoAccionables.recommendedContent')}</p>
                        ) : null}
                      </button>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className={`inline-flex items-center rounded-full border px-3 py-1 text-sm font-semibold ${contentStatusClass(status)}`}>
                          {status === 'done' ? t('dashboard.geoActionStatusPass') : t('dashboard.geoActionStatusFail')}
                        </span>
                        <button
                          type="button"
                          onClick={() => setExpanded((prev) => ({ ...prev, [itemKey]: !prev[itemKey] }))}
                          className="h-8 w-8 rounded-lg border border-black/10 dark:border-white/10 text-crece-muted inline-flex items-center justify-center leading-none"
                          aria-label={isOpen ? t('geoAccionables.collapse') : t('geoAccionables.expand')}
                        >
                          <IconChevron open={isOpen} />
                        </button>
                      </div>
                    </div>
                    {isOpen ? (
                      <div className="mt-4 space-y-3">
                        {type === 'reddit' ? (
                          <>
                            <div className="flex flex-wrap items-center gap-2">
                              {meta?.subreddit ? (
                                <span className="inline-flex items-center rounded-full border border-violet-200 bg-violet-50 px-2.5 py-0.5 text-xs font-semibold text-violet-700">
                                  {meta.subreddit}
                                </span>
                              ) : null}
                              {meta?.publishedLabel ? (
                                <span className="inline-flex items-center rounded-full border border-zinc-200 bg-zinc-50 px-2.5 py-0.5 text-xs font-semibold text-zinc-700">
                                  {isEn ? 'Published:' : 'Publicado:'} {meta.publishedLabel}
                                </span>
                              ) : null}
                              {meta?.isClosed ? (
                                <span className="inline-flex items-center rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-700">
                                  {isEn ? 'Closed thread' : 'Hilo cerrado'}
                                </span>
                              ) : (
                                <span className="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
                                  {isEn ? 'Open thread' : 'Hilo abierto'}
                                </span>
                              )}
                            </div>
                            <p className="text-sm text-crece-muted leading-relaxed">
                              <span className="font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.whyImportant')}:</span> {removeAuthorityContext(item.objective || item.subtitle || t('geoAccionables.recommendedContent'))}
                            </p>
                            {mappedPrompt ? (
                              <p className="text-xs text-crece-muted leading-relaxed">
                                <span className="font-semibold">{isEn ? 'Mapped prompt:' : 'Prompt analizado:'}</span> {mappedPrompt}
                              </p>
                            ) : null}
                            {redditMeta?.resultTitle ? (
                              <p className="text-xs text-crece-muted leading-relaxed">
                                <span className="font-semibold">{isEn ? 'Thread title:' : 'Título del hilo:'}</span> {redditMeta.resultTitle}
                              </p>
                            ) : null}
                            {threadUrl && !meta?.isClosed ? (
                              <a
                                href={threadUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex text-xs font-semibold text-sky-700 dark:text-sky-300 underline"
                              >
                                {t('geoAccionables.openRedditThread')}
                              </a>
                            ) : null}
                          </>
                        ) : type === 'youtube' ? (
                          <div>
                            <p className="text-sm text-crece-muted leading-relaxed mb-2">
                              {isEn
                                ? 'Create this video to answer the exact user question with real value. The recommendation is generated from your own prompt intent, so the video should solve that intent clearly and practically.'
                                : 'Creá este video para responder la duda exacta del usuario con valor real. La recomendación se generó a partir de un prompt de tu usuario, por eso debe resolver esa intención de forma clara y práctica.'}
                            </p>
                            {mappedPrompt ? (
                              <p className="text-xs text-crece-muted leading-relaxed mb-2">
                                <span className="font-semibold">{isEn ? 'Mapped prompt:' : 'Prompt analizado:'}</span> {mappedPrompt}
                              </p>
                            ) : null}
                            <p className="text-xs text-crece-muted leading-relaxed mb-2">
                              <span className="font-semibold">{isEn ? 'Detected intent:' : 'Intención detectada:'}</span> {detectIntentFromPrompt(mappedPrompt, isEn)}
                            </p>
                          </div>
                        ) : type === 'gmb' ? (
                          <div className="space-y-2">
                            <p className="text-sm text-crece-muted leading-relaxed">
                              {isEn
                                ? 'Publish this on your Google Business Profile to keep your listing active and improve local trust signals.'
                                : 'Publicá esto en Google Mi Negocio para mantener tu perfil activo y mejorar señales de confianza local.'}
                            </p>
                            <p className="text-sm text-crece-muted leading-relaxed">
                              <span className="font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.whyImportant')}:</span>{' '}
                              {removeAuthorityContext(item.objective || item.subtitle || t('geoAccionables.recommendedContent'))}
                            </p>
                          </div>
                        ) : (
                          <div className="space-y-2">
                            <span className="inline-flex items-center rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-xs font-semibold text-sky-700">
                              {suggestSocialChannel(item, isEn)}
                            </span>
                            <p className="text-sm text-crece-muted leading-relaxed">
                              {isEn
                                ? 'Use this social piece to strengthen brand recall and generate qualified demand in the recommended network.'
                                : 'Usá esta pieza para reforzar recordación de marca y generar demanda calificada en la red recomendada.'}
                            </p>
                            <p className="text-sm text-crece-muted leading-relaxed">
                              <span className="font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.whyImportant')}:</span>{' '}
                              {removeAuthorityContext(item.objective || item.subtitle || t('geoAccionables.recommendedContent'))}
                            </p>
                          </div>
                        )}
                      </div>
                    ) : null}
                  </div>
                </div>
              </div>
            </li>
          )
        })}
        {items.length === 0 ? (
          <li className="px-4 sm:px-5 py-4 text-sm text-crece-muted">{emptyMessage || t('geoAccionables.contentEmpty')}</li>
        ) : null}
      </ul>
    </div>
  )
}

export function UnifiedContentQuadrants({
  ideas,
  t,
  localeTag,
  isEn,
  checkedMap,
  onToggleChecked,
  onRequestMore,
  requestingChannel,
  excludeByChannel,
  planLoading,
  planError,
  planMeta,
  onRegeneratePlan,
}) {
  const tr = useCallback(
    (key, fallbackEs, fallbackEn) => {
      const raw = t(key)
      if (raw === key) return isEn ? fallbackEn : fallbackEs
      return raw
    },
    [isEn, t],
  )
  const redditCandidates = (ideas || []).filter((i) => i?.channel === 'reddit')
  const reddit = normalizeIdeasToTargetUnique(
    redditCandidates.filter((it) => !redditMetaFromIdea(it, localeTag).isClosed),
    'reddit',
    isEn,
    CONTENT_TARGET_PER_CHANNEL,
    excludeByChannel?.reddit || new Set(),
  )
  const youtube = normalizeIdeasToTargetUnique(
    (ideas || []).filter((i) => i?.channel === 'youtube'),
    'youtube',
    isEn,
    CONTENT_TARGET_PER_CHANNEL,
    excludeByChannel?.youtube || new Set(),
  )
  const redditEmptyMessage =
    reddit.length === 0
      ? tr(
          'geoAccionables.contentRedditEmpty',
          'No hay hilos de Reddit disponibles para esta marca. Regenera el plan o agrega prompts más específicos.',
          'No Reddit threads are available for this brand. Regenerate the plan or add more specific prompts.',
        )
      : null
  const redditPartialNote =
    null
  const hasAnyIdeas = (ideas || []).length > 0
  const lockMs = typeof planMeta?.content_plan_locked_until === 'number' ? planMeta.content_plan_locked_until : null
  const [nowMs] = useState(() => Date.now())
  const locked = lockMs != null && lockMs > nowMs
  const regenerateLabelRaw = tr(
    'geoAccionables.contentPlanRegenerate',
    'Regenerar plan de contenidos',
    'Regenerate content plan',
  )
  const regenerateLabel =
    regenerateLabelRaw === 'geoAccionables.contentPlanRegenerate'
      ? isEn
        ? 'Regenerate content plan'
        : 'Regenerar plan de contenidos'
      : regenerateLabelRaw

  return (
    <section className="mt-7 space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <h3 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.contentUnifiedTitle')}</h3>
        {onRegeneratePlan ? (
          <button
            type="button"
            onClick={() => onRegeneratePlan()}
            disabled={planLoading || locked}
            className="inline-flex items-center justify-center rounded-xl border border-crece-mint/60 bg-crece-mint-soft/80 px-4 py-2 text-sm font-semibold text-crece-ink hover:bg-crece-mint-soft disabled:opacity-50 dark:bg-emerald-950/40 dark:text-emerald-100"
          >
            {planLoading
              ? tr(
                  'geoAccionables.contentPlanGenerating',
                  'Generando recomendaciones con tus prompts y OpenAI…',
                  'Generating recommendations from your prompts with OpenAI…',
                )
              : regenerateLabel}
          </button>
        ) : null}
      </div>
      {planLoading ? (
        <p className="text-sm text-crece-muted">
          {tr(
            'geoAccionables.contentPlanGenerating',
            'Generando recomendaciones con tus prompts y OpenAI…',
            'Generating recommendations from your prompts with OpenAI…',
          )}
        </p>
      ) : null}
      {planError ? (
        <p className="text-sm text-red-700 dark:text-red-300">{planError}</p>
      ) : null}
      {!planLoading && !hasAnyIdeas && !planError ? (
        <p className="text-sm text-crece-muted">
          {locked
            ? tr(
                'geoAccionables.contentPlanLocked',
                'Ya generaste el plan esta semana. Podés pedir nuevos por canal o esperar al próximo lunes (UTC).',
                'You already generated the plan this week. Request more by channel or wait until next Monday (UTC).',
              )
            : tr(
                'geoAccionables.contentPlanPendingScan',
                'El plan de contenidos se genera al terminar el análisis. Si acabás de correr un scan, esperá unos minutos y recargá.',
                'The content plan is generated when analysis finishes. If you just ran a scan, wait a few minutes and refresh.',
              )}
        </p>
      ) : null}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <ContentQuadrantCard
          title={isEn ? 'Where to appear on Reddit' : 'Dónde aparecer en Reddit'}
          items={reddit}
          type="reddit"
          t={t}
          localeTag={localeTag}
          isEn={isEn}
          checkedMap={checkedMap}
          onToggleChecked={onToggleChecked}
          onRequestMore={onRequestMore}
          requestBusy={requestingChannel === 'reddit'}
          emptyMessage={redditEmptyMessage}
          partialNote={redditPartialNote}
        />
        <ContentQuadrantCard
          title={isEn ? 'Create YouTube videos' : 'Crear videos de YouTube'}
          items={youtube}
          type="youtube"
          t={t}
          localeTag={localeTag}
          isEn={isEn}
          checkedMap={checkedMap}
          onToggleChecked={onToggleChecked}
          onRequestMore={onRequestMore}
          requestBusy={requestingChannel === 'youtube'}
        />
      </div>
    </section>
  )
}

export default function GeoAccionables() {
  const { user } = useOutletContext() || {}
  const { scanRunning, promptRecalcBusy } = useScanRunning()
  const { t, localeTag } = useI18n()
  const isEn = String(localeTag || '').toLowerCase().startsWith('en')
  const [searchParams, setSearchParams] = useSearchParams()
  // Tabs extra (fechas / contenido): solo admin de plataforma en su propia cuenta.
  // No usar actor_is_platform_admin: al impersonar un cliente debe verse como el cliente.
  const showAdminGeoTabs = Boolean(user?.is_platform_admin && !user?.impersonating)

  const tabFromUrl = String(searchParams.get('tab') || '').trim().toLowerCase()
  const focusBatchId = String(searchParams.get('batch') || '').trim()
  const initialTab = tabFromUrl === 'piloto'
    ? 'piloto'
    : tabFromUrl === 'opportunities'
      ? 'opportunities'
      : (showAdminGeoTabs && (tabFromUrl === 'actionables' || tabFromUrl === 'content') ? tabFromUrl : 'generate')

  const [activeTab, setActiveTab] = useState(initialTab)
  const [contentCheckedMap, setContentCheckedMap] = useState({})
  const [requestingChannel, setRequestingChannel] = useState(null)
  const [contentExcludeByChannel, setContentExcludeByChannel] = useState({
    reddit: new Set(),
    youtube: new Set(),
    gmb: new Set(),
    social_media: new Set(),
  })
  const [planResult, setPlanResult] = useState(null)
  const [planLoading, setPlanLoading] = useState(false)
  const [planError, setPlanError] = useState('')
  const [activeBrandId, setActiveBrandId] = useState('')
  const planLoadGenRef = useRef(0)

  useEffect(() => {
    if (tabFromUrl === 'piloto') {
      setActiveTab('piloto')
      return
    }
    if (tabFromUrl === 'opportunities') {
      setActiveTab('opportunities')
      return
    }
    if (!showAdminGeoTabs && (activeTab === 'actionables' || activeTab === 'content')) {
      setActiveTab('generate')
    }
  }, [tabFromUrl, showAdminGeoTabs, activeTab])

  function selectTab(tab) {
    setActiveTab(tab)
    const next = new URLSearchParams(searchParams)
    if (tab === 'generate') next.delete('tab')
    else next.set('tab', tab)
    if (tab !== 'piloto') next.delete('batch')
    setSearchParams(next, { replace: true })
  }

  useEffect(() => {
    if (!user?.id) return
    let cancelled = false
    listBrands()
      .then((d) => {
        if (cancelled) return
        const fromActive = String(d?.active_brand_id || '').trim()
        const fromFlag = (d?.brands || []).find((b) => b?.is_active)?.id
        setActiveBrandId(fromActive || String(fromFlag || '').trim())
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [user?.id])

  const contentBrandId = activeBrandId

  const contentIdeasRaw = useMemo(() => (Array.isArray(planResult?.plan?.ideas) ? planResult.plan.ideas : []), [planResult?.plan?.ideas])
  const onToggleContentChecked = useCallback((key) => {
    setContentCheckedMap((prev) => ({ ...prev, [key]: !prev[key] }))
  }, [])

  const applyPlanResponse = useCallback((data) => {
    if (data?.plan && typeof data.plan === 'object') {
      setPlanResult(data)
    } else {
      setPlanResult(null)
    }
  }, [])

  /** Caché del scan (post-análisis); si falta y el scan ya terminó, genera una vez sin imágenes. */
  const ensureContentPlan = useCallback(
    async ({ allowBuild = true, silent = false } = {}) => {
      if (!contentBrandId) return
      // Las lecturas silenciosas (polling) no deben cancelar la carga visible ni dejarla "pegada".
      const gen = silent ? planLoadGenRef.current : planLoadGenRef.current + 1
      if (!silent) {
        planLoadGenRef.current = gen
        setPlanLoading(true)
      }
      setPlanError('')
      try {
        let p = await fetchContentRecommendationsPlan({
          brandId: contentBrandId,
          withImages: false,
          onlyCached: true,
        })
        if (gen !== planLoadGenRef.current) return

        const hasPlan = p?.plan && typeof p.plan === 'object'
        const outdated = Boolean(p?.meta?.cache_outdated_vs_latest_scan)
        const ideas = Array.isArray(p?.plan?.ideas) ? p.plan.ideas : []
        const youtubeCount = ideas.filter((it) => it?.channel === 'youtube').length
        // Mantener YouTube cacheado aunque Reddit salga vacío por filtros estrictos.
        // Solo forzamos rebuild automático cuando falta YouTube o el cache está desactualizado.
        const hasMinimumYoutube = youtubeCount >= 3
        if (hasPlan && !outdated && hasMinimumYoutube) {
          applyPlanResponse(p)
          return
        }

        if (!allowBuild) {
          applyPlanResponse(null)
          return
        }

        p = await fetchContentRecommendationsPlan({
          brandId: contentBrandId,
          withImages: false,
          onlyCached: false,
          regenerate: Boolean(user?.actor_is_platform_admin),
        })
        if (gen !== planLoadGenRef.current) return
        applyPlanResponse(p)
      } catch (e) {
        if (gen !== planLoadGenRef.current) return
        setPlanResult(null)
        setPlanError(e?.message || t('adminTesting.contentPlanRunError'))
      } finally {
        if (gen === planLoadGenRef.current && !silent) setPlanLoading(false)
      }
    },
    [
      applyPlanResponse,
      contentBrandId,
      t,
      user?.actor_is_platform_admin,
    ],
  )

  // Failsafe UI: nunca dejar el estado "Generando..." pegado indefinidamente.
  useEffect(() => {
    if (!planLoading) return undefined
    const id = window.setTimeout(() => setPlanLoading(false), 25000)
    return () => window.clearTimeout(id)
  }, [planLoading])

  /** Solo admins: forzar regeneración completa del plan. */
  const runContentPlanAdminRegenerate = useCallback(async () => {
    if (!contentBrandId || !user?.actor_is_platform_admin) return
    const gen = planLoadGenRef.current + 1
    planLoadGenRef.current = gen
    setPlanLoading(true)
    setPlanError('')
    try {
      const data = await fetchContentRecommendationsPlan({
        brandId: contentBrandId,
        withImages: false,
        onlyCached: false,
        regenerate: true,
      })
      if (gen !== planLoadGenRef.current) return
      applyPlanResponse(data)
    } catch (e) {
      if (gen !== planLoadGenRef.current) return
      setPlanError(e.message || t('adminTesting.contentPlanRunError'))
    } finally {
      if (gen === planLoadGenRef.current) setPlanLoading(false)
    }
  }, [applyPlanResponse, contentBrandId, t, user?.actor_is_platform_admin])

  const requestMoreForChannel = useCallback(
    (channel) => {
      const type = channel === 'social_media' ? 'social_media' : channel
      setRequestingChannel(channel)
      try {
        const channelItems = (contentIdeasRaw || []).filter((i) => i?.channel === channel)
        const exclude = contentExcludeByChannel?.[channel] || new Set()
        const currentlyShown = normalizeIdeasToTargetUnique(
          channelItems,
          type,
          isEn,
          CONTENT_TARGET_PER_CHANNEL,
          exclude,
        )
        const nextExclude = new Set(exclude)
        currentlyShown.forEach((it) => {
          const k = normalizeIdeaTitleKey(stripContentTitlePrefix(type, it?.title || ''))
          if (k) nextExclude.add(k)
        })
        const moreAvailable = normalizeIdeasToTargetUnique(
          channelItems,
          type,
          isEn,
          CONTENT_TARGET_PER_CHANNEL,
          nextExclude,
        ).length > 0

        setContentExcludeByChannel((prev) => ({ ...prev, [channel]: nextExclude }))

        if (!moreAvailable && !planLoading) {
          void ensureContentPlan({ allowBuild: true })
        }
      } finally {
        window.setTimeout(() => setRequestingChannel(null), 280)
      }
    },
    [contentExcludeByChannel, contentIdeasRaw, ensureContentPlan, isEn, planLoading],
  )

  useEffect(() => {
    if (!user?.id || !contentBrandId) return undefined
    void ensureContentPlan({ allowBuild: false })
    return () => {
      planLoadGenRef.current += 1
    }
  }, [user?.id, contentBrandId, ensureContentPlan])

  useEffect(() => {
    if (!contentBrandId) return undefined
    const onScanDone = () => {
      void ensureContentPlan({ allowBuild: false })
    }
    window.addEventListener(CRECE_SCAN_COMPLETED_EVENT, onScanDone)
    return () => window.removeEventListener(CRECE_SCAN_COMPLETED_EVENT, onScanDone)
  }, [contentBrandId, ensureContentPlan])

  /** Mientras el análisis finaliza, reintentar solo caché (sin regenerar OpenAI). */
  useEffect(() => {
    if (!contentBrandId || planResult?.plan) return undefined
    if (!scanRunning && !promptRecalcBusy) return undefined
    const poll = () => {
      void ensureContentPlan({ allowBuild: false, silent: true })
    }
    poll()
    const id = window.setInterval(poll, 5000)
    return () => window.clearInterval(id)
  }, [contentBrandId, ensureContentPlan, planResult?.plan, promptRecalcBusy, scanRunning])

  const contentIdeasForTotals = useMemo(() => {
    const redditCandidates = contentIdeasRaw.filter((i) => i?.channel === 'reddit')
    const reddit = normalizeIdeasToTargetUnique(
      redditCandidates.filter((it) => !redditMetaFromIdea(it, localeTag).isClosed),
      'reddit',
      isEn,
      CONTENT_TARGET_PER_CHANNEL,
      contentExcludeByChannel.reddit,
    )
    const youtube = normalizeIdeasToTargetUnique(
      contentIdeasRaw.filter((i) => i?.channel === 'youtube'),
      'youtube',
      isEn,
      CONTENT_TARGET_PER_CHANNEL,
      contentExcludeByChannel.youtube,
    )
    return { reddit, youtube }
  }, [contentIdeasRaw, localeTag, isEn, contentExcludeByChannel])

  const contentTotals = useMemo(() => {
    const all = [
      ...contentIdeasForTotals.reddit.map((it, idx) => contentItemKey('reddit', it, idx)),
      ...contentIdeasForTotals.youtube.map((it, idx) => contentItemKey('youtube', it, idx)),
    ]
    const total = all.length
    const done = all.reduce((acc, key) => acc + (contentCheckedMap[key] ? 1 : 0), 0)
    return { total, done }
  }, [contentIdeasForTotals, contentCheckedMap])

  if (!user) {
    return <Navigate to="/" replace />
  }

  return (
    <div className="w-full max-w-[1400px] mx-auto space-y-6 sm:space-y-8 text-crece-ink">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 flex-1">
          <h1 className="text-xl sm:text-2xl font-bold text-crece-ink tracking-tight mb-1">{t('geoAccionables.title')}</h1>
          <p className="text-crece-muted text-sm sm:text-base">
            {t(showAdminGeoTabs ? 'geoAccionables.intro' : 'geoAccionables.introClient')}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => selectTab('generate')}
          className={`rounded-xl border px-4 py-2 text-sm font-semibold ${
            activeTab === 'generate'
              ? 'border-crece-mint/70 bg-crece-mint-soft/80 text-crece-ink'
              : 'border-black/12 dark:border-white/18 text-crece-muted bg-white/70 dark:bg-zinc-900/70'
          }`}
        >
          {t('geoAccionables.digest.tab')}
        </button>
        <button
          type="button"
          onClick={() => selectTab('opportunities')}
          className={`rounded-xl border px-4 py-2 text-sm font-semibold ${
            activeTab === 'opportunities'
              ? 'border-crece-mint/70 bg-crece-mint-soft/80 text-crece-ink'
              : 'border-black/12 dark:border-white/18 text-crece-muted bg-white/70 dark:bg-zinc-900/70'
          }`}
        >
          {t('geoAccionables.tabOpportunities')}
        </button>
        <button
          type="button"
          onClick={() => selectTab('piloto')}
          className={`rounded-xl border px-4 py-2 text-sm font-semibold ${
            activeTab === 'piloto'
              ? 'border-crece-mint/70 bg-crece-mint-soft/80 text-crece-ink'
              : 'border-black/12 dark:border-white/18 text-crece-muted bg-white/70 dark:bg-zinc-900/70'
          }`}
        >
          {t('geoAccionables.tabPiloto')}
        </button>
        {showAdminGeoTabs ? (
          <button
            type="button"
            onClick={() => selectTab('actionables')}
            className={`rounded-xl border px-4 py-2 text-sm font-semibold ${
              activeTab === 'actionables'
                ? 'border-crece-mint/70 bg-crece-mint-soft/80 text-crece-ink'
                : 'border-black/12 dark:border-white/18 text-crece-muted bg-white/70 dark:bg-zinc-900/70'
            }`}
          >
            {t('geoAccionables.tabActionables')}
          </button>
        ) : null}
        {showAdminGeoTabs ? (
          <button
            type="button"
            onClick={() => selectTab('content')}
            className={`rounded-xl border px-4 py-2 text-sm font-semibold ${
              activeTab === 'content'
                ? 'border-crece-mint/70 bg-crece-mint-soft/80 text-crece-ink'
                : 'border-black/12 dark:border-white/18 text-crece-muted bg-white/70 dark:bg-zinc-900/70'
            }`}
          >
            {t('geoAccionables.tabContent')}
          </button>
        ) : null}
      </div>

      <div hidden={activeTab !== 'generate'}>
        <GeoGenerateActionablesPanel brandId={contentBrandId} user={user} />
      </div>

      <div hidden={activeTab !== 'opportunities'}>
        <GeoBusinessOpportunitiesPanel />
      </div>

      <div hidden={activeTab !== 'piloto'}>
        <GeoPilotoActionsPanel t={t} focusBatchId={focusBatchId} />
      </div>

      {showAdminGeoTabs ? (
        <div hidden={activeTab !== 'actionables'}>
          {contentBrandId ? (
            <GeoPlaybookAccionablesPanel
              brandId={contentBrandId}
              t={t}
              isEn={isEn}
              localeTag={localeTag}
            />
          ) : null}
        </div>
      ) : null}

      {showAdminGeoTabs && activeTab === 'content' ? (
        isTrialPlanRestricted(user) ? (
          <section className="crece-card space-y-3 p-6 text-center">
            <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{t('geoAccionables.studioLockedTitle')}</h2>
            <p className="mx-auto max-w-xl text-sm text-crece-muted">{t('geoAccionables.studioLockedBody')}</p>
            <Link
              to={profilePaymentsPath()}
              className="inline-flex items-center rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-crece-mint-hover"
            >
              {t('geoAccionables.studioLockedCta')}
            </Link>
          </section>
        ) : contentBrandId ? (
          <AdminContentStudio
            brandId={contentBrandId}
            hideBrandPicker
            showCarousel={false}
            useUserApi
          />
        ) : (
          <p className="text-sm text-crece-muted">{t('geoAccionables.studioIntro')}</p>
        )
      ) : null}
    </div>
  )
}

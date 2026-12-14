import { getPanel, getSources } from '../api'
import { sourcesListFromPayload } from '../hooks/useSourcesPanel.js'

/** Análisis completado inmediatamente anterior al actual (misma marca). */
export function getPreviousScanPoint({ visibilityHistory, currentScanId, scanStartedIso }) {
  if (!scanStartedIso) return null
  const cur = new Date(scanStartedIso).getTime()
  if (Number.isNaN(cur)) return null
  const pts = (visibilityHistory || [])
    .filter((p) => p?.started_at != null && p.visibility_pct != null && p.scan_id !== currentScanId)
    .map((p) => ({ p, t: new Date(p.started_at).getTime() }))
    .filter((x) => !Number.isNaN(x.t) && x.t < cur)
  if (!pts.length) return null
  let best = pts[0]
  for (let i = 1; i < pts.length; i++) {
    if (pts[i].t > best.t) best = pts[i]
  }
  return best.p
}

function fmtPct(n, localeTag) {
  if (n == null || Number.isNaN(Number(n))) return '—'
  return `${Number(n).toLocaleString(localeTag, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`
}

function fmtDr(n) {
  if (n == null || Number.isNaN(Number(n))) return '—'
  const x = Number(n)
  return x % 1 === 0 ? String(Math.round(x)) : x.toFixed(1)
}

function sourcesCount(payload) {
  return dedupSourcesByUrl(payload).length
}

function sourcesMentioningBrand(payload) {
  return dedupSourcesByUrl(payload).filter((s) => s?.mentions_brand).length
}

function dedupSourcesByUrl(payload) {
  const list = sourcesListFromPayload(payload)
  const byUrl = new Map()
  for (const s of list) {
    const key = (s?.url || '').trim()
    if (!key || byUrl.has(key)) continue
    byUrl.set(key, s)
  }
  return [...byUrl.values()]
}

function ownBrandDr(panel) {
  const rows = panel?.competitors || []
  const own = rows.find((r) => r?.is_own_brand)
  const dr = own?.domain_rating
  return dr != null && !Number.isNaN(Number(dr)) ? Number(dr) : null
}

/**
 * @param {{ currentPanel: object, currentSourcesPayload: object|null, localeTag: string, t: Function }} ctx
 * @returns {Promise<{ items: string[], prevDateLabel: string|null, hasPrevious: boolean }>}
 */
export async function buildWhatChangedReport({ currentPanel, currentSourcesPayload, localeTag, t }) {
  const prevPoint = getPreviousScanPoint({
    visibilityHistory: currentPanel?.visibility_history,
    currentScanId: currentPanel?.scan_id,
    scanStartedIso: currentPanel?.scan_started_at,
  })

  if (!prevPoint?.scan_id) {
    return {
      hasPrevious: false,
      prevDateLabel: null,
      items: [t('dashboard.whatChanged.noPrevious')],
    }
  }

  const prevDateLabel = prevPoint.started_at
    ? new Date(prevPoint.started_at).toLocaleDateString(localeTag, {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      })
    : null

  let prevPanel = null
  let prevSourcesPayload = null
  try {
    ;[prevPanel, prevSourcesPayload] = await Promise.all([
      getPanel(prevPoint.scan_id),
      getSources(prevPoint.scan_id),
    ])
  } catch {
    return {
      hasPrevious: true,
      prevDateLabel,
      items: [t('dashboard.whatChanged.loadError')],
    }
  }

  const items = []

  const curVis = currentPanel?.visibility_pct
  const prevVis = prevPoint.visibility_pct
  if (curVis != null && prevVis != null) {
    const now = Number(curVis)
    const prev = Number(prevVis)
    if (!Number.isNaN(now) && !Number.isNaN(prev)) {
      const delta = Math.round((now - prev) * 10) / 10
      const sign = delta > 0 ? '+' : ''
      items.push(
        t('dashboard.whatChanged.visibility', {
          prev: fmtPct(prev, localeTag),
          now: fmtPct(now, localeTag),
          delta: `${sign}${delta}`,
        }),
      )
    }
  }

  const curDr = ownBrandDr(currentPanel)
  const prevDr = ownBrandDr(prevPanel)
  if (curDr != null && prevDr != null && curDr !== prevDr) {
    const delta = Math.round((curDr - prevDr) * 10) / 10
    const sign = delta > 0 ? '+' : ''
    items.push(
      t('dashboard.whatChanged.dr', {
        prev: fmtDr(prevDr),
        now: fmtDr(curDr),
        delta: `${sign}${delta}`,
      }),
    )
  }

  const curSrc = sourcesCount(currentSourcesPayload)
  const prevSrc = sourcesCount(prevSourcesPayload)
  if (curSrc !== prevSrc) {
    const delta = curSrc - prevSrc
    const sign = delta > 0 ? '+' : ''
    items.push(
      t('dashboard.whatChanged.sources', {
        prev: prevSrc,
        now: curSrc,
        delta: `${sign}${delta}`,
      }),
    )
  }

  const curMentions = sourcesMentioningBrand(currentSourcesPayload)
  const prevMentions = sourcesMentioningBrand(prevSourcesPayload)
  if (curMentions !== prevMentions) {
    const delta = curMentions - prevMentions
    const sign = delta > 0 ? '+' : ''
    items.push(
      t('dashboard.whatChanged.sourcesMentionBrand', {
        prev: prevMentions,
        now: curMentions,
        delta: `${sign}${delta}`,
      }),
    )
  }

  const curPrompts = currentPanel?.results_by_prompt || []
  const prevPrompts = prevPanel?.results_by_prompt || []
  const prevById = new Map(prevPrompts.map((r) => [String(r.prompt_id), r]))
  const curIds = new Set(curPrompts.map((r) => String(r.prompt_id)))
  const prevIds = new Set(prevPrompts.map((r) => String(r.prompt_id)))

  const added = curPrompts.filter((r) => !prevIds.has(String(r.prompt_id)))
  const removed = prevPrompts.filter((r) => !curIds.has(String(r.prompt_id)))
  if (added.length) {
    items.push(t('dashboard.whatChanged.promptsAdded', { n: added.length }))
  }
  if (removed.length) {
    items.push(t('dashboard.whatChanged.promptsRemoved', { n: removed.length }))
  }

  const visibilityMoves = []
  for (const row of curPrompts) {
    const prevRow = prevById.get(String(row.prompt_id))
    if (!prevRow) continue
    const label = row.visibility_change_label
    if (!label || label === '—' || label === '0' || label === '+0' || label === '-0') continue
    const snippet = (row.prompt_text || '').trim().slice(0, 72)
    visibilityMoves.push(
      t('dashboard.whatChanged.promptVisibility', {
        label,
        prompt: snippet ? `«${snippet}${row.prompt_text.length > 72 ? '…' : ''}»` : '',
      }),
    )
  }
  if (visibilityMoves.length) {
    items.push(t('dashboard.whatChanged.promptVisibilityIntro'))
    items.push(...visibilityMoves.slice(0, 6))
    if (visibilityMoves.length > 6) {
      items.push(t('dashboard.whatChanged.promptVisibilityMore', { n: visibilityMoves.length - 6 }))
    }
  }

  const curSummary = currentPanel?.summary
  const prevSummary = prevPanel?.summary
  if (curSummary && prevSummary) {
    const curPm = curSummary.prompts_with_mention
    const prevPm = prevSummary.prompts_with_mention
    const curTotal = curSummary.total_prompts
    const prevTotal = prevSummary.total_prompts
    if (
      curPm != null &&
      prevPm != null &&
      curTotal != null &&
      prevTotal != null &&
      (curPm !== prevPm || curTotal !== prevTotal)
    ) {
      items.push(
        t('dashboard.whatChanged.promptMentions', {
          prev: `${prevPm}/${prevTotal}`,
          now: `${curPm}/${curTotal}`,
        }),
      )
    }
    const curPos = curSummary.avg_position
    const prevPos = prevSummary.avg_position
    if (curPos != null && prevPos != null && Math.round(curPos) !== Math.round(prevPos)) {
      items.push(
        t('dashboard.whatChanged.avgPosition', {
          prev: `#${Math.round(prevPos)}`,
          now: `#${Math.round(curPos)}`,
        }),
      )
    }
  }

  if (!items.length) {
    items.push(t('dashboard.whatChanged.noDiff'))
  }

  return { hasPrevious: true, prevDateLabel, items }
}

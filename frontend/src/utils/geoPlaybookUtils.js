export function computeFortnightProgressLive(fortnight, doneMap = {}) {
  let total = 0
  let done = 0
  const sections = Array.isArray(fortnight?.geo_sections) ? fortnight.geo_sections : []
  for (const section of sections) {
    const items = Array.isArray(section?.items) ? section.items : []
    const categoryKey = section.key
    for (const item of items) {
      total += 1
      const id = item?.id
      if (Object.prototype.hasOwnProperty.call(doneMap || {}, id)) {
        if (doneMap[id]) done += 1
        continue
      }
      const st = String(item?.status || 'unknown').toLowerCase()
      const effective = categoryKey === 'custom_mentions' && st !== 'pass' ? 'fail' : st
      if (effective === 'pass') done += 1
    }
  }
  const content = fortnight?.content_integrated || {}
  for (const ch of ['reddit', 'youtube', 'linkedin', 'gmb', 'social_media']) {
    for (const item of content[ch] || []) {
      const id = item?.playbook_task_id
      if (!id) continue
      total += 1
      if (Object.prototype.hasOwnProperty.call(doneMap || {}, id) ? doneMap[id] : false) done += 1
    }
  }
  for (const extra of content.extras || []) {
    if (!extra?.id) continue
    total += 1
    if (Object.prototype.hasOwnProperty.call(doneMap || {}, extra.id) ? doneMap[extra.id] : false) done += 1
  }
  return { done, total, pending: Math.max(0, total - done) }
}

export function computeMonthProgressLive(month, doneMap = {}, { excludeBlurred = false } = {}) {
  let done = 0
  let total = 0
  for (const fn of month?.fortnights || []) {
    if (excludeBlurred && fn?.blurred) continue
    const p = computeFortnightProgressLive(fn, doneMap)
    done += p.done
    total += p.total
  }
  return { done, total, pending: Math.max(0, total - done) }
}

export const CRECE_PLAYBOOK_SCAN_UPDATED_KEY = 'crece.playbookScanUpdated'

export function markPlaybookScanUpdated() {
  try {
    sessionStorage.setItem(CRECE_PLAYBOOK_SCAN_UPDATED_KEY, String(Date.now()))
  } catch {
    /* ignore */
  }
}

export function consumePlaybookScanUpdated() {
  try {
    const v = sessionStorage.getItem(CRECE_PLAYBOOK_SCAN_UPDATED_KEY)
    if (v) sessionStorage.removeItem(CRECE_PLAYBOOK_SCAN_UPDATED_KEY)
    return Boolean(v)
  } catch {
    return false
  }
}

export function resolveLearnForGeoCategory(categoryKey, learnByTaskType) {
  const map = learnByTaskType && typeof learnByTaskType === 'object' ? learnByTaskType : {}
  const key = String(categoryKey || '').toLowerCase() === 'technical' ? 'technical' : 'mention'
  return map[key] || null
}

export function resolveLearnForContentItem(item, type, learnByTaskType) {
  if (item?.learn && typeof item.learn === 'object') return item.learn
  const map = learnByTaskType && typeof learnByTaskType === 'object' ? learnByTaskType : {}
  const slot = String(item?.playbook_slot || '').toLowerCase()
  if (slot.includes('reddit')) return map.reddit_comment || map.reddit_thread || null
  if (slot.includes('thread')) return map.reddit_thread || null
  if (type === 'youtube' || slot === 'youtube') return map.youtube || null
  if (type === 'linkedin' || slot === 'linkedin_article') return map.linkedin_article || null
  if (type === 'gmb' || slot === 'gmb_post') return map.gmb_post || null
  if (type === 'social_media' || slot === 'social_carousel') return map.social_carousel || null
  return null
}

export function resolveLearnForExtra(extra, learnByTaskType) {
  if (extra?.learn && typeof extra.learn === 'object') return extra.learn
  const map = learnByTaskType && typeof learnByTaskType === 'object' ? learnByTaskType : {}
  const tt = String(extra?.task_type || extra?.source?.template_key || '').toLowerCase()
  if (tt.includes('linkedin')) return map.linkedin_article || null
  return null
}

export function findFortnightById(months, fortnightId) {
  const fid = String(fortnightId || '')
  if (!fid) return null
  for (const month of months || []) {
    for (const fn of month?.fortnights || []) {
      if (String(fn?.fortnight_id || '') === fid) {
        return { fortnight: fn, month }
      }
    }
  }
  return null
}

export function orderedFortnights(months) {
  const out = []
  for (const month of months || []) {
    for (const fn of month?.fortnights || []) {
      out.push({ fortnight: fn, month })
    }
  }
  return out
}

export function completedFortnightsBefore(months, activeFortnightId, doneMap) {
  const ordered = orderedFortnights(months)
  const activeIdx = ordered.findIndex((r) => String(r.fortnight?.fortnight_id || '') === String(activeFortnightId || ''))
  if (activeIdx <= 0) return []
  return ordered.slice(0, activeIdx).filter(({ fortnight }) => {
    if (fortnight?.locked || fortnight?.blurred) return false
    const p = computeFortnightProgressLive(fortnight, doneMap)
    return p.total > 0 && p.done >= p.total
  })
}

export function playbookTaskAnchorId(taskId) {
  const safe = String(taskId || '').replace(/[^a-zA-Z0-9_-]/g, '_')
  return `playbook-task-${safe}`
}

/** Compartido entre panel embebido y página Accionables GEO */

export const ALL_DISPLAY_STATUSES = ['fail', 'warn', 'pass', 'unknown']
export const FILTER_CHIP_STATUSES = ['fail', 'warn', 'pass']

export function countByStatus(checks) {
  const m = { pass: 0, warn: 0, fail: 0, unknown: 0 }
  for (const c of checks) {
    if (m[c.status] != null) m[c.status] += 1
  }
  return m
}

export function sortChecks(arr) {
  const pr = { fail: 0, warn: 1, unknown: 2, pass: 3 }
  return [...arr].sort((a, b) => {
    const dr = (Number(b.relevance) || 0) - (Number(a.relevance) || 0)
    if (dr !== 0) return dr
    return (pr[a.status] ?? 4) - (pr[b.status] ?? 4)
  })
}

export function bucketByRelevance(checks) {
  const high = []
  const mid = []
  const low = []
  for (const c of checks) {
    const r = Number(c.relevance)
    const rel = Number.isFinite(r) ? r : 0
    if (rel >= 90) high.push(c)
    else if (rel >= 70) mid.push(c)
    else low.push(c)
  }
  return {
    high: sortChecks(high),
    mid: sortChecks(mid),
    low: sortChecks(low),
  }
}

export function statusStyles(status) {
  switch (status) {
    case 'pass':
      return 'bg-emerald-50 text-emerald-900 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-100 dark:border-emerald-500/35'
    case 'warn':
      return 'bg-amber-50 text-amber-900 border-amber-200 dark:bg-amber-950/40 dark:text-amber-100 dark:border-amber-500/35'
    case 'fail':
      return 'bg-red-50 text-red-800 border-red-200 dark:bg-red-950/35 dark:text-red-100 dark:border-red-500/30'
    case 'unknown':
    default:
      return 'bg-gray-100 text-gray-700 border-gray-200 dark:bg-zinc-800 dark:text-zinc-300 dark:border-white/10'
  }
}

export const GEO_CATEGORY_ORDER = ['technical', 'content', 'off_page', 'other']

export function normalizeGeoCategory(category) {
  const c = String(category || '').trim().toLowerCase()
  if (c === 'technical' || c === 'content' || c === 'off_page') return c
  return 'other'
}

export function groupChecksByCategory(checks) {
  const groups = {
    technical: [],
    content: [],
    off_page: [],
    other: [],
  }
  for (const check of checks || []) {
    groups[normalizeGeoCategory(check?.category)].push(check)
  }
  for (const key of Object.keys(groups)) {
    groups[key] = sortChecks(groups[key])
  }
  return groups
}

export function categoryStatusCounts(checks) {
  const base = { pass: 0, warn: 0, fail: 0, unknown: 0, total: 0 }
  for (const c of checks || []) {
    const st = String(c?.status || '').toLowerCase()
    if (base[st] != null) base[st] += 1
    base.total += 1
  }
  return base
}

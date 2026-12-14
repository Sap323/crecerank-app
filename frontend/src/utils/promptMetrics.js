export const PROVIDER_ORDER = {
  chatgpt: 0,
  aioverview: 1,
  google: 1,
  gemini: 2,
  perplexity: 3,
  bingaimode: 4,
  copilot: 5,
  aimode: 6,
  claude: 7,
}

export function sortedProviderEntries(byProvider) {
  return [...Object.entries(byProvider || {})].sort(
    (a, b) => (PROVIDER_ORDER[a[0]] ?? 99) - (PROVIDER_ORDER[b[0]] ?? 99),
  )
}

export function computeProviderRunStats(runs) {
  const list = runs || []
  const total = list.length
  let mentioned = 0
  const positions = []
  for (const run of list) {
    const hasContent = Boolean((run.response_text || '').trim())
    const m = hasContent && run.brand_mentioned === true
    if (m) {
      mentioned++
      if (run.position != null && !Number.isNaN(Number(run.position))) positions.push(Number(run.position))
    }
  }
  const pct = total ? Math.round((100 * mentioned) / total) : null
  const avgPos =
    positions.length > 0 ? positions.reduce((a, b) => a + b, 0) / positions.length : null
  return { mentioned, total, pct, avgPos }
}

export function computePromptAggregateStats(byProvider) {
  let totalRuns = 0
  let mentionedRuns = 0
  const positions = []
  for (const runs of Object.values(byProvider || {})) {
    for (const run of runs || []) {
      const hasContent = Boolean((run.response_text || '').trim())
      totalRuns++
      const m = hasContent && run.brand_mentioned === true
      if (m) {
        mentionedRuns++
        if (run.position != null && !Number.isNaN(Number(run.position))) positions.push(Number(run.position))
      }
    }
  }
  const pct = totalRuns ? Math.round((100 * mentionedRuns) / totalRuns) : null
  const avgPos =
    positions.length > 0 ? positions.reduce((a, b) => a + b, 0) / positions.length : null
  return { totalRuns, mentionedRuns, pct, avgPos }
}

export function formatPctDisplay(p) {
  if (p == null || Number.isNaN(p)) return '—'
  return `${Math.round(p)}%`
}

export function formatAvgPosDisplay(n) {
  if (n == null || Number.isNaN(n)) return '—'
  const r = Math.round(n * 10) / 10
  return r % 1 === 0 ? `#${Math.round(r)}` : `#${r.toFixed(1)}`
}

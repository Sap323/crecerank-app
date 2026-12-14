import { analysisProviderCacheKey } from './analysisProviderCacheKey.js'
import { clampViewProvidersToScan } from './analysisViewProvidersStorage.js'

function visibilityFromByProvider(summary, providerList) {
  const bp = summary?.by_provider
  if (!bp || typeof bp !== 'object') return null
  let mentioned = 0
  let total = 0
  for (const p of providerList) {
    const row = bp[p]
    if (!row || typeof row !== 'object') continue
    mentioned += Number(row.mentioned) || 0
    total += Number(row.total) || 0
  }
  if (total <= 0) return null
  return Math.round((1000 * mentioned) / total) / 10
}

function cellBestPosition(cell) {
  if (!cell || typeof cell !== 'object') return null
  const pos = cell.position
  if (pos == null || pos === '' || pos === '-') return null
  if (typeof pos === 'number') return pos
  const s = String(pos).trim()
  const n = s.startsWith('#') ? s.slice(1) : s
  const v = Number(n)
  return Number.isFinite(v) ? v : null
}

function visibilityFromCells(cells, providerList) {
  let mentioned = 0
  let total = 0
  const positions = []
  for (const p of providerList) {
    const c = cells?.[p]
    if (!c) continue
    mentioned += Number(c.mentioned_count) || 0
    total += Number(c.total) || 0
    const pos = cellBestPosition(c)
    if (pos != null) positions.push(pos)
  }
  const visibilityPct = total > 0 ? Math.round((1000 * mentioned) / total) / 10 : null
  const avgPosition =
    positions.length > 0
      ? Math.round((positions.reduce((a, b) => a + b, 0) / positions.length) * 10) / 10
      : null
  return { visibilityPct, avgPosition }
}

export function byProviderFromVisiblePromptRows(rows, providerList) {
  const prov = Array.isArray(providerList) ? providerList.filter(Boolean) : []
  const byProvider = {}
  for (const p of prov) {
    byProvider[p] = { mentioned: 0, total: 0 }
  }
  for (const row of rows || []) {
    if (!row || typeof row !== 'object' || row.deleted) continue
    const cells = row.cells && typeof row.cells === 'object' ? row.cells : {}
    for (const p of prov) {
      const cell = cells[p]
      if (!cell || typeof cell !== 'object') continue
      byProvider[p].mentioned += Number(cell.mentioned_count) || 0
      byProvider[p].total += Number(cell.total) || 0
    }
  }
  return byProvider
}

function filterSummaryByProviders(summary, providerList) {
  if (!summary || typeof summary !== 'object') return summary
  const bp = summary.by_provider
  if (!bp || typeof bp !== 'object') return summary
  const byProviderOut = {}
  let totalMentioned = 0
  let totalQueries = 0
  for (const p of providerList) {
    const row = bp[p] || { mentioned: 0, total: 0 }
    byProviderOut[p] = { ...row }
    totalMentioned += Number(row.mentioned) || 0
    totalQueries += Number(row.total) || 0
  }
  const totalPrompts = Number(summary.total_prompts) || 0
  let promptsWithMention = summary.prompts_with_mention
  if (totalPrompts > 0 && totalQueries > 0) {
    const ratio = totalMentioned / totalQueries
    promptsWithMention = Math.max(0, Math.min(totalPrompts, Math.round(ratio * totalPrompts)))
  }
  return {
    ...summary,
    by_provider: byProviderOut,
    mentions_count: totalMentioned,
    total_queries: totalQueries,
    prompts_with_mention: promptsWithMention,
  }
}

/**
 * Filtra un payload de panel ya cargado (vista completa) para reflejar al instante
 * la selección de LLMs mientras llega la respuesta del servidor.
 */
export function filterPanelForViewProviders(panel, viewProviders, scanProviders) {
  if (!panel || typeof panel !== 'object') return panel
  const scanList = Array.isArray(scanProviders) ? scanProviders.filter(Boolean) : []
  const active = clampViewProvidersToScan(viewProviders, scanList)
  if (active.length === 0 || active.length >= scanList.length) return panel

  const derivedByProvider = byProviderFromVisiblePromptRows(panel.results_by_prompt, active)
  const derivedHasTotals = Object.values(derivedByProvider).some((row) => Number(row?.total) > 0)
  const summary = derivedHasTotals
    ? {
        ...filterSummaryByProviders(panel.summary, active),
        by_provider: derivedByProvider,
        mentions_count: Object.values(derivedByProvider).reduce((n, row) => n + (Number(row?.mentioned) || 0), 0),
        total_queries: Object.values(derivedByProvider).reduce((n, row) => n + (Number(row?.total) || 0), 0),
      }
    : filterSummaryByProviders(panel.summary, active)
  const visibilityPct = derivedHasTotals
    ? visibilityFromByProvider(summary, active)
    : visibilityFromByProvider(panel.summary, active)

  const resultsByPrompt = (panel.results_by_prompt || []).map((row) => {
    if (!row || typeof row !== 'object') return row
    const cellsIn = row.cells && typeof row.cells === 'object' ? row.cells : {}
    const cells = {}
    for (const p of active) {
      if (cellsIn[p]) cells[p] = { ...cellsIn[p] }
    }
    const { visibilityPct: rowPct, avgPosition } = visibilityFromCells(cells, active)
    return {
      ...row,
      cells,
      visibility_pct: rowPct,
      avg_position: avgPosition,
    }
  })

  const positions = resultsByPrompt
    .map((r) => r?.avg_position)
    .filter((v) => v != null && Number.isFinite(Number(v)))
    .map(Number)
  const avgPosition =
    positions.length > 0
      ? Math.round((positions.reduce((a, b) => a + b, 0) / positions.length) * 10) / 10
      : summary?.avg_position

  return {
    ...panel,
    providers: active,
    analysis_providers_active: active,
    analysis_provider_active: active.length === 1 ? active[0] : null,
    visibility_pct: visibilityPct ?? panel.visibility_pct,
    visibility_pct_scan: visibilityPct ?? panel.visibility_pct_scan,
    summary: { ...summary, avg_position: avgPosition },
    results_by_prompt: resultsByPrompt,
  }
}

export function panelMatchesViewCacheKey(panel, viewProviders) {
  if (!panel) return false
  const active = panel.analysis_providers_active
  if (!Array.isArray(active) || active.length === 0) {
    return !viewProviders?.length
  }
  return analysisProviderCacheKey(active) === analysisProviderCacheKey(viewProviders)
}

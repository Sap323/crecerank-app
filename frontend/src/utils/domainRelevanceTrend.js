export function metricValue(row, metric) {
  if (!row) return 0
  if (metric === 'urls') return Number(row.url_count) || 0
  if (metric === 'citations') return Number(row.citations) || 0
  return Number(row.domain_relevance_pct) || 0
}

/** Compara el primer análisis (más viejo) con el último de la ventana. */
export function domainMetricTrend(scans, domain, metric) {
  if (!Array.isArray(scans) || scans.length < 2) return 'flat'
  const first = metricValue(scans[0]?.domains?.[domain], metric)
  const last = metricValue(scans[scans.length - 1]?.domains?.[domain], metric)
  if (last > first) return 'up'
  if (last < first) return 'down'
  return 'flat'
}

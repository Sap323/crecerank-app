/** CSV de fuentes citadas (página Fuentes). Una fila por URL, con su dominio. */

import { csvCell } from './promptSummaryCsv.js'
import { domainKeyFromUrl } from './mergeSourcesByUrl.js'

function urlCitationCount(source) {
  const meta = source?.relevance_meta
  const n = meta?.citations_url_scan ?? meta?.citations_url
  if (n != null && !Number.isNaN(Number(n))) return Math.max(0, Number(n))
  return 1
}

function categoryText(cat, t) {
  if (!cat) return ''
  const key = `fuentes.category.${String(cat).toLowerCase()}`
  const translated = t(key)
  return translated !== key ? translated : String(cat)
}

function mentionLabel(mentions, t) {
  if (mentions === true) return t('common.yes')
  if (mentions === false) return t('common.no')
  return t('fuentes.mentionsUnverified')
}

export function sourcesExportFilename(scanId, date = new Date()) {
  const stamp = date.toISOString().slice(0, 10)
  const id = String(scanId || 'analisis').replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 8) || 'analisis'
  return `fuentes-${id}-${stamp}.csv`
}

export function buildSourcesCsv(sources, { t }) {
  const headers = [
    t('fuentes.colDomain'),
    t('fuentes.colUrl'),
    t('fuentes.colSource'),
    t('fuentes.colType'),
    t('fuentes.colRelevance'),
    t('fuentes.colCitations'),
    t('fuentes.colYourBrand'),
    t('fuentes.colDate'),
  ]
  const rows = (sources || []).map((source) => {
    const relevance = Number(source?.relevance_score)
    const relevanceLabel =
      source?.relevance_score == null || Number.isNaN(relevance) ? '' : `${Math.round(relevance)}%`
    return [
      domainKeyFromUrl(source?.url),
      source?.url || '',
      (source?.label || '').trim(),
      categoryText(source?.url_category, t),
      relevanceLabel,
      String(urlCitationCount(source)),
      mentionLabel(source?.mentions_brand, t),
      source?.published_at ? String(source.published_at) : '',
    ]
  })
  return `\uFEFF${[headers, ...rows].map((row) => row.map(csvCell).join(';')).join('\r\n')}`
}

export function downloadSourcesCsv(sources, { t, scanId } = {}) {
  const csv = buildSourcesCsv(sources, { t })
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = sourcesExportFilename(scanId)
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

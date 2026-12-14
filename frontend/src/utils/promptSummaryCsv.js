/** CSV helpers for the prompt-summary export (dashboard + /prompts). */

export function csvCell(value) {
  let text = value == null ? '' : String(value)
  if (/^[=+\-@]/.test(text)) text = `'${text}`
  return `"${text.replace(/"/g, '""')}"`
}

export function visiblePromptSummaryRows(rows) {
  return (rows || []).filter((row) => !row?.deleted && !row?._appending)
}

export function sortPromptSummaryRows(rows) {
  return [...visiblePromptSummaryRows(rows)].sort((a, b) => {
    const visibilityDifference = (Number(b?.visibility_pct) || 0) - (Number(a?.visibility_pct) || 0)
    if (visibilityDifference) return visibilityDifference
    return String(a?.prompt_text || '').localeCompare(String(b?.prompt_text || ''))
  })
}

function promptHasBrandMention(row) {
  return Object.values(row?.cells || {}).some((cell) => Number(cell?.mentioned_count) > 0)
}

export function buildPromptSummaryCsv(rows, { t, localeTag }) {
  const sortedRows = sortPromptSummaryRows(rows)
  const headers = [
    t('dashboard.promptSummary.prompt'),
    t('dashboard.promptSummary.visibility'),
    t('dashboard.promptSummary.position'),
    t('dashboard.promptSummary.mentions'),
  ]
  const csvRows = sortedRows.map((row) => {
    const position = Number(row?.avg_position)
    const positionLabel =
      row?.avg_position == null || Number.isNaN(position)
        ? ''
        : `#${position.toLocaleString(localeTag, { maximumFractionDigits: 1 })}`
    return [
      row?.prompt_text || '',
      row?.visibility_pct != null ? `${Math.round(Number(row.visibility_pct))}%` : '',
      positionLabel,
      promptHasBrandMention(row) ? t('common.yes') : t('common.no'),
    ]
  })
  return `\uFEFF${[headers, ...csvRows].map((row) => row.map(csvCell).join(';')).join('\r\n')}`
}

export function downloadPromptSummaryCsv(rows, { t, localeTag }) {
  const csv = buildPromptSummaryCsv(rows, { t, localeTag })
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `prompt-summary-${new Date().toISOString().slice(0, 10)}.csv`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

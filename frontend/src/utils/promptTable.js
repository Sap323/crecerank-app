/** Caracteres en vista previa de la tabla (listado /prompts). */
export const PREVIEW_LEN_TABLE = 240

import { variationHighlightRegexSource } from './brandLiteralMatch.js'

function escapeHtml(s) {
  if (!s) return ''
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

export function highlightMentions(text, variations) {
  if (!text || !variations?.length) return escapeHtml(text)
  let out = escapeHtml(text)
  const sorted = [...variations].filter(Boolean).sort((a, b) => b.length - a.length)
  for (const v of sorted) {
    const src = variationHighlightRegexSource(v)
    if (!src) continue
    const re = new RegExp(src, 'gi')
    out = out.replace(
      re,
      '<mark class="bg-crece-mint-soft text-crece-ink rounded px-0.5">$1</mark>',
    )
  }
  return out
}

export function plainPreview(text, max = PREVIEW_LEN_TABLE) {
  const t = (text || '').replace(/\s+/g, ' ').trim()
  if (!t) return '—'
  return t.length <= max ? t : `${t.slice(0, max)}…`
}

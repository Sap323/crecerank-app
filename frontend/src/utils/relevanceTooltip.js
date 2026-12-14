/**
 * Relevancia en vista por dominio: citas del dominio ÷ citas del dominio más citado × 100.
 * Por URL bajo un dominio: citas a esa página ÷ citas del dominio × 100.
 * Por prompt: citas al dominio en esa respuesta ÷ total citas del prompt.
 */

export const RELEVANCE_GLOBAL_EXPLAINER =
  'Por dominio: (citas a ese dominio ÷ citas del dominio más citado en el análisis) × 100. ' +
  'El dominio líder muestra 100%. Por URL dentro del dominio: (citas a esa página ÷ citas del dominio) × 100.'

export const RELEVANCE_PROMPT_EXPLAINER =
  'En esta respuesta: (citas al dominio de esta URL ÷ total de citas en el prompt) × 100. ' +
  'Cada ítem en la lista de fuentes del modelo cuenta como una cita.'

/** Tooltip fila Fuentes / dashboard (relevancia global por URL o dominio). */
export function formatGlobalRelevanceTooltip(meta) {
  if (!meta || typeof meta !== 'object') return RELEVANCE_GLOBAL_EXPLAINER
  const urlC = meta.citations_url
  const domC = meta.citations_domain_scan
  const tot = meta.citations_total_scan
  const domRel = meta.domain_relevance_pct
  const domPct = meta.domain_citation_pct
  const pageInDom = meta.page_relevance_within_domain_pct
  if (tot != null && tot > 0) {
    const parts = []
    if (urlC != null) parts.push(`${urlC} cita(s) a esta página`)
    if (domC != null) {
      let domPart = `${domC} cita(s) al dominio`
      if (domRel != null) domPart += ` (${domRel}% vs. el dominio líder)`
      else if (domPct != null) domPart += ` (${domPct}% del análisis)`
      parts.push(domPart)
    }
    if (pageInDom != null && urlC != null) parts.push(`${pageInDom}% de las citas de este dominio en esta URL`)
    parts.push(`${tot} citas en total en el scan`)
    return `${RELEVANCE_GLOBAL_EXPLAINER} Aquí: ${parts.join('; ')}.`
  }
  return RELEVANCE_GLOBAL_EXPLAINER
}

/** Tooltip detalle por prompt (by_prompt.sources). */
export function formatPromptRelevanceTooltip(meta) {
  if (!meta || typeof meta !== 'object') return RELEVANCE_PROMPT_EXPLAINER
  const cd = meta.citations_domain
  const ct = meta.citations_total
  if (cd != null && ct != null && ct > 0) {
    const pct = Math.round((Number(cd) / Number(ct)) * 1000) / 10
    return `${RELEVANCE_PROMPT_EXPLAINER} Aquí: ${cd} cita(s) a este dominio de ${ct} en el prompt (${pct}%).`
  }
  return RELEVANCE_PROMPT_EXPLAINER
}

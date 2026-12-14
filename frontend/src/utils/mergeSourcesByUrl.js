/**
 * Clave estable por URL (host + path) para no listar la misma página dos veces.
 * Usado en Fuentes, dashboard "Fuentes más relevantes" y detalle por prompt.
 */
export function urlDedupeKey(s) {
  const raw = (s?.url || '').trim()
  if (!raw) return (s?.stable_key && String(s.stable_key)) || ''
  try {
    const u = new URL(raw.startsWith('http') ? raw : `https://${raw}`)
    const host = u.hostname.replace(/^www\./i, '').toLowerCase()
    const path = u.pathname.replace(/\/$/, '') || '/'
    return `${host}${path}`
  } catch {
    return raw.toLowerCase()
  }
}

/** Sí gana. No gana sobre «sin verificar». null solo si ninguna lectura decidió. */
export function mergeMentionsBrand(a, b) {
  if (a === true || b === true) return true
  if (a === false || b === false) return false
  return null
}

/** Host sin www, minúsculas (alineado al backend `_host`). */
export function domainKeyFromUrl(url) {
  const raw = (url || '').trim()
  if (!raw) return ''
  try {
    const u = new URL(raw.startsWith('http') ? raw : `https://${raw}`)
    let h = (u.hostname || '').toLowerCase()
    if (h.startsWith('www.')) h = h.slice(4)
    return h
  } catch {
    return ''
  }
}

/**
 * Combina filas de fuente que apuntan a la misma URL: max relevancia, merge de tipo/marca.
 */
export function mergeSourcesByUrl(sources) {
  const map = new Map()
  for (const s of sources || []) {
    const key = urlDedupeKey(s)
    if (!key) continue
    const prev = map.get(key)
    if (!prev) {
      map.set(key, { ...s })
      continue
    }
    const pc = String(prev.url_category || '').toLowerCase()
    const sc = String(s.url_category || '').toLowerCase()
    const urlCategory =
      pc === 'own_brand' || sc === 'own_brand'
        ? 'own_brand'
        : s.url_category || prev.url_category
    const prevScore = Number(prev.relevance_score) || 0
    const scScore = Number(s.relevance_score) || 0
    const relevance_meta = scScore >= prevScore ? s.relevance_meta : prev.relevance_meta
    map.set(key, {
      ...prev,
      relevance_score: Math.max(prevScore, scScore),
      relevance_meta: relevance_meta ?? prev.relevance_meta ?? s.relevance_meta,
      mentions_brand: mergeMentionsBrand(prev.mentions_brand, s.mentions_brand),
      url_category: urlCategory,
      description:
        (prev.description || '').length >= (s.description || '').length ? prev.description : s.description,
      label: (prev.label || '').trim() || (s.label || '').trim(),
      published_at: prev.published_at || s.published_at || null,
    })
  }
  return Array.from(map.values())
}

/**
 * Tras merge por URL: orden por relevancia y hasta `limit` filas con dominio distinto (dashboard).
 */
/** Citas reales al dominio en el scan (backend `citations_domain_scan`). */
export function domainCitationCountFromSource(s) {
  const n = s?.relevance_meta?.citations_domain_scan
  if (n != null && !Number.isNaN(Number(n))) return Math.max(0, Number(n))
  return 1
}

/** Relevancia de dominio: % respecto al dominio más citado (backend `domain_relevance_pct`). */
export function domainRelevanceFromSource(s) {
  const rel = s?.relevance_meta?.domain_relevance_pct
  if (rel != null && !Number.isNaN(Number(rel))) return Number(rel)
  const share = s?.relevance_meta?.domain_citation_pct
  if (share != null && !Number.isNaN(Number(share))) return Number(share)
  return Number(s?.relevance_score) || 0
}

/** Prioridad de categoría al fusionar varias URLs del mismo dominio (alineado a mergeSourcesByUrl). */
function mergeUrlCategory(catA, catB) {
  const a = String(catA || 'other').toLowerCase()
  const b = String(catB || 'other').toLowerCase()
  if (a === 'own_brand' || b === 'own_brand') return 'own_brand'
  return b || a || 'other'
}

/**
 * Agrupa filas ya deduplicadas por URL (`mergeSourcesByUrl`) bajo el mismo dominio (host sin www).
 * `citation_count`: cantidad de URLs/páginas distintas citadas bajo ese dominio.
 * `urls`: lista ordenada por relevancia (desc.) para el desplegable.
 */
export function mergeSourcesByDomain(mergedByUrlList) {
  const list = mergedByUrlList || []
  const map = new Map()
  for (const s of list) {
    const dk = domainKeyFromUrl(s.url)
    const key = dk || `__nohost__${urlDedupeKey(s)}`
    const prev = map.get(key)
    if (!prev) {
      map.set(key, {
        domain: dk || null,
        urls: [s],
        citation_count: domainCitationCountFromSource(s),
        relevance_score: domainRelevanceFromSource(s),
        relevance_meta: s.relevance_meta,
        mentions_brand: s.mentions_brand === true ? true : s.mentions_brand === false ? false : null,
        url_category: String(s.url_category || 'other').toLowerCase(),
        url: s.url,
        label: s.label,
        description: s.description,
      })
      continue
    }
    prev.urls.push(s)
    const citeN = domainCitationCountFromSource(s)
    prev.citation_count = Math.max(prev.citation_count, citeN)
    const sc = domainRelevanceFromSource(s)
    const pr = domainRelevanceFromSource(prev)
    if (sc >= pr) {
      prev.relevance_score = sc
      prev.relevance_meta = s.relevance_meta
      prev.url = s.url
      prev.label = ((s.label || '').trim() || (prev.label || '').trim()) || prev.label
    }
    prev.mentions_brand = mergeMentionsBrand(prev.mentions_brand, s.mentions_brand)
    prev.url_category = mergeUrlCategory(prev.url_category, s.url_category)
    const dl = (s.description || '').length
    const pl = (prev.description || '').length
    if (dl > pl) prev.description = s.description
  }
  for (const g of map.values()) {
    g.urls.sort((a, b) => (Number(b.relevance_score) || 0) - (Number(a.relevance_score) || 0))
  }
  return Array.from(map.values())
}

/**
 * Conteos por `url_category` sobre la lista deduplicada por URL (una fila = una “cita” de página).
 */
export function countSourcesByUrlCategory(mergedByUrlList) {
  const counts = {}
  let total = 0
  for (const s of mergedByUrlList || []) {
    const c = String(s.url_category || 'other').toLowerCase()
    counts[c] = (counts[c] || 0) + 1
    total += 1
  }
  return { counts, total }
}

/**
 * @param {object} [options]
 * @param {string[]} [options.excludeUrlCategories] Lowercase keys: corporate, own_brand, ugc, reference, other
 */
export function topSourcesByRelevanceUniqueDomains(sources, limit = 5, options = {}) {
  const exclude = new Set(
    (options.excludeUrlCategories || []).map((c) => String(c || '').toLowerCase()).filter(Boolean),
  )
  const list = mergeSourcesByUrl(sources || []).filter((s) => {
    if (!exclude.size) return true
    const cat = String(s.url_category || 'other').toLowerCase()
    return !exclude.has(cat)
  })
  list.sort((a, b) => {
    const ra = domainRelevanceFromSource(a)
    const rb = domainRelevanceFromSource(b)
    if (rb !== ra) return rb - ra
    const ca = domainCitationCountFromSource(a)
    const cb = domainCitationCountFromSource(b)
    if (cb !== ca) return cb - ca
    return String(a.url || '').localeCompare(String(b.url || ''))
  })
  const seen = new Set()
  const out = []
  for (const s of list) {
    const dk = domainKeyFromUrl(s.url)
    if (dk) {
      if (seen.has(dk)) continue
      seen.add(dk)
    } else {
      if (seen.has('__no_url')) continue
      seen.add('__no_url')
    }
    out.push(s)
    if (out.length >= limit) break
  }
  return out
}

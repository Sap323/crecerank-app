/**
 * Alineado con app/dashboard/analytics.py (_text_for_brand_literal_scan,
 * _variation_matches_in_normalized_text, _variation_phrase_for_match).
 */

function escapeRe(s) {
  return String(s || '').replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function detachInlineCitationMarkers(s) {
  return String(s || '')
    .replace(/([.!?…])(\+\d{1,4})/gu, '$1 $2')
    .replace(/(\+\d{1,4})(?=[A-Za-zÀ-ÿ])/gu, '$1 ')
}

function stripDiacritics(s) {
  return String(s || '')
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
}

export function normalizeForBrandMatchUi(s) {
  return stripDiacritics(
    detachInlineCitationMarkers(String(s || ''))
      .normalize('NFKC')
      .toLowerCase()
      .replace(/[\u00a0\u1680\u2000-\u200b\u202f\u205f\u3000]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim(),
  )
}

/** Letras que deben contar igual con o sin tilde al resaltar en el texto original. */
const ACCENT_BY_BASE = {
  a: 'aAáÁàÀäÄâÂãÃåÅ',
  e: 'eEéÉèÈëËêÊ',
  i: 'iIíÍìÌïÏîÎ',
  o: 'oOóÓòÒöÖôÔõÕ',
  u: 'uUúÚùÙüÜûÛ',
  n: 'nNñÑ',
  c: 'cCçÇ',
  y: 'yYýÝÿŸ',
}

const WORD_EDGE = 'A-Za-z0-9ÁÉÍÓÚÜÑáéíóúüñÀÈÌÒÙàèìòùÄËÏÖäëïöÂÊÎÔâêîôÃÕãõÅåÇçÝýŸÿ'

function accentFlexibleToken(foldedLower) {
  let out = ''
  for (const ch of foldedLower) {
    const fold = ACCENT_BY_BASE[ch]
    if (fold) out += `[${fold}]`
    else if (/[a-z]/.test(ch)) out += `[${ch}${ch.toUpperCase()}]`
    else if (/[0-9]/.test(ch)) out += ch
    else out += escapeRe(ch)
  }
  return out
}

/** Quita URLs/embeds antes de buscar marca (igual que el backend). */
export function stripUrlsAndEmbeddedAssetsForBrandMatch(raw) {
  let t = String(raw || '')
  t = t.replace(/!\[[^\]]*]\([^)]*\)/gi, ' ')
  t = t.replace(/\[[^\]]*]\([^)]+\)/g, ' ')
  t = t.replace(/https?:\/\/[^\s\])>'"]+/gi, ' ')
  t = t.replace(/\bwww\.[^\s\])>'"]+/gi, ' ')
  t = t.replace(/\bdata:\S+/gi, ' ')
  t = t.replace(
    /\b[a-z0-9][a-z0-9.-]{0,251}\.(?:com|net|org|io|law|gov|edu|co|uk|uy|ai|app|info|biz)(?:\/[^\s\])>'"]*)?\b/gi,
    ' ',
  )
  t = t.replace(/\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b/gi, ' ')
  t = t.replace(/[A-Za-z0-9+/]{140,}={0,2}/g, ' ')
  return t
}

export function textForBrandLiteralScanUi(raw) {
  return normalizeForBrandMatchUi(stripUrlsAndEmbeddedAssetsForBrandMatch(raw))
}

const HOST_TLD =
  'com|net|org|io|law|gov|edu|co|uk|uy|ai|app|info|biz|ar|br|mx|cl|pe|es|de|fr'

function normalizeHostForBrandMatch(host) {
  let h = String(host || '')
    .trim()
    .toLowerCase()
  if (h.startsWith('www.')) h = h.slice(4)
  return h.split('/')[0].split(':')[0].split('?')[0]
}

/** Hosts en URLs de la respuesta (alineado con analytics._extract_hosts_from_raw_for_brand_match). */
export function extractHostsFromRawForBrandMatch(raw) {
  const hosts = new Set()
  const s = String(raw || '')
  if (!s) return hosts
  const httpRe = /https?:\/\/([^/\s\])>'"#]+)/gi
  let m
  while ((m = httpRe.exec(s)) !== null) {
    try {
      const u = new URL(m[1].includes('://') ? m[1] : `https://${m[1]}`)
      if (u.hostname) hosts.add(normalizeHostForBrandMatch(u.hostname))
    } catch {
      hosts.add(normalizeHostForBrandMatch(m[1].split('/')[0]))
    }
  }
  const wwwRe = /\bwww\.([^/\s\])>'"#]+)/gi
  while ((m = wwwRe.exec(s)) !== null) {
    hosts.add(normalizeHostForBrandMatch(m[1]))
  }
  const bareRe = new RegExp(
    `\\b([a-z0-9][a-z0-9.-]{0,251}\\.(?:${HOST_TLD}))(?:/[^\\s\\])>'"]*)?`,
    'gi',
  )
  while ((m = bareRe.exec(s)) !== null) {
    hosts.add(normalizeHostForBrandMatch(m[1]))
  }
  return hosts
}

function variationPhraseForMatch(rawVariation) {
  const s = String(rawVariation || '').trim()
  if (!s) return ''
  const parts = s.split(/\s[-–|]\s+/)
  return (parts[0] || '').trim()
}

/** Separa marca pegada a la palabra siguiente (CreceRankEn → CreceRank En). */
export function separateGluedBrandInText(text, variations) {
  let s = String(text || '')
  if (!s || !Array.isArray(variations) || variations.length === 0) return s
  const sorted = [...variations].filter(Boolean).sort((a, b) => b.length - a.length)
  for (const variation of sorted) {
    const phrase = variationPhraseForMatch(variation)
    if (phrase.length < 5) continue
    const re = new RegExp(`(${escapeRe(phrase)})(?=[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü])`, 'gi')
    s = s.replace(re, '$1 ')
  }
  return s
}

function phraseParts(sl) {
  return sl.split(' ').filter((p) => p && /[a-z0-9]/i.test(p))
}

function matchNormalizedVariationPhrase(normText, phraseNorm) {
  if (!normText || !phraseNorm) return false
  let sl = phraseNorm.replace(/\s*&\s*/g, ' ').replace(/\s+/g, ' ').trim()
  if (!sl) return false
  const parts = phraseParts(sl)
  if (!parts.length) return false
  if (parts.length === 1) {
    const t = parts[0]
    if (t.length < 2) return false
    const strict = new RegExp(`(?<![a-z0-9])${escapeRe(t)}(?![a-z0-9])`, 'i')
    if (strict.test(normText)) return true
    // Marca pegada a palabra siguiente (creceranken…) — típico en Gemini
    if (t.length >= 5) {
      const glued = new RegExp(`(?<![a-z0-9])${escapeRe(t)}(?=[a-z]{2,})`, 'i')
      if (glued.test(normText)) return true
    }
    return false
  }
  const connector = '[\\s&]+'
  return new RegExp(
    `(?<![a-z0-9])${parts.map((t) => escapeRe(t)).join(connector)}(?![a-z0-9])`,
    'i',
  ).test(normText)
}

/**
 * @param {string} rawText
 * @param {string} rawVariation
 */
export function variationMatchesForUiScan(rawText, rawVariation) {
  const phrase = variationPhraseForMatch(rawVariation)
  if (phrase.length < 2) return false
  const normText = textForBrandLiteralScanUi(rawText)
  if (!normText) return false
  return matchNormalizedVariationPhrase(normText, normalizeForBrandMatchUi(phrase))
}

/** Regex con grupo de captura para resaltar la frase que matchea. */
export function variationHighlightRegexSource(rawVariation) {
  const phrase = variationPhraseForMatch(rawVariation)
  if (phrase.length < 2) return null
  let sl = normalizeForBrandMatchUi(phrase)
  sl = sl.replace(/\s*&\s*/g, ' ').replace(/\s+/g, ' ').trim()
  if (!sl) return null
  const parts = phraseParts(sl)
  if (!parts.length) return null
  if (parts.length === 1) {
    if (parts[0].length < 2) return null
    const body = accentFlexibleToken(parts[0])
    if (parts[0].length >= 5) {
      return `(?<![${WORD_EDGE}])(${body})(?:(?![${WORD_EDGE}])|(?=[${WORD_EDGE}]{2,}))`
    }
    return `(?<![${WORD_EDGE}])(${body})(?![${WORD_EDGE}])`
  }
  const connector = '[\\s&]+'
  return `(?<![${WORD_EDGE}])(${parts.map((t) => accentFlexibleToken(t)).join(connector)})(?![${WORD_EDGE}])`
}

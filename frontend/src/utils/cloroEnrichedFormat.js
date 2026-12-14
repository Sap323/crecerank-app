function _mapExtractEntries(extracts) {
  const map = Array.isArray(extracts?.map) ? extracts.map : []
  const places = Array.isArray(extracts?.places) ? extracts.places : []
  return [...map, ...places].filter((e) => e && typeof e === 'object')
}

function _hasCloroMapExtracts(extracts) {
  return _mapExtractEntries(extracts).length > 0
}

function _normalizePlaceName(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/\s*\([^)]*\)\s*/g, ' ')
    // "P. A." / "P.A." → misma clave
    .replace(/\.\s+/g, '.')
    .replace(/\s+/g, ' ')
    .trim()
}

function _mapPlaceNames(extracts) {
  return _mapExtractEntries(extracts)
    .map((entry) => _normalizePlaceName(entry?.name))
    .filter((name) => name.length >= 3)
}

function _parseCoord(value) {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string') {
    const parsed = Number.parseFloat(value.trim())
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function _lineMatchesMapPlaceName(line, names) {
  if (!line || names.length === 0) return false
  let trimmed = line.trim()
  // Viñeta / lista: "- **Name**" o "• Name"
  trimmed = trimmed.replace(/^[-*•–·]\s+/, '')
  const boldMatch = trimmed.match(/^\*\*(.+?)(?:\*\*|$)/)
  const candidateSource = boldMatch ? boldMatch[1] : trimmed

  // No tratar prosa ("Morgan & Morgan, Burnetti… are options") como fila de mapa
  if (!boldMatch) {
    if (trimmed.length > 70) return false
    // Puntuación de oración, no puntos de "P.A." / iniciales
    if (/[.!?…]/.test(trimmed.replace(/\b[A-Z]\./g, ''))) return false
    if (/\b(?:and|or|are|is|with|that|which|y|o|son|está|están|para)\b/i.test(trimmed) && trimmed.length > 36) {
      return false
    }
  }

  const candidate = _normalizePlaceName(candidateSource.replace(/\s*[·•].*$/, ''))
  if (!candidate || candidate.length < 3) return false
  return names.some((name) => candidate === name || candidate.includes(name) || name.includes(candidate))
}

/**
 * AI Mode / ChatGPT a menudo parten firmas y negritas: **Burnetti, P.\nA.**
 */
function _repairFragmentedMapListingText(text) {
  let s = String(text || '')
  for (let pass = 0; pass < 4; pass += 1) {
    const next = s
      .replace(/\*\*([^*\n]{1,100})\n([^*\n]{1,40})\*\*/g, '**$1 $2**')
      .replace(/,\s*P\.\s*\n\s*A\./gi, ', P. A.')
      .replace(/\bP\.\s*\n\s*A\./gi, 'P. A.')
    if (next === s) break
    s = next
  }
  return s
}

function _isMapAttributionOrLegalLine(line) {
  const trimmed = line.trim()
  if (!trimmed) return true
  return (
    /^©\s*Mapbox/i.test(trimmed) ||
    /^©\s*OpenStreetMap/i.test(trimmed) ||
    /^mapbox$/i.test(trimmed) ||
    /^openstreetmap$/i.test(trimmed) ||
    /t[eé]rminos y condiciones/i.test(trimmed) ||
    /^abrir en google maps$/i.test(trimmed) ||
    /^open in google maps$/i.test(trimmed) ||
    /mapbox terms/i.test(trimmed)
  )
}

/** UI chrome del mapa (Open/Closed, Expand, gestos, links vacíos a Mapbox). */
function _isMapUiChromeLine(line) {
  const trimmed = line.trim()
  if (!trimmed) return false
  if (_isMapAttributionOrLegalLine(trimmed)) return true
  if (/^(Open|Closed|Abierto|Cerrado)$/i.test(trimmed)) return true
  if (/^\d(?:\.\d)?$/.test(trimmed)) return true
  if (/^(Expand|Expandir)$/i.test(trimmed)) return true
  if (/^[•\-–·*]\s*$/u.test(trimmed)) return true
  // Duración de video embebido (AI Mode / Overview): "2 min", "1:30"
  if (/^\d{1,3}(?:[.,]\d+)?\s*(?:min|mins|minutes?|minutos?)\.?$/i.test(trimmed)) return true
  if (/^\d{1,2}:\d{2}(?::\d{2})?$/i.test(trimmed)) return true
  if (/^(?:watch(?:\s+on)?\s+youtube|ver en youtube)$/i.test(trimmed)) return true
  if (/use two fingers to (?:move|drag) the map/i.test(trimmed)) return true
  if (/usa(?:r)? (?:dos|2) dedos (?:para )?(?:mover|arrastrar)/i.test(trimmed)) return true
  if (/hold ctrl(?:\s+key)? to zoom/i.test(trimmed)) return true
  if (/use ctrl\s*\+?\s*scroll to zoom(?:\s+the\s+map)?/i.test(trimmed)) return true
  if (/mant[eé]n(?:er)?\s+ctrl(?:\s+key)?\s+para\s+zoom/i.test(trimmed)) return true
  if (/^©?\s*\d{4}\s*TomTom\b/i.test(trimmed)) return true
  if (/^TomTom$/i.test(trimmed)) return true
  if (/^\[\]\(\s*https?:\/\/[^)]*mapbox[^)]*\)\s*$/i.test(trimmed)) return true
  if (/^!\[[^\]]*]\(\s*https?:\/\/[^)]*mapbox/i.test(trimmed)) return true
  if (/\[object Object\]/i.test(trimmed)) return true
  if (/mapbox\.com/i.test(trimmed) && trimmed.length < 100) return true
  if (/OpenStreetMap/i.test(trimmed) && trimmed.length < 140) return true
  if (/^(?:los datos del mapa no est[aá]n disponibles|map data (?:is |are )?n[o']t available)\.?$/i.test(trimmed)) {
    return true
  }
  // Copilot map UI: Directions / Website / rating chips scraped as markdown
  if (/^\[(?:Directions|Direcciones|Website|Sitio web|Open|Hours|Horario)\]\(\s*https?:\/\//i.test(trimmed)) {
    return true
  }
  if (
    /^\[\d(?:\.\d)?\s*\(\d+\)\]\(\s*https?:\/\/(?:maps\.google|www\.google\.com\/maps|bing\.com\/maps)/i.test(
      trimmed,
    )
  ) {
    return true
  }
  return false
}

function _isMapBusinessMetadataLine(line) {
  const trimmed = line.trim()
  if (!trimmed) return false
  if (_isMapUiChromeLine(trimmed)) return true
  // Review count solo: (469) / 1200 / (1.3K)
  if (/^\(?\d+(?:\.\d+)?K?\)?$/i.test(trimmed)) return true
  // Sufijos de firma partidos en líneas: A. / P.A. / LLP
  if (/^(?:P\.?\s*A\.?|A\.|LLP|LLC|Inc\.?|Ltd\.?|P\.C\.?)$/i.test(trimmed)) return true
  // Categoría suelta (AI Mode parte el listado línea a línea)
  if (
    /^(?:Personal injury attorney|Personal Injury Law|Attorney|Lawyer|Law firm|Law Firm|Winery|Restaurant|Hotel|Cafe|Bar|Shop|Store|Museum)\b/i.test(
      trimmed,
    ) &&
    trimmed.length < 80
  ) {
    return true
  }
  // Open/Closed pegado a dirección u horario (Open211 Florida Ave S / Open1905 US-98)
  if (/^(Open|Closed|Abierto|Cerrado)/i.test(trimmed) && trimmed.length < 140) return true
  // Dirección corta típica del listado duplicado
  if (
    /^(?:Open|Closed|Abierto|Cerrado)?\s*\d{1,5}\s+\S+/i.test(trimmed) &&
    /\b(?:Ave|Avenue|St|Street|Rd|Road|Blvd|Boulevard|Dr|Drive|Ln|Lane|Way|Ct|Court|Florida|Calle|Avenida|US-\d+)\b/i.test(
      trimmed,
    ) &&
    trimmed.length < 120
  ) {
    return true
  }
  // Teléfono suelto del listado Copilot/maps
  if (/^\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}$/.test(trimmed)) return true
  return (
    /^\d(?:\.\d)?\s*[·•]\s*.+/i.test(trimmed) ||
    /^\*\*.+?\*\*\s*[·•]\s*\d(?:\.\d)?/i.test(trimmed) ||
    /[·•]\s*(Winery|Restaurant|Hotel|Cafe|Bar|Shop|Store|Museum|Abierto|Cerrado|Open|Closed|Attorney|Lawyer|Law)\b/i.test(
      trimmed,
    ) ||
    /UYU\s+[\d,.]+(?:\+)?/i.test(trimmed)
  )
}

function _isGluedStarRatedListingDump(line) {
  const trimmed = String(line || '').trim()
  if (trimmed.length < 60) return false
  const starRatings = trimmed.match(/[⭐★☆]\s*\d(?:\.\d)?/g) || []
  if (starRatings.length < 2) return false
  return (
    /[⭐★☆]\s*\d(?:\.\d)?\s*[•·●]/.test(trimmed) ||
    /[a-záéíóúñü][A-ZÁÉÍÓÚÑÜ]/.test(trimmed) ||
    /[A-ZÁÉÍÓÚÑÜ]{4,}[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]/.test(trimmed)
  )
}

function _isMapBusinessListingLine(line, names) {
  const trimmed = line.trim()
  if (!trimmed) return false
  if (_isMapUiChromeLine(trimmed)) return true
  if (_isGluedStarRatedListingDump(trimmed)) return true
  if (_lineMatchesMapPlaceName(trimmed, names)) return true
  if (_isMapBusinessMetadataLine(trimmed)) return true
  if (/^\*\*.+?\*\*(?:\s*[·•]\s*.+)?$/i.test(trimmed) && /\d\.\d/.test(trimmed)) return true
  return false
}

/**
 * Cuando Cloro devuelve `map` con negocios, el texto a veces empieza con la leyenda
 * "© Mapbox … © OpenStreetMap" pegada al párrafo real. La quitamos para no duplicar
 * la experiencia visual (las tarjetas de mapa muestran fotos y enlaces).
 */
export function stripCloroMapAttributionPrefix(text, extracts) {
  if (!text || typeof text !== 'string') return text
  if (!_hasCloroMapExtracts(extracts)) return text
  const trimmed = text
    .replace(/^[\s\u00A0©]*Mapbox[\s\S]{0,600}?OpenStreetMap\s+/iu, '')
    .trim()
  return trimmed.length > 0 ? trimmed : text
}

/**
 * ChatGPT + map: Cloro duplica el listado de negocios en `response_text` (nombres, rating,
 * categoría, estado). Eso ya se muestra en tarjetas enriquecidas; lo quitamos del markdown.
 */
export function stripCloroMapBusinessListing(text, extracts) {
  if (!text || typeof text !== 'string') return text
  if (!_hasCloroMapExtracts(extracts)) return text

  const names = _mapPlaceNames(extracts)
  let s = _repairFragmentedMapListingText(stripCloroMapAttributionPrefix(text, extracts))
  // Quitar chrome de mapa aunque no venga en bloque continuo (Open/Closed sueltos, Expand, etc.)
  s = s
    .split('\n')
    .filter((line) => !_isMapUiChromeLine(line.trim()) || !line.trim())
    .join('\n')

  const lines = s.split('\n')
  const kept = []
  let mapBlockActive = false
  let mapBlockLines = 0

  for (const line of lines) {
    const trimmed = line.trim()
    const isListingLine = _isMapBusinessListingLine(trimmed, names)

    if (isListingLine) {
      mapBlockActive = true
      mapBlockLines += 1
      continue
    }

    if (mapBlockActive && !trimmed) {
      mapBlockLines += 1
      continue
    }

    if (mapBlockActive && mapBlockLines >= 2) {
      mapBlockActive = false
      mapBlockLines = 0
    } else if (mapBlockActive) {
      mapBlockActive = false
      mapBlockLines = 0
    }

    kept.push(line)
  }

  s = kept
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .replace(/\[object Object\](?:,\s*\[object Object\])*/gi, '')
    .replace(/\[\s*\]\(\s*https?:\/\/[^)]*mapbox[^)]*\)/gi, '')
    // Copilot: dump pegado de dominios tras el mapa ("Lawyerslopezandhumphries.com. Lopez…")
    .replace(/(?:^|\n)[A-Za-z]{0,24}[a-z0-9.-]+\.(?:com|net|org|io)\.\s+[A-Z][^\n]{0,120}/g, '\n')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/^\s*[•\-–·*]\s*$/gmu, '')
    .replace(/\n\s*[•\-–·*]\s*(?=\n)/gmu, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()

  if (!s && names.length > 0) return ''
  return s.length > 0 ? s : text
}

function _isBareDomainLine(trimmed) {
  return /^(?:https?:\/\/)?(?:www\.)?[a-z0-9][\w.-]*\.[a-z]{2,24}\.?$/i.test(trimmed) && trimmed.length < 64
}

function _isLikelyPlaceNameLine(trimmed) {
  if (!trimmed || trimmed.length < 3 || trimmed.length > 70) return false
  if (_isMapBusinessMetadataLine(trimmed) || _isMapUiChromeLine(trimmed)) return false
  if (/[.!?…]/.test(trimmed.replace(/\b[A-Z]\./g, ''))) return false
  if (/^\[/.test(trimmed) || /\]\(/.test(trimmed)) return false
  if (/^(?:the|a|an|and|or|via|you|they|this|these|highly|looking)\b/i.test(trimmed)) return false
  // Firmas / negocios: Title Case o "Name, P.A."
  return /[A-Za-z]/.test(trimmed) && !/\b(?:have|has|with|from|their|about|through|schedule|connect)\b/i.test(trimmed)
}

function _normalizeGoogleAiProvider(provider) {
  return String(provider || '')
    .toLowerCase()
    .replace(/[\s_-]+/g, '')
}

function _isGoogleAiOverviewOrMode(provider) {
  const p = _normalizeGoogleAiProvider(provider)
  return p === 'aimode' || p === 'aioverview' || p === 'googleaimode' || p === 'googleaioverview'
}

/**
 * Google AI Mode incrusta "place cards" línea a línea (nombre, rating, categoría, Open+addr)
 * aunque no siempre vengan en extracts.map. Quitamos el chrome y dejamos la prosa.
 * Nota: esto es específico de aimode/aioverview — no Gemini (proveedor distinto).
 */
export function stripGoogleAiModePlaceCards(text, provider) {
  if (!text || typeof text !== 'string') return text
  if (!_isGoogleAiOverviewOrMode(provider)) return text

  let s = _repairFragmentedMapListingText(text)
  // Links partidos: [Title\n…](\n domain \n) → [Title](https://domain)
  s = s.replace(
    /\[([^\]]*(?:\n[^\]]*){0,3})\]\s*\(\s*\n*\s*((?:https?:\/\/)?(?:www\.)?[a-z0-9][\w.-]*\.[a-z]{2,}[^\s)]*)\s*\n*\s*\)/giu,
    (_, label, href) => {
      const cleanLabel = String(label).replace(/\s*\n\s*/g, ' ').replace(/\s+/g, ' ').trim()
      let url = String(href).trim()
      if (!/^https?:\/\//i.test(url)) url = `https://${url}`
      return `[${cleanLabel}](${url})`
    },
  )
  // "via the \n forthepeople.com \n ." → link inline
  s = s.replace(
    /\b(via the|through|at|from|via)\s*\n+\s*((?:www\.)?[a-z0-9][\w.-]*\.[a-z]{2,24})\s*\n*\./giu,
    (_, prep, domain) => `${prep} [${domain}](https://${domain}).`,
  )

  const lines = s.split('\n')
  const kept = []
  let i = 0
  while (i < lines.length) {
    const trimmed = lines[i].trim()

    // Detectar cabecera de place card: nombre corto + metadata en las siguientes líneas
    if (_isLikelyPlaceNameLine(trimmed) || /,\s*P\.\s*$/i.test(trimmed)) {
      let j = i + 1
      let metaHits = 0
      let lastMeta = i
      while (j < lines.length && j < i + 10) {
        const t = lines[j].trim()
        if (!t) {
          j += 1
          continue
        }
        if (
          _isMapBusinessMetadataLine(t) ||
          _isMapUiChromeLine(t) ||
          _isBareDomainLine(t) ||
          /^(?:P\.?\s*A\.?|A\.)$/i.test(t)
        ) {
          metaHits += 1
          lastMeta = j
          j += 1
          continue
        }
        break
      }
      if (metaHits >= 2) {
        i = lastMeta + 1
        continue
      }
    }

    // Metadata / chrome sueltos (rating, Open+addr, viñeta huérfana)
    if (
      trimmed &&
      (_isMapBusinessMetadataLine(trimmed) ||
        _isMapUiChromeLine(trimmed) ||
        /^[•\-–·*]\s*$/u.test(trimmed) ||
        (_isBareDomainLine(trimmed) && metaContextNearby(lines, i)))
    ) {
      i += 1
      continue
    }

    kept.push(lines[i])
    i += 1
  }

  return stripOrphanBulletLines(
    kept
      .join('\n')
      .replace(/\n{3,}/g, '\n\n')
      .trim(),
  )
}

/** Viñetas solas entre párrafos (resto de place cards de AI Mode). */
export function stripOrphanBulletLines(text) {
  if (!text || typeof text !== 'string') return text
  // Incluye NBSP / ZWSP / bullets unicode que el scrape de Cloro deja sueltos.
  return text
    .replace(/^[^\S\n]*[\u00a0\u200b\u200c\u200d\ufeff]*[•\-–—·*●▪◦∙・][\u00a0\u200b\u200c\u200d\ufeff]*[^\S\n]*$/gmu, '')
    .replace(/\n[^\S\n]*[\u00a0\u200b\u200c\u200d\ufeff]*[•\-–—·*●▪◦∙・][\u00a0\u200b\u200c\u200d\ufeff]*[^\S\n]*(?=\n)/gu, '\n')
    .replace(/(?:^|\n)[^\S\n]*[\u00a0\u200b\u200c\u200d\ufeff]*[•\-–—·*●▪◦∙・][\u00a0\u200b\u200c\u200d\ufeff]+[^\S\n]*(?=\n|$)/gu, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

/** True si el ítem de lista no tiene texto visible (solo bullet / espacios invisibles). */
export function isVisuallyEmptyMarkdown(text) {
  const s = String(text || '')
    .replace(/!\[[^\]]*]\([^)]*\)/g, '')
    .replace(/\[[^\]]*]\(\s*\)/g, '')
    .replace(/\[(\s*)\]\([^)]*\)/g, '$1')
    .replace(/[*_~`#]+/g, '')
    .replace(/[\u00a0\u200b\u200c\u200d\ufeff]/g, '')
    .replace(/[•\-–—·*●▪◦∙・]/g, '')
    .replace(/\s+/g, '')
  return !s
}

/**
 * AI Mode / Overview: duraciones y chrome de videos embebidos ("2 min") que ya
 * se muestran en las tarjetas de video enriquecidas.
 */
export function stripGoogleAiVideoChrome(text, provider, extracts) {
  if (!text || typeof text !== 'string') return text
  if (!_isGoogleAiOverviewOrMode(provider)) return text

  const videoTitles = new Set()
  const raw = extracts?.aioverview_videos ?? extracts?.videos
  const videos = Array.isArray(raw)
    ? raw.filter((v) => v && typeof v === 'object')
    : raw && typeof raw === 'object'
      ? [raw]
      : []
  for (const v of videos) {
    const title = String(v?.title || v?.name || v?.text || '').trim().toLowerCase()
    if (title.length >= 4 && title.length <= 120) videoTitles.add(title)
    const duration = String(v?.duration || '').trim().toLowerCase()
    if (duration) videoTitles.add(duration)
  }

  const lines = text.split('\n')
  const kept = []
  for (const line of lines) {
    const trimmed = line.trim()
    if (!trimmed) {
      kept.push(line)
      continue
    }
    if (
      /^\d{1,3}(?:[.,]\d+)?\s*(?:min|mins|minutes?|minutos?)\.?$/i.test(trimmed) ||
      /^\d{1,2}:\d{2}(?::\d{2})?$/i.test(trimmed) ||
      /^(?:watch(?:\s+on)?\s+youtube|ver en youtube|youtube)$/i.test(trimmed)
    ) {
      continue
    }
    if (videoTitles.has(trimmed.toLowerCase())) continue
    kept.push(line)
  }

  return kept.join('\n').replace(/\n{3,}/g, '\n\n').trim()
}

function metaContextNearby(lines, index) {
  for (let k = Math.max(0, index - 3); k <= Math.min(lines.length - 1, index + 3); k += 1) {
    if (k === index) continue
    const t = lines[k].trim()
    if (_isMapBusinessMetadataLine(t) || _isLikelyPlaceNameLine(t)) return true
  }
  return false
}

/**
 * ChatGPT: Cloro scrapea el panel Sources / Ad / Sponsored options dentro del markdown.
 * Las fuentes van al sidebar y los ads a tarjetas enriquecidas.
 */
function chatGptTagAttr(attrs, name) {
  const match = String(attrs || '').match(
    new RegExp(`\\b${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)')`, 'i'),
  )
  return (match?.[1] ?? match?.[2] ?? '').replace(/\s+/g, ' ').trim()
}

/**
 * ChatGPT a veces deja el widget sin renderizar: Cite, AsyncImage, Entity, text, divider, box, row.
 * Se queda el texto que se lee y se tiran las etiquetas.
 */
export function stripChatGptCiteWidgets(text) {
  if (!text || typeof text !== 'string') return text
  let s = text
  s = s.replace(/<Entity\b([^>]*)\/?>/gi, (_, attrs) => {
    const value = chatGptTagAttr(attrs, 'value')
    const disambig = chatGptTagAttr(attrs, 'disambig')
    if (value && disambig) return `${value}, ${disambig}`
    return value || disambig
  })
  s = s.replace(/<text\b[^>]*>([\s\S]*?)<\/text>/gi, (_, inner) => inner.trim())
  s = s.replace(/<([A-Za-z][\w:-]*)\b[^>]*>([\s\S]*?)<\/\1>/g, (_, _name, inner) => inner.trim())
  s = s.replace(/<\/?[A-Za-z][\w:-]*\b[^>]*\/?>/g, '')
  s = s.replace(
    /\{?\s*\[?\s*"turn\d+search\d+"(?:\s*,\s*"turn\d+search\d+")*\s*\]?\s*\}?/gi,
    '',
  )
  s = s.replace(/(^|[\s([¿¡])(?:box|row)(?=$|[\s.,;:!?)])/gim, '$1')
  s = s.replace(/[ \t]{2,}/g, ' ')
  s = s.replace(/[ \t]+\n/g, '\n')
  s = s.replace(/\n{3,}/g, '\n\n')
  return s.trim()
}

export function stripChatGptSourcesAndAdsChrome(text, provider) {
  if (!text || typeof text !== 'string') return text
  if (String(provider || '').toLowerCase() !== 'chatgpt') return text

  let s = stripChatGptCiteWidgets(text)
  // Bloque final típico: Sources → tarjetas → Ad → Sponsored options
  s = s.replace(/\n+(?:Sources|Fuentes)\s*\n[\s\S]*$/iu, '')
  s = s.replace(/\n+Ad\s*\n(?:Sponsored options\s*\n?)?[\s\S]*$/iu, '')
  s = s.replace(/\n+(?:Sponsored options|Opciones patrocinadas)\s*\n?[\s\S]*$/iu, '')

  s = s
    .split('\n')
    .filter((line) => {
      const trimmed = line.trim()
      if (!trimmed) return true
      return !/^(Sources|Fuentes|Ad|Sponsored options|Anuncio|Opciones patrocinadas)$/i.test(trimmed)
    })
    .join('\n')

  return s.replace(/\n{3,}/g, '\n\n').trim()
}

/**
 * Google AI Overview a veces incrusta un GIF 1×1 transparente en base64 (tracking / layout).
 * No aporta contenido: lo quitamos del texto mostrado. No afecta lo que Cloro guarda en extracts.
 */
export function stripInlinePixelDataUrls(text) {
  if (!text || typeof text !== 'string') return text
  return text
    .replace(/\(\s*data:image\/gif;base64,R0lGODlhAQABAIAA[^)]{0,240}\)/gi, '')
    .replace(/\bdata:image\/gif;base64,R0lGODlhAQABAIAA[^\s)]{0,240}/gi, '')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

/**
 * Google AI Mode / Overview: Cloro a veces concatena al final del markdown el panel
 * lateral de fuentes ("4 sitios" + tarjetas con títulos/snippet). Eso ya va en Fuentes.
 */
export function stripGoogleAiModeSourcesSidebar(text, provider) {
  if (!text || typeof text !== 'string') return text
  if (!_isGoogleAiOverviewOrMode(provider)) return text

  const patterns = [
    /\n+\s*\d{1,3}\s+sitios(?:\s+web)?\b[\s\S]*$/iu,
    /\n+\s*\d{1,3}\s+sites(?:\s+web)?\b[\s\S]*$/iu,
    /\n+\s*#{1,6}\s*\d{1,3}\s+sitios(?:\s+web)?\b[\s\S]*$/iu,
    /\n+\s*#{1,6}\s*\d{1,3}\s+sites(?:\s+web)?\b[\s\S]*$/iu,
    /([.!?…])\s*\d{1,3}\s+sitios(?:\s+web)?\b[\s\S]*$/iu,
    /([.!?…])\s*\d{1,3}\s+sites(?:\s+web)?\b[\s\S]*$/iu,
  ]

  let s = text
  for (const re of patterns) {
    const match = re.exec(s)
    if (!match) continue
    const keep = typeof match[1] === 'string' ? match[1] : ''
    s = `${s.slice(0, match.index)}${keep}`.trimEnd()
    break
  }
  return s
}

/** Quita escapes markdown / CSV habituales en respuestas LLM (1\\. → 1., \\, → coma, \\n → salto). */
export function unescapeLlmMarkdownLiterals(text) {
  if (!text || typeof text !== 'string') return text
  return text
    .replace(/\\r\\n/g, '\n')
    .replace(/\\n/g, '\n')
    .replace(/\\t/g, ' ')
    .replace(/(\d+)\\([.)])/g, '$1$2')
    .replace(/\\([!"#$%&'()*+,\-./:;<=>?@[\\\]^_`{|}~])/g, '$1')
    .replace(/\\(?=\s*[⭐★☆•·●])/g, '')
    .replace(/\\\s+/g, ' ')
    .replace(/\\$/gm, '')
}

const GOOGLE_AI_TEXT_PROVIDERS = new Set(['aioverview', 'aimode', 'gemini'])

/** Convierte bloques con muchos links pegados sin separación (solo saltos de línea, sin viñetas). */
export function formatDenseMarkdownLinkRunsAsList(text) {
  if (!text || typeof text !== 'string') return text
  const gluedRe = /\]\([^)]+\)(?=\[[^\]\n]{2,220}\]\()/g
  const glued = [...text.matchAll(gluedRe)]
  if (glued.length < 2) return text
  return text.replace(gluedRe, (m) => `${m}\n\n`)
}

/** Quita viñetas huérfanas y huecos verticales tras reparar links. */
export function normalizeGoogleAiOverviewSpacing(text) {
  if (!text || typeof text !== 'string') return text
  return text
    .replace(/^\s*\n+/u, '')
    .replace(/^\s*[-•–·*]\s*$/gmu, '')
    .replace(/\n\s*[-•–·*]\s*(?=\n)/gmu, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

/**
 * ¿El texto pegado tras un link parece título de fuente (y no prosa)?
 * Evita convertir oraciones enteras en hipervínculos inventados.
 */
function _looksLikeGluedSourceTitle(value) {
  const t = String(value || '').trim()
  if (t.length < 5 || t.length > 160) return false
  if (/[.!?…]/.test(t)) return false
  if (/\b(these|those|this|that|there|here|they|we|you|are|is|was|were|have|has|had|will|can|should|would)\b/i.test(t)) {
    return false
  }
  if (/\b(estos|estas|este|esta|esas|son|está|están|hay|puede|pueden|será|serán)\b/i.test(t)) {
    return false
  }
  return true
}

/**
 * Google AI Overview / Mode: links malformados o pegados al texto
 * (en[He probado…], Reddit] (url)Título, 2026[Best…], bloques de consultas relacionadas).
 */
export function repairGoogleAiOverviewMarkdown(text, provider) {
  if (!text || typeof text !== 'string') return text
  const p = String(provider || '').toLowerCase()
  if (!GOOGLE_AI_TEXT_PROVIDERS.has(p)) return text

  let s = text

  // [Título]\n(https://…) o [Título]\n(domain.com) → markdown link en una línea
  s = s.replace(
    /\[([^\]]*(?:\[[^\]]*\][^\]]*)*)\]\s*\n+\s*\((https?:\/\/[^)\s]+|[a-z0-9][\w.-]*\.[a-z]{2,}[^)\s]*)\)/giu,
    '[$1]($2)',
  )
  // Cierre ] y ( partidos por salto (sin capturar el título)
  s = s.replace(/\]\s*\n+\s*\(/g, '](')

  // Reddit] (https://…) → [Reddit](https://…)
  // Exige espacio entre ] y ( para no romper links válidos tipo [Title - Rho](url).
  s = s.replace(
    /(^|[\s•·\-–—]\s*)([A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9.&'/-]{0,60})\]\s+\(\s*(https?:\/\/[^)\s]+)\)/gimu,
    '$1[$2]($3)',
  )

  // [Reddit](url)Título pegado → enlace aparte (solo si parece título, no prosa)
  s = s.replace(
    /\]\(\s*(https?:\/\/[^)\s]+)\)\s*([A-ZÁÉÍÓÚÑÜ][^[\n(]{4,220}?)(?=\s*$|\n|•|\*\*|-\s|\[)/gu,
    (full, url, title) => {
      if (!_looksLikeGluedSourceTitle(title)) return `](${url})\n\n${title}`
      return `](${url})\n\n[${title}](${url})`
    },
  )

  // (https://url)Título sin markdown previo
  s = s.replace(
    /(?<!\])\(\s*(https?:\/\/[^)\s]{10,})\)\s*([A-ZÁÉÍÓÚÑÜ][^[\n(]{4,220}?)(?=\s*$|\n|•|\*\*|\[)/gu,
    (full, url, title) => {
      if (!_looksLikeGluedSourceTitle(title)) return `(${url}) ${title}`
      return `[${title}](${url})`
    },
  )

  // Espacio antes de [ pegado (solo títulos que empiezan en mayúscula — evita romper [marca] en prosa)
  s = s.replace(/([a-záéíóúñü0-9])(\[[A-ZÁÉÍÓÚÑÜ"'¿¡])/gu, '$1 $2')
  s = s.replace(/(\d{4})(\[[A-Za-zÁÉÍÓÚÑÜ])/g, '$1 $2')

  // Signos españoles / IA pegados
  s = s.replace(/([a-záéíóúñü0-9])([¿¡])/gu, '$1 $2')
  s = s.replace(/\bIA([¿?])/gu, 'IA $1')

  // Mezcla inglés/español pegada
  s = s.replace(/([a-z]{2,})(Cómo|Qué|Cuáles|Compartí|Posicionar)/gu, '$1 $2')
  s = s.replace(/\b(la|de|en|con|del|al|por)(What|How|Best|Can you|Are there|Is the|worth using)/giu, '$1 $2')
  s = s.replace(/(using)(Cómo)/giu, '$1 $2')

  // Separar links consecutivos (sin duplicar el [ siguiente)
  s = s.replace(/\]\(([^)]+)\)(?=\[)/g, ']($1)\n\n')

  s = formatDenseMarkdownLinkRunsAsList(s)
  s = normalizeGoogleAiOverviewSpacing(s)
  return s
}

function _googleAiMdLinkRe() {
  // Nueva instancia en cada uso: un /g compartido deja lastIndex sucio entre llamadas.
  return /\[[^\]\n]{3,200}\]\(\s*https?:\/\/[^)\s]+\)/g
}

function _markdownLinkCharLength(cluster) {
  return [...cluster.matchAll(_googleAiMdLinkRe())].reduce((n, m) => n + m[0].length, 0)
}

/**
 * Extiende un run de links apilados (solo whitespace/bullets entre ellos).
 * No agrupa citas inline separadas por comas u otra prosa.
 */
function _extendStackedMarkdownLinkRun(matches, text, startIndex) {
  let j = startIndex
  while (j + 1 < matches.length) {
    const prevEnd = matches[j].index + matches[j][0].length
    const nextStart = matches[j + 1].index
    const between = text.slice(prevEnd, nextStart)
    if (!/^[\s•·*]*$/.test(between)) break
    j += 1
  }
  return j
}

function _isGoogleAiSourceLinkProvider(provider) {
  const p = String(provider || '').toLowerCase()
  return p === 'aioverview' || p === 'aimode'
}

/**
 * Google AI Mode / Overview: quita clusters apilados de [título](url) en cualquier
 * posición (inicio, medio o final). En la UI real son citas/fuentes, no el cuerpo.
 */
export function stripGoogleAiOverviewStackedSourceLinks(text, provider) {
  if (!text || typeof text !== 'string') return text
  if (!_isGoogleAiSourceLinkProvider(provider)) return text

  const p = String(provider || '').toLowerCase()
  const minLinks = p === 'aimode' ? 2 : 3
  let s = text

  for (let guard = 0; guard < 24; guard += 1) {
    const matches = [...s.matchAll(_googleAiMdLinkRe())]
    let removed = false

    for (let i = 0; i < matches.length; i += 1) {
      const j = _extendStackedMarkdownLinkRun(matches, s, i)
      const linkCount = j - i + 1
      if (linkCount < minLinks) continue

      const startIdx = matches[i].index
      const endIdx = matches[j].index + matches[j][0].length
      if (endIdx - startIdx > 6000) continue

      const cluster = s.slice(startIdx, endIdx)
      const linkDensity = _markdownLinkCharLength(cluster) / Math.max(cluster.length, 1)
      if (linkDensity < 0.5) continue

      let before = s.slice(0, startIdx).trimEnd()
      // Quitar restos tipo " en" pegados antes del dump de fuentes
      before = before.replace(/([.!?…])\s+[a-záéíóúñü]{1,8}$/iu, '$1').trimEnd()
      let after = s.slice(endIdx).replace(/^\s+/, '')
      after = after.replace(
        /^(?:These|Those|This|That|They|Here|There|Estos|Estas|Este|Esta|Hay)\b[^.\n!?]{0,220}[.!?…]?\s*/u,
        '',
      )
      s = [before, after.trim()].filter(Boolean).join('\n\n')
      removed = true
      break
    }

    if (!removed) break
  }

  return s.replace(/\n{3,}/g, '\n\n').trim()
}

/**
 * Google AI Mode: citas sueltas que Cloro mete como [título](url) tras un punto
 * o en una línea sola (en Google son pills / panel Fuentes).
 */
export function stripGoogleAiModeStandaloneSourceLinks(text, provider) {
  if (!text || typeof text !== 'string') return text
  if (!_isGoogleAiSourceLinkProvider(provider)) return text

  let s = text
  s = s.replace(/([.!?…»"”'])\s*\[[^\]\n]{3,220}\]\(\s*https?:\/\/[^)\s]+\)/gu, '$1')
  s = s.replace(/^[ \t]*\[[^\]\n]{3,220}\]\(\s*https?:\/\/[^)\s]+\)[ \t]*$/gm, '')
  s = s.replace(/\n{0,2}\[[^\]\n]{3,220}\]\(\s*https?:\/\/[^)\s]+\)\s*$/u, '')
  return s.replace(/\n{3,}/g, '\n\n').trim()
}

/**
 * Google AI Overview: bloque final con muchos [título](url) pegados (fuentes duplicadas).
 */
export function stripGoogleAiOverviewLinkAppendix(text, provider) {
  if (!text || typeof text !== 'string') return text
  if (!_isGoogleAiSourceLinkProvider(provider)) return text

  const matches = [...text.matchAll(_googleAiMdLinkRe())]
  if (matches.length < 4) return text

  for (let i = 0; i <= matches.length - 4; i += 1) {
    const j = _extendStackedMarkdownLinkRun(matches, text, i)
    if (j - i + 1 < 4) continue

    const startIdx = matches[i].index
    const endIdx = matches[j].index + matches[j][0].length
    if (endIdx - startIdx > 4500) continue

    const tail = text.slice(endIdx).replace(_googleAiMdLinkRe(), '').trim()
    if (tail.length > 80) continue

    const cluster = text.slice(startIdx, endIdx)
    const linkDensity = _markdownLinkCharLength(cluster) / Math.max(cluster.length, 1)
    const nearEnd = startIdx >= text.length * 0.55 || endIdx >= text.length - 120
    if (!nearEnd && linkDensity < 0.72) continue

    let cut = startIdx
    while (cut > 0 && !/[\s\n.!?…:;]/.test(text[cut - 1])) cut -= 1
    return text.slice(0, cut).trimEnd()
  }
  return text
}

/**
 * Google AI Mode / Overview: dump de títulos de fuentes al inicio (ya van en Fuentes).
 * Solo quita runs apilados (separados por whitespace); no toca citas inline en prosa.
 */
export function stripGoogleAiOverviewLinkPreface(text, provider) {
  if (!text || typeof text !== 'string') return text
  if (!_isGoogleAiSourceLinkProvider(provider)) return text

  const matches = [...text.matchAll(_googleAiMdLinkRe())]
  if (matches.length < 3) return text

  const maxStart = Math.max(900, Math.floor(text.length * 0.4))

  for (let i = 0; i < matches.length; i += 1) {
    const startIdx = matches[i].index
    if (startIdx > maxStart) break

    const j = _extendStackedMarkdownLinkRun(matches, text, i)
    const linkCount = j - i + 1
    if (linkCount < 3) continue

    const endIdx = matches[j].index + matches[j][0].length
    const cluster = text.slice(startIdx, endIdx)
    const linkDensity = _markdownLinkCharLength(cluster) / Math.max(cluster.length, 1)
    if (linkDensity < 0.55) continue

    const before = text.slice(0, startIdx).trimEnd()
    let after = text.slice(endIdx).replace(/^\s+/, '')
    after = after.replace(
      /^(?:These|Those|This|That|They|Here|There|Estos|Estas|Este|Esta|Hay)\b[^.\n!?]{0,220}[.!?…]?\s*/u,
      '',
    )
    const afterPlain = after.replace(_googleAiMdLinkRe(), '').trim()
    if (afterPlain.length < 40) continue
    if (before.length > 320) continue

    const pieces = [before, after.trim()].filter(Boolean)
    return pieces.join('\n\n').replace(/\n{3,}/g, '\n\n').trim()
  }
  return text
}

/**
 * AI Mode a veces abre **Nombre sin cerrar, o pega ítems con "* **Marca".
 * Reparamos a markdown válido; si queda un ** huérfano, lo sacamos (no mostrar literales).
 */
export function repairGoogleAiModeUnclosedBold(text, provider) {
  if (!text || typeof text !== 'string') return text
  if (!_isGoogleAiSourceLinkProvider(provider)) return text

  const stopWord =
    'Es|Ofrece|Una|Un|Con|Para|Que|The|A|An|Is|Offers|Mencionad\\w*|Destacad\\w*|Recomendad\\w*|Señala\\w*|Alternativa\\w*|Conocid\\w*|Considerad\\w*|Elogiad\\w*|Valorad\\w*|Indicad\\w*|Apuntad\\w*|Ideal|Buena|Mejor|Enfoque|Especializad\\w*|Anteriormente'

  let s = text

  // Ítems pegados en el mismo párrafo: ". * **Semrush" / "). * Otterly"
  s = s.replace(/([.!?…)])\s*\*\s+\*\*(?=[A-ZÁÉÍÓÚÑÜ])/gu, '$1\n\n**')
  s = s.replace(/([.!?…)])\s*\*\s+(?=[A-ZÁÉÍÓÚÑÜ])/gu, '$1\n\n* ')
  s = s.replace(/([.!?…)])\s+\*\*(?=[A-ZÁÉÍÓÚÑÜ][^*\n]{0,80}:)/gu, '$1\n\n**')

  // Viñeta pegada: *Otterly → * Otterly
  s = s.replace(/(^|\n)\*(?![\s*])([A-ZÁÉÍÓÚÑÜ])/gu, '$1* $2')

  // Cierra **Nombre Título Case (sin absorber Es/Ofrece/…)
  const nameCloseRe = new RegExp(
    String.raw`\*\*((?:(?!(?:${stopWord})\b)[A-ZÁÉÍÓÚÑÜ][A-Za-zÁÉÍÓÚÑÜ0-9.&'’+/-]*)(?:\s+(?!(?:${stopWord})\b)[A-ZÁÉÍÓÚÑÜ][A-Za-zÁÉÍÓÚÑÜ0-9.&'’+/-]*){0,6})(?!\*\*)(?=(?:\s*[:：]|\s*\(|\s+(?:[a-záéíóúñü]|(?:${stopWord})\b)|$))`,
    'gu',
  )

  const closeNamesOnOddLines = (line) => {
    let out = line
    let count = (out.match(/\*\*/g) || []).length
    if (count === 0 || count % 2 === 0) return out
    out = out.replace(nameCloseRe, '**$1**')
    count = (out.match(/\*\*/g) || []).length
    if (count % 2 === 1) {
      const idx = out.lastIndexOf('**')
      if (idx >= 0) out = `${out.slice(0, idx)}${out.slice(idx + 2)}`
    }
    return out
  }

  s = s.split('\n').map(closeNamesOnOddLines).join('\n')

  // **Item tras punto sin salto
  s = s.replace(/([.!?…])(\*\*[A-ZÁÉÍÓÚÑÜ])/gu, '$1\n\n$2')
  s = s.split('\n').map(closeNamesOnOddLines).join('\n')

  // Por si quedó "** " o " **" suelto tras limpiezas
  s = s.replace(/\*\*(?=\s*$)/gm, '')
  s = s.replace(/(^|\s)\*\*(?=\s)/g, '$1')

  return s
}

/** Pipeline de limpieza de texto Cloro antes de mostrar (modal, tabla). */
export function prepareCloroLlmTextForDisplay(text, { provider, extracts } = {}) {
  let s = String(text || '')
  s = stripCloroMapBusinessListing(s, extracts)
  s = stripGoogleAiModePlaceCards(s, provider)
  s = stripGoogleAiVideoChrome(s, provider, extracts)
  s = stripChatGptSourcesAndAdsChrome(s, provider)
  s = stripGoogleAiModeSourcesSidebar(s, provider)
  s = stripGoogleAiOverviewStackedSourceLinks(s, provider)
  s = stripGoogleAiOverviewLinkAppendix(s, provider)
  s = stripGoogleAiModeStandaloneSourceLinks(s, provider)
  s = repairGoogleAiOverviewMarkdown(s, provider)
  s = repairGoogleAiModeUnclosedBold(s, provider)
  s = stripGoogleAiOverviewStackedSourceLinks(s, provider)
  s = stripGoogleAiOverviewLinkPreface(s, provider)
  s = stripGoogleAiOverviewLinkAppendix(s, provider)
  s = stripGoogleAiModeStandaloneSourceLinks(s, provider)
  if (_isGoogleAiOverviewOrMode(provider)) s = stripOrphanBulletLines(s)
  s = unescapeLlmMarkdownLiterals(s)
  s = sanitizeLlmResponseForDisplay(s)
  if (_isGoogleAiOverviewOrMode(provider)) s = stripOrphanBulletLines(s)
  return s
}

/** Quita imágenes/base64 embebidos (Google AI Mode / Overview) antes de renderizar Markdown. */
export function sanitizeLlmResponseForDisplay(text) {
  if (!text || typeof text !== 'string') return text
  let s = stripInlinePixelDataUrls(text)
  s = s.replace(/!\[[^\]]*]\([^)]*\)/g, '')
  s = s.replace(/\[([^\]]+)]\(\s*data:[^)]+\)/gi, '$1')
  s = s.replace(/data:[a-z0-9.+-]+\/[a-z0-9.+-]+;base64,[a-z0-9+/=\s]{200,}/gi, '')
  s = s.replace(/\(\s*data:[^)]{200,}\)/gi, '')
  // Expertise.com] (https://…) → [Expertise.com](https://…)
  s = s.replace(
    /(^|[\s(])([A-Za-z0-9][\w.-]{0,80}\.[A-Za-z]{2,24})\]\s*\(\s*(https?:\/\/[^)\s]+)\s*\)/g,
    '$1[$2]($3)',
  )
  // [](https://…) sin texto → se rellena en el tokenizer con el dominio
  return s
}

/** Lat/lng planos (ChatGPT) o anidados en location (Copilot). */
export function mapEntryCoordinates(entry) {
  if (!entry || typeof entry !== 'object') return null
  const loc = entry.location && typeof entry.location === 'object' ? entry.location : null
  const latitude = _parseCoord(entry.latitude ?? loc?.latitude)
  const longitude = _parseCoord(entry.longitude ?? loc?.longitude)
  if (latitude == null || longitude == null) return null
  return { latitude, longitude }
}

/** Primera URL de foto usable (ChatGPT imageUrl / Copilot photos[].url). */
export function mapEntryImageUrl(entry) {
  if (!entry || typeof entry !== 'object') return ''
  const direct =
    _safeMapStr(entry.imageUrl) ||
    _safeMapStr(entry.image) ||
    _safeMapStr(entry.thumbnail) ||
    _safeMapStr(entry.thumbnailUrl)
  if (direct) return direct
  if (Array.isArray(entry.imageUrls)) {
    for (const u of entry.imageUrls) {
      const s = _safeMapStr(u)
      if (s) return s
    }
  }
  if (Array.isArray(entry.photos)) {
    for (const photo of entry.photos) {
      if (typeof photo === 'string') {
        const s = _safeMapStr(photo)
        if (s) return s
      } else if (photo && typeof photo === 'object') {
        const s = _safeMapStr(photo.url || photo.src || photo.href || photo.imageUrl)
        if (s) return s
      }
    }
  }
  return ''
}

function _safeMapStr(v) {
  return typeof v === 'string' ? v.trim() : v != null && typeof v !== 'object' ? String(v).trim() : ''
}

/** URL de mapa estático OSM (sin API key); puede fallar en red — usar onError en img */
export function osmStaticMapUrlFromEntries(entries, { width = 560, height = 200, maxMarkers = 8 } = {}) {
  if (!Array.isArray(entries) || entries.length === 0) return null
  const pts = entries
    .map((e) => mapEntryCoordinates(e))
    .filter(Boolean)
    .slice(0, maxMarkers)
  if (pts.length === 0) return null
  const latC = pts.reduce((s, e) => s + e.latitude, 0) / pts.length
  const lngC = pts.reduce((s, e) => s + e.longitude, 0) / pts.length
  const markers = pts.map((e) => `${e.latitude},${e.longitude},red-pushpin`).join('|')
  const zoom = pts.length === 1 ? 14 : 12
  return `https://staticmap.openstreetmap.de/staticmap.php?center=${latC},${lngC}&zoom=${zoom}&size=${width}x${height}&markers=${markers}`
}

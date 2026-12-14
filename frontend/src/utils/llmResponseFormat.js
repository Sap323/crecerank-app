/**
 * Gemini y Google AI Overview a veces devuelven listas y párrafos en una sola línea o solo con \n simple.
 * Inserta saltos de párrafo para que el modal muestre bloques legibles (sin depender de markdown del modelo).
 *
 * Nota: antes el lookahead exigía mayúscula tras "1. ", lo que rompía español ("1. ¿Qué…").
 */

const AGGRESSIVE_PROVIDERS = new Set(['gemini', 'aioverview', 'aimode', 'chatgpt', 'perplexity', 'copilot', 'bingaimode'])

export function isAggressiveResponseFormatting(provider) {
  return AGGRESSIVE_PROVIDERS.has(String(provider || '').toLowerCase())
}

function normalizeLlmPlainText(t) {
  return String(t || '')
    .normalize('NFC')
    .replace(/\u00a0/g, ' ')
    .replace(/[\u200b-\u200d\ufeff]/g, '')
}

/** Abreviaturas que no deben partirse en "EE." + "UU." ni similares. */
const PROTECTED_ABBREV_RE =
  /\b(?:EE\.\s*UU\.|E\.?\s*U\.(?:\s*A\.?)?|U\.?\s*K\.|U\.?\s*S\.?\s*A\.|D\.?\s*C\.|A\.?\s*C\.|I\.?\s*V\.|N\.?\s*B\.|Ph\.?\s*D\.|M\.?\s*Sc\.|B\.?\s*Sc\.|Dr\.|Sr\.|Sra\.|Sres\.|Dra\.|Prof\.|Ing\.|Lic\.|vs\.|etc\.|ej\.|p\.?\s*ej\.|i\.?\s*e\.|a\.?\s*C\.)\b/giu

function maskProtectedAbbreviations(text) {
  const placeholders = []
  const masked = String(text || '').replace(PROTECTED_ABBREV_RE, (m) => {
    placeholders.push(m)
    return `__ABBR_${placeholders.length - 1}__`
  })
  return { masked, placeholders }
}

function unmaskProtectedAbbreviations(text, placeholders) {
  return String(text || '').replace(/__ABBR_(\d+)__/g, (_, i) => placeholders[Number(i)] ?? '')
}

/**
 * Texto listo para mostrar (modal, vista previa en tabla). No modifica lo guardado en BD.
 * @param {string} raw
 * @param {string} [provider]
 */
export function prepareLlmTextForDisplay(raw, provider) {
  let s = normalizeLlmPlainText(raw).trim()
  if (!s) return ''
  if (!isAggressiveResponseFormatting(provider)) return s
  for (let i = 0; i < 4; i += 1) {
    const next = repairAggressiveLlmGlue(s)
    if (next === s) break
    s = next
  }
  return s
}

/**
 * Parte un tramo "categoría+siguiente local" o "local+local" pegados.
 * No parte marcas camelCase de una sola palabra (NutriZone).
 */
function splitGluedPlaceBoundary(text) {
  const t = String(text || '').trim()
  if (!t) return { left: '', right: '' }

  const caps = [...t.matchAll(/([A-ZÁÉÍÓÚÑÜ]{4,})([A-ZÁÉÍÓÚÑÜ][a-záéíóúñü])/gu)]
  if (caps.length) {
    const last = caps[caps.length - 1]
    const idx = last.index + last[1].length
    return { left: t.slice(0, idx).trim(), right: t.slice(idx).trim() }
  }

  const re = /[a-záéíóúñü][A-ZÁÉÍÓÚÑÜ]/gu
  let chosenIdx = -1
  let m
  while ((m = re.exec(t))) {
    const idx = m.index + 1
    const leftToken = t.slice(0, idx).split(/\s+/).pop() || ''
    const right = t.slice(idx)
    const rightHasMoreWords = /\s/.test(right.trim())
    const leftIsLowerWord = /^[a-záéíóúñü]{5,}$/u.test(leftToken)
    const leftIsTitleWord = /^[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]{3,}$/u.test(leftToken)
    if (leftIsLowerWord || (leftIsTitleWord && rightHasMoreWords)) chosenIdx = idx
  }
  if (chosenIdx < 0) return { left: t, right: '' }
  return { left: t.slice(0, chosenIdx).trim(), right: t.slice(chosenIdx).trim() }
}

function parseTextAfterRating(after) {
  const raw = String(after || '')
  const hadBullet = /^\s*[·•●]/.test(raw)
  const t = raw.replace(/^\s*[·•●]\s*/, '').trim()
  if (!t) return { category: '', nextName: '' }
  const glued = splitGluedPlaceBoundary(t)
  if (glued.right) return { category: glued.left, nextName: glued.right }
  if (hadBullet) return { category: t, nextName: '' }
  return { category: '', nextName: t }
}

/**
 * Listados ChatGPT/Cloro aplanados: "4.8Dahseo - Agencia SEO ★ 5.0Agencia …"
 * o dump de mapa: "EscobarNido Natural … ★ 5.0•Tienda de alimentos orgánicosEneldo…".
 */
export function splitStarRatedPlaceListings(t) {
  if (!t || typeof t !== 'string') return t
  if (!/[⭐★☆]|\d\.\d[A-ZÁÉÍÓÚÑÜ]/.test(t)) return t
  let s = normalizeLlmPlainText(t)
  s = s.replace(
    /([^\n])\s+(También miraría:|También vería:|También consideraría:|I would also look(?:\s+at)?:)/giu,
    '$1\n\n$2',
  )
  if (s.includes('\n\n')) {
    const chunks = s.split(/\n\n+/).map((chunk) => chunk.trim()).filter(Boolean)
    if (chunks.length > 1) {
      return chunks.map((chunk) => splitStarRatedPlaceListings(chunk)).join('\n\n')
    }
  }
  s = s.replace(/(\d\.\d)(?=[A-ZÁÉÍÓÚÑÜ][\p{L}])/gu, '$1 ')
  s = s.replace(/([⭐★☆]\s*\d(?:\.\d)?)\s*[•·●]\s*/gu, '$1 · ')

  if (!/[⭐★☆]\s*\d(?:\.\d)?/.test(s)) return s

  const parts = s.split(/([⭐★☆]\s*\d(?:\.\d)?)/)
  const blocks = []
  let pending = (parts[0] || '').trim()

  const takeGluedHead = (name) => {
    const { left, right } = splitGluedPlaceBoundary(name)
    if (left && right) {
      blocks.push(left)
      return right
    }
    return name
  }

  pending = takeGluedHead(pending)

  for (let i = 1; i < parts.length; i += 2) {
    const rating = parts[i]
    const { category, nextName } = parseTextAfterRating(parts[i + 1] || '')
    let name = pending.trim()
    if (!name && nextName && !category) {
      name = nextName
      pending = ''
      const line = `${name} ${rating}`.replace(/\s+/g, ' ').trim()
      blocks.push(line)
      continue
    }
    const extra = category ? ` · ${category.replace(/^[·•●]\s*/, '')}` : ''
    const line = `${name} ${rating}${extra}`.replace(/\s+/g, ' ').trim()
    if (name) blocks.push(line)
    else blocks.push(`${rating}${extra}`.replace(/\s+/g, ' ').trim())
    pending = takeGluedHead(nextName)
  }
  if (pending.trim()) blocks.push(pending.trim())

  return blocks.filter(Boolean).join('\n\n')
}

/**
 * Google AI Overview / Gemini a veces devuelven bloques sin espacio tras el punto o con
 * marcadores de cita "+1" pegados a la palabra siguiente (ej. "+2Estrategia", ".+1Dahseo").
 */
export function repairAggressiveLlmGlue(t) {
  if (!t || typeof t !== 'string') return t
  let s = normalizeLlmPlainText(t)
  // Citación numérica pegada a palabra (Reddit+1, enlace+2)
  s = s.replace(/([A-Za-zÀ-ÿ0-9])(\+\d{1,4})(?=\s|[,.;:!?\]⭐★☆]|$)/gu, '$1 $2')
  // Fuente pegada al nombre siguiente (RedditPeec, RedditOtterly)
  s = s.replace(
    /\b(Reddit|LinkedIn|Facebook|Twitter|YouTube|G2|Capterra|Trustpilot)([A-Z][a-zA-Z0-9.]{1,})/gu,
    '$1 $2',
  )
  // Signos de apertura españoles pegados (Reddit¿Conviene)
  s = s.replace(/([a-záéíóúñü0-9])([¿¡])/gu, '$1 $2')
  // Ratings / estrellas pegados (Reddit+1⭐⭐⭐Profound)
  s = s.replace(/(\+\d{1,4})([⭐★☆])/gu, '$1 $2')
  s = s.replace(/([A-Za-zÀ-ÿ0-9])([⭐★☆])/gu, '$1 $2')
  s = s.replace(/([⭐★☆]+)([A-Za-zÀ-ÿ])/gu, '$1 $2')
  // Enlace markdown pegado al texto (visibilidad en[He probado…])
  s = s.replace(/([a-záéíóúñü0-9])\[([^\]\n])/gu, '$1 [$2')
  // Etiquetas de fila ChatGPT (HerramientaOpinión sin mayúscula interna clara)
  s = s.replace(/(Herramienta)(Opinión|Considerada|Recomendada)/giu, '$1 $2')
  // Citación tras cierre de oración (populares.+1Dahseo)
  s = s.replace(/([.!?…])(\+\d{1,4})/gu, '$1 $2')
  // Citación numérica pegada a la siguiente palabra (+1Dahseo)
  s = s.replace(/(\+\d{1,4})([A-Za-zÀ-ÿ\u00C0-\u024F])/gu, '$1 $2')
  // Interrogación / cierre y mayúscula o apertura (digital?A día, plazo.¿Qué)
  s = s.replace(/([?])([A-ZÁÉÍÓÚÑÜ¿¡])/gu, '$1 $2')
  // Punto / cierre y signos de apertura españoles (plazo.¿Qué → plazo. ¿Qué)
  s = s.replace(/([.!?…])([¿¡])/gu, '$1 $2')
  // Cierre de oración y mayúscula sin espacio (…fin!Siguiente)
  // No partir abreviaturas de una letra (P.A., D.C., U.S.).
  s = s.replace(/(?<![A-Z])([.!?…])([A-ZÁÉÍÓÚÑÜÀÈÌÒÙ])/gu, '$1 $2')
  // Tras minúscula/dígito: ".Palabra" → ". Palabra" (medibles.Son, tecnológicas.Quantic)
  // No tocar abreviaturas de una letra (P.A., D.C., U.S.).
  s = s.replace(/([a-záéíóúñü]{2,}|[0-9])\.([A-ZÁÉÍÓÚÑÜ])/gu, '$1. $2')
  // Intro de lista numerada tras dos puntos (estratégico:1. → estratégico: 1.)
  s = s.replace(/([:;])(\d{1,2}\.)/gu, '$1 $2')
  s = s.replace(/([a-záéíóúñü])(:)(\d{1,2}\.)/gu, '$1$2 $3')
  // Etiqueta:Nombre (país:Dahseo, techo:Conecta361)
  s = s.replace(/([a-záéíóúñü])(:)([A-ZÁÉÍÓÚÑ0-9])/gu, '$1$2 $3')
  // Sigla de marketing + conector español pegado (SEOSi → SEO Si)
  s = s.replace(
    /\b(SEO|SEM|SEA|PPC|IA|UX|CRO|CRM)(Si|También|Para|Con|En|De|Y|Que|Cuando|Donde|Por)\b/giu,
    '$1 $2',
  )
  // TLD corto + palabra en español pegada (gub.uyPara → gub.uy Para)
  s = s.replace(/\.(uy|ar|es|mx|us|br|co|cl|pe)(Para|Este|Esto|Cuando|Después|Además|También|Durante|Según|Aunque)/giu, '.$1 $2')
  // ISO2 + conector pegado (UYPara, ESPara, …)
  s = s.replace(
    /\b(UY|AR|ES|US|BR|MX|CO|CL|PE|EC|BO|PY)(Para|Este|Esto|Cuando|Después|Además|También|Durante|Según|Aunque|Desde|Hacia|Hasta)\b/gu,
    '$1 $2'
  )
  // Rating pegado al nombre siguiente (4.8Dahseo / ★ 5.0Agencia)
  s = splitStarRatedPlaceListings(s)
  return s
}

const CHATGPT_CELL_STARTERS =
  'La|El|Los|Las|Fuerte|Buena|Buen|Aparece|Herramientas|Ideal|Considerada|Recomendada|Muy|Excelente|Enfoque|Diseñada|Limitado|Económica|Económico|Referencia|Mejor|Potente|Buen'

/** Separa celdas de tabla ChatGPT pegadas dentro de negrita (**ProfoundLa** → **Profound** La). */
export function repairChatGptBoldCellGlue(t) {
  if (!t || typeof t !== 'string') return t
  let s = normalizeLlmPlainText(t)
  const starter = CHATGPT_CELL_STARTERS
  s = s.replace(
    new RegExp(`\\*\\*([^*]*?(?:AI|\\.ai))(${starter})([^*]*)\\*\\*`, 'giu'),
    '**$1** $2$3',
  )
  s = s.replace(
    new RegExp(`\\*\\*([A-Za-z0-9][A-Za-z0-9.]{1,28})(${starter})([^*]*)\\*\\*`, 'gu'),
    '**$1** $2$3',
  )
  return s
}

/** Inserta saltos entre filas / encabezados cuando Cloro aplana tablas ChatGPT. */
export function normalizeChatGptTableRows(t) {
  if (!t || typeof t !== 'string') return t
  let s = normalizeLlmPlainText(t)
  s = splitStarRatedPlaceListings(s)
  s = s.replace(/\b(Herramienta)(Consenso|Ideal|Opinión|Ranking)/giu, '$1\n\n$2')
  s = s.replace(/(LATAM\?)\s*(?=\*\*[A-Za-zÁÉÍÓÚÑÜ])/gu, '$1\n\n')
  s = s.replace(/(\bReddit(?:\s+\+\d{1,4})?)\s+(?=\*\*[A-Za-zÁÉÍÓÚÑÜ])/giu, '$1\n\n')
  s = s.replace(/([⭐★☆][⭐★☆\s]*(?:\([^)]{0,120}\))?)\s+(?=\*\*[A-Za-zÁÉÍÓÚÑÜ])/gu, '$1\n\n')
  s = s.replace(/(#{1,6}\s+[^\n]+|Ranking según[^\n]{8,120})\s+(?=\*\*[A-Za-zÁÉÍÓÚÑÜ]|Herramienta)/giu, '$1\n\n')
  s = s.replace(/(^|\n\n)(Ranking según[^\n]{8,160})(?=\n|\s+\*\*|\s+Herramienta|$)/giu, '$1## $2\n\n')
  return s
}

/** Pipeline ChatGPT antes de párrafos / markdown. */
export function repairChatGptResponseForDisplay(raw) {
  let s = String(raw || '')
  if (!s) return ''
  for (let i = 0; i < 3; i += 1) {
    const next = repairChatGptBoldCellGlue(repairAggressiveLlmGlue(normalizeChatGptTableRows(s)))
    if (next === s) break
    s = next
  }
  return s
}

/**
 * Parte párrafos muy largos en bloques por oración (solo modo agresivo), sin trocear tras abreviaturas comunes.
 * @param {string} p
 * @returns {string[]}
 */
export function splitDenseParagraphIfNeeded(p) {
  const MIN_LEN = 520
  if (p.length < MIN_LEN) return [p]
  const { masked, placeholders } = maskProtectedAbbreviations(p)
  const protectedAbbr = /\b(Dr|Sr|Sra|Sres|Dra|Drs|Prof|Ing|Lic|Mr|Mrs|vs|etc|ej)\.(?=\s)/giu
  let work = masked
  const extraPlaceholders = []
  work = work.replace(protectedAbbr, (m) => {
    extraPlaceholders.push(m)
    return `__XABBR_${extraPlaceholders.length - 1}__`
  })
  const pieces = work
    .split(/(?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑÜ(¿])/u)
    .map((x) => x.trim())
    .filter(Boolean)
  const restored = pieces.map((chunk) =>
    unmaskProtectedAbbreviations(
      chunk.replace(/__XABBR_(\d+)__/g, (_, i) => extraPlaceholders[Number(i)] ?? ''),
      placeholders,
    ),
  )
  if (restored.length <= 1) return [p]
  const out = []
  let buf = ''
  const targetChunk = 360
  for (const part of restored) {
    const next = buf ? `${buf} ${part}` : part
    if (next.length >= targetChunk && buf) {
      out.push(buf)
      buf = part
    } else {
      buf = next
    }
  }
  if (buf) out.push(buf)
  return out.length > 1 ? out : [p]
}

/**
 * @param {string} raw
 * @param {{ aggressive?: boolean }} [options]
 * @returns {string[]}
 */
export function normalizeLlmResponseParagraphs(raw, options = {}) {
  const aggressive = options.aggressive === true
  if (!raw || typeof raw !== 'string') return []
  let t = normalizeLlmPlainText(raw).replace(/\r\n/g, '\n').trim()
  if (!t) return []

  // Leyenda Mapbox/OSM a veces queda pegada al párrafo ("…OpenStreetMap Valencia tiene…")
  t = t.replace(/\b(OpenStreetMap)\s+(?=[A-ZÁÉÍÓÚÑÌ][a-záéíóúñü])/gu, '$1\n\n')

  // Reglas base para todos los proveedores: separa encabezados/listas aunque vengan pegados.
  t = t.replace(/\s+(#{1,6}\s+)(?=\S)/gu, '\n\n$1')
  t = t.replace(/([.!?…])\s+(\d{1,2}[.)]\s+)(?=\S)/gu, '$1\n\n$2')
  // No partir "P.A. - Car Accident…" / "Inc. - Foo" (guion de título tras abreviatura).
  t = t.replace(/(?<![A-Z])([.!?…:])\s*([•\-–·]\s+)(?=\S)/gu, '$1\n\n$2')
  t = t.replace(/([.!?…])\s+(?=##\s+)/gu, '$1\n\n')

  if (aggressive) {
    t = repairAggressiveLlmGlue(t)

    // Medallas / emojis de ranking pegados al texto anterior (muy habitual en ChatGPT)
    t = t.replace(/([.!?…:;)])(\s*)([🥇🥈🥉🏆📍✅📌🔹▪️🔑])/gu, '$1\n\n$3')
    t = t.replace(/([.!?…:;)\]])\s*(⭐|★|☆)/gu, '$1\n\n$2')
    t = t.replace(/([^\n\s])([🥇🥈🥉🏆📍✅📌🔑])/gu, '$1\n\n$2')
    t = t.replace(/([^\n])\s+(\d{1,2}\.\s+\*\*)/gu, '$1\n\n$2')

    // Fin de oración / pregunta + ítem numerado "1." / "12."
    t = t.replace(/([.!?…])\s+(\d{1,2}\.\s+)(?=\S)/gu, '$1\n\n$2')

    // Sin punto antes: "...palabra 2. Siguiente sección"
    t = t.replace(/([^.\n!?…])\s+(\d{1,2}\.\s+)(?=\S)/gu, '$1\n\n$2')

    // Listas "1) ítem"
    t = t.replace(/([.!?…])\s+(\d{1,2}\)\s+)(?=\S)/gu, '$1\n\n$2')
    t = t.replace(/([^.\n!?…])\s+(\d{1,2}\)\s+)(?=\S)/gu, '$1\n\n$2')

    // Subsecciones "A. Título" (no confundir con EE. UU. ni "P. A.")
    t = t.replace(/([a-záéíóúñüàèìòù])\s+([A-Z]\.\s+)(?=\S)/gu, '$1\n\n$2')
    t = t.replace(/(?<![A-Z])([.!?…])\s+([A-Z]\.\s+)(?=\S)/gu, '$1\n\n$2')

    // Una sola línea larga: "1. … 2. …"
    if (!t.includes('\n')) {
      t = t.replace(/\s+(\d{1,2}\.\s+)(?=\S)/gu, '\n\n$1')
      t = t.replace(/\s+(\d{1,2}\)\s+)(?=\S)/gu, '\n\n$1')
    } else {
      t = t.replace(/\n(?=#{1,6}\s+)/g, '\n\n')
      t = t.replace(/\n(?=\d{1,2}\.\s)/g, '\n\n')
      t = t.replace(/\n(?=\d{1,2}\)\s)/g, '\n\n')
      // Letra suelta + punto (A. Título), no "U." de EE. UU.
      t = t.replace(/\n(?=[A-HJ-Z]\.\s+)/g, '\n\n')
      t = t.replace(/\n(?=\s*[•\-–·]\s)/g, '\n\n')
    }

    // Reunir firmas partidas "P.\n\nA." (efecto colateral de las reglas A. Título)
    t = t.replace(/\b([A-Z])\.\s*\n+\s*([A-Z])\./g, '$1. $2.')
  }

  const parts = t
    .split(/\n\n+/)
    .map((p) => p.trim())
    .filter(Boolean)

  if (parts.length === 0) return [t]
  return parts.flatMap((p) => {
    const chunk = aggressive ? repairAggressiveLlmGlue(p) : p
    return splitDenseParagraphIfNeeded(chunk)
  })
}

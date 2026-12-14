/**
 * Parser Markdown ligero para respuestas de LLM (modal de detalle de prompt).
 * Cubre lo habitual: encabezados, negritas/cursivas, links, listas, tablas y reglas horizontales.
 */

import {
  repairAggressiveLlmGlue,
  splitDenseParagraphIfNeeded,
  isAggressiveResponseFormatting,
  normalizeLlmResponseParagraphs,
  repairChatGptResponseForDisplay,
} from './llmResponseFormat.js'
import { prepareCloroLlmTextForDisplay, stripOrphanBulletLines, isVisuallyEmptyMarkdown } from './cloroEnrichedFormat.js'
import { separateGluedBrandInText } from './brandLiteralMatch.js'
import { variationHighlightRegexSource } from './brandLiteralMatch.js'
import { normalizeHostnameForFavicon } from './faviconUrl.js'

const HEADING_RE = /^(#{1,6})\s+(.+)$/
const UL_RE = /^[-*•–—·●▪◦∙・]\s+(.+)$/
const OL_RE = /^(\d{1,2})[.)]\s+(.+)$/
const HR_RE = /^(\*{3,}|-{3,}|_{3,})$/
const ORPHAN_BULLET_RE = /^[\u00a0\u200b\u200c\u200d\ufeff]*[-*•–—·●▪◦∙・][\u00a0\u200b\u200c\u200d\ufeff\s]*$/u

function splitTableCells(line) {
  const parts = []
  let buf = ''
  let inBold = false
  const src = String(line || '')
  for (let i = 0; i < src.length; i += 1) {
    if (src.startsWith('**', i)) {
      inBold = !inBold
      buf += '**'
      i += 1
      continue
    }
    if (src[i] === '|' && !inBold) {
      parts.push(buf.trim())
      buf = ''
      continue
    }
    buf += src[i]
  }
  parts.push(buf.trim())
  return parts.filter((c) => c.length > 0)
}

function repairBrokenMarkdown(t) {
  let s = String(t || '')
  // Negrita partida por salto de línea (**Otterly.\nAI**)
  // No unir si la línea siguiente empieza otro **item** (AI Mode / listas).
  for (let pass = 0; pass < 3; pass += 1) {
    const next = s.replace(/\*\*([^*\n|]+)\n(?!\*\*)([^*|\n][^|\n]*?)\*\*/g, '**$1$2**')
    if (next === s) break
    s = next
  }
  // Cierre huérfano "AI :**" → quitar marcadores sueltos
  s = s.replace(/\s+:\*\*(?=\s|$)/g, '')
  return s
}

function isTableSeparatorRow(trimmed) {
  if (!trimmed || !trimmed.includes('|')) return false
  const cells = trimmed.split('|').map((c) => c.trim()).filter(Boolean)
  if (cells.length < 2) return false
  return cells.every((c) => /^:?-{2,}:?$/.test(c))
}

function isTableRow(trimmed) {
  if (!trimmed || !trimmed.includes('|')) return false
  const cells = splitTableCells(trimmed)
  return cells.length >= 2 && !isTableSeparatorRow(trimmed)
}

/**
 * Si una fila tiene N× columnas del separador/cabecera, partirla en N filas.
 * Cubre tablas ChatGPT/Copilot pegadas en una sola línea sin romper celdas con espacios
 * ("Best pick", "ASICS Megablast").
 */
function splitOversizedTableRows(text) {
  const lines = String(text || '').split('\n')
  const out = []
  let expectedCols = null

  for (const line of lines) {
    const trimmed = line.trim()
    if (!trimmed) {
      expectedCols = null
      out.push(line)
      continue
    }
    if (isTableSeparatorRow(trimmed)) {
      expectedCols = splitTableCells(trimmed).length
      out.push(line)
      continue
    }
    if (isTableRow(trimmed)) {
      const cells = splitTableCells(trimmed)
      if (expectedCols == null) {
        expectedCols = cells.length
        out.push(line)
        continue
      }
      if (
        expectedCols >= 2 &&
        cells.length > expectedCols &&
        cells.length % expectedCols === 0
      ) {
        for (let i = 0; i < cells.length; i += expectedCols) {
          out.push(`| ${cells.slice(i, i + expectedCols).join(' | ')} |`)
        }
        continue
      }
      out.push(line)
      continue
    }
    expectedCols = null
    out.push(line)
  }
  return out.join('\n')
}

function normalizeMarkdownTables(t) {
  let s = t
  // Cabecera pegada al separador MD
  s = s.replace(/(\|[^|\n]+(?:\|[^|\n]+)+)\s+(?=-{3,}(?:\|-{3,})+)/g, '$1\n')
  s = s.replace(/([^\n|]+\|[^\n|]+(?:\|[^\n|]+)+)\s+(?=-{3,}(?:\|-{3,})+)/g, '$1\n')
  // Contenido pegado tras la fila separadora
  s = s.replace(/(-{3,}(?:\|-{3,})+)\s+(?=\S)/g, '$1\n')
  // Filas con pipe inicial pegadas: solo si el tramo izquierdo cierra en | y lo siguiente
  // empieza otra fila con |. No usar "palabra + pipes" — partía celdas ("Best pick").
  s = s.replace(/(\|(?:[^|\n]*\|)+)\s+(?=\|)/g, '$1\n')
  // Filas sin pipe inicial pegadas (Copilot): "Sí Otterly| US$ 29| Limitado"
  // No aplicar en líneas que ya empiezan con | (rompe "Car accidents" dentro de celdas).
  s = s.replace(
    /(^|\n)(?!\|)([^\n|]+\|[^|\n]+(?:\|[^\n|]+)+)\s+(?=[A-Za-z0-9*][^|\n]*\|[^|\n]+\|)/gm,
    '$1$2\n',
  )
  s = splitOversizedTableRows(s)
  // Línea con pipes en bloque aparte (no partir negrita abierta **…)
  s = s.replace(/([^\n])\n(?=[^\n|]+\|[^\n|]+(?:\|[^\n|]+)+)/g, (full, ch, idx, whole) => {
    const lineStart = whole.lastIndexOf('\n', idx - 1) + 1
    const prevLine = whole.slice(lineStart, idx + 1).trim()
    const boldMarkers = (prevLine.match(/\*\*/g) || []).length
    if (boldMarkers % 2 === 1) return `${ch}\n`
    return `${ch}\n\n`
  })
  return s
}

export function preprocessLlmMarkdownSource(raw, { aggressive = false } = {}) {
  let t = String(raw || '')
    .normalize('NFC')
    .replace(/\u00a0/g, ' ')
    .replace(/[\u200b-\u200d\ufeff]/g, '')
    .replace(/\r\n/g, '\n')
    .trim()
  if (!t) return ''

  if (aggressive) {
    for (let pass = 0; pass < 4; pass += 1) {
      const next = repairAggressiveLlmGlue(t)
      if (next === t) break
      t = next
    }
  }

  t = t.replace(/\s+(#{1,6}\s+)(?=\S)/gu, '\n\n$1')
  t = t.replace(/([.!?…])(#{1,6}\s+)/gu, '$1\n\n$2')
  t = t.replace(/([.!?…])\s+(\d{1,2}[.)]\s+)(?=\S)/gu, '$1\n\n$2')
  // No partir "P.A. - Car Accident…" (guion de título tras abreviatura).
  t = t.replace(/(?<![A-Z])([.!?…:])\s*([•\-–·]\s+)(?=\S)/gu, '$1\n\n$2')
  t = t.replace(/([.!?…])\s+(?=##\s+)/gu, '$1\n\n')

  // Líneas sueltas (ChatGPT/Gemini suelen usar \n simple entre ítems)
  t = t.replace(/\n(?=\d{1,2}\.\s+\S)/g, '\n\n')
  t = t.replace(/\n(?=[-*•–·]\s+\S)/g, '\n\n')
  t = t.replace(/\n(?=#{1,6}\s)/g, '\n\n')
  t = t.replace(/\n(?=\*\*[A-ZÁÉÍÓÚÑÜ])/gu, '\n\n')

  if (aggressive) {
    t = t.replace(/([.!?…:;)])(\s*)([🥇🥈🥉🏆📍✅📌🔹▪️🔑])/gu, '$1\n\n$3')
    t = t.replace(/([.!?…:;)\]])\s*(⭐|★|☆)/gu, '$1\n\n$2')
    t = t.replace(/([^\n\s])([🥇🥈🥉🏆📍✅📌🔑])/gu, '$1\n\n$2')
    t = t.replace(/([^\n])\s+(\d{1,2}\.\s+\*\*)/gu, '$1\n\n$2')
    t = t.replace(/([.!?…])\s+(\d{1,2}\.\s+)(?=\S)/gu, '$1\n\n$2')
    t = t.replace(/([^.\n!?…])\s+(\d{1,2}\.\s+)(?=\S)/gu, '$1\n\n$2')
    t = t.replace(/([.!?…])\s+(\d{1,2}\)\s+)(?=\S)/gu, '$1\n\n$2')
    t = t.replace(/([^.\n!?…])\s+(\d{1,2}\)\s+)(?=\S)/gu, '$1\n\n$2')
    t = t.replace(/([a-záéíóúñüàèìòù])\s+([A-Z]\.\s+)(?=\S)/gu, '$1\n\n$2')
    t = t.replace(/(?<![A-Z])([.!?…])\s+([A-Z]\.\s+)(?=\S)/gu, '$1\n\n$2')

    if (!t.includes('\n')) {
      t = t.replace(/\s+(\d{1,2}\.\s+)(?=\S)/gu, '\n\n$1')
      t = t.replace(/\s+(\d{1,2}\)\s+)(?=\S)/gu, '\n\n$1')
    } else {
      t = t.replace(/\n(?=#{1,6}\s+)/g, '\n\n')
      t = t.replace(/\n(?=\d{1,2}\.\s)/g, '\n\n')
      t = t.replace(/\n(?=\d{1,2}\)\s)/g, '\n\n')
      t = t.replace(/\n(?=[A-HJ-Z]\.\s+)/g, '\n\n')
      t = t.replace(/\n(?=\s*[•\-–·]\s)/g, '\n\n')
    }
    t = t.replace(/\b([A-Z])\.\s*\n+\s*([A-Z])\./g, '$1. $2.')
  }

  // Reparar markdown roto antes/después de normalizar tablas
  t = repairBrokenMarkdown(t)

  // Filas de tabla en líneas propias (Copilot / ChatGPT)
  t = normalizeMarkdownTables(t)
  t = repairBrokenMarkdown(t)

  if (aggressive) {
    const parts = t
      .split(/\n\n+/)
      .map((p) => p.trim())
      .filter(Boolean)
    t = parts.flatMap((p) => splitDenseParagraphIfNeeded(p)).join('\n\n')
  }

  return t
}

/** Texto markdown listo para modal / preview (misma pipeline). */
export function prepareLlmMarkdownForDisplay(raw, { provider, extracts, variations } = {}) {
  let sanitized = prepareCloroLlmTextForDisplay(raw, { provider, extracts })
  sanitized = separateGluedBrandInText(sanitized, variations)
  const pv = String(provider || '').toLowerCase()
  if (pv === 'chatgpt') {
    sanitized = repairChatGptResponseForDisplay(sanitized)
    if (sanitized.includes('|')) {
      sanitized = normalizeMarkdownTables(repairBrokenMarkdown(sanitized))
    }
  }
  const aggressive = isAggressiveResponseFormatting(provider)
  const paragraphs = normalizeLlmResponseParagraphs(sanitized, { aggressive })
  let out = preprocessLlmMarkdownSource(paragraphs.join('\n\n'), { aggressive: false })
  if (pv === 'aimode' || pv === 'aioverview' || pv === 'ai_mode') {
    out = stripOrphanBulletLines(out)
  }
  return out
}

function skipBlankLines(lines, index) {
  let i = index
  while (i < lines.length && !lines[i].trim()) i += 1
  return i
}

export function parseLlmMarkdownBlocks(source) {
  const lines = String(source || '').split('\n')
  const blocks = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    const trimmed = line.trim()
    if (!trimmed) {
      i += 1
      continue
    }

    if (HR_RE.test(trimmed)) {
      blocks.push({ type: 'hr' })
      i += 1
      continue
    }

    // Viñeta sola (o solo espacios invisibles): no crear párrafo/lista vacía.
    if (ORPHAN_BULLET_RE.test(trimmed) || isVisuallyEmptyMarkdown(trimmed)) {
      i += 1
      continue
    }

    const heading = trimmed.match(HEADING_RE)
    if (heading) {
      blocks.push({ type: 'heading', level: heading[1].length, text: heading[2].trim() })
      i += 1
      continue
    }

    if (isTableSeparatorRow(trimmed)) {
      i += 1
      continue
    }

    if (isTableRow(trimmed)) {
      const header = splitTableCells(trimmed)
      i += 1
      i = skipBlankLines(lines, i)
      if (i < lines.length && isTableSeparatorRow(lines[i].trim())) {
        i += 1
      }
      const rows = []
      while (i < lines.length) {
        i = skipBlankLines(lines, i)
        if (i >= lines.length) break
        const rowLine = lines[i].trim()
        if (!isTableRow(rowLine)) break
        rows.push(splitTableCells(rowLine))
        i += 1
      }
      blocks.push({ type: 'table', header, rows })
      continue
    }

    if (UL_RE.test(trimmed)) {
      const items = []
      while (i < lines.length) {
        const ul = lines[i].trim().match(UL_RE)
        if (!ul) break
        const item = ul[1].trim()
        if (!isVisuallyEmptyMarkdown(item)) items.push(item)
        i += 1
      }
      if (items.length) blocks.push({ type: 'ul', items })
      continue
    }

    if (OL_RE.test(trimmed)) {
      const items = []
      while (i < lines.length) {
        const ol = lines[i].trim().match(OL_RE)
        if (!ol) break
        const item = ol[2].trim()
        if (!isVisuallyEmptyMarkdown(item)) items.push(item)
        i += 1
      }
      if (items.length) blocks.push({ type: 'ol', items })
      continue
    }

    const paraLines = [trimmed]
    i += 1
    while (i < lines.length) {
      const next = lines[i].trim()
      if (!next) break
      if (
        HEADING_RE.test(next) ||
        HR_RE.test(next) ||
        UL_RE.test(next) ||
        OL_RE.test(next) ||
        isTableRow(next)
      ) {
        break
      }
      paraLines.push(next)
      i += 1
    }
    blocks.push({ type: 'p', text: paraLines.join('\n') })
  }

  return blocks
}

function decorateCitationMarkersInText(text) {
  return String(text || '')
    .replace(/([A-Za-zÀ-ÿ0-9])(\+\d{1,4})(?=\s|[,.;:!?\]]|$)/gu, '$1 \u0000CIT:$2\u0000')
    .replace(/(^|\s)(\+\d{1,4})(?=\s|[,.;:!?)]|$)/gm, '$1\u0000CIT:$2\u0000')
}

const MAX_LINK_HREF_LEN = 2048
const MAX_TABLE_ROWS = 80
const MAX_BLOCKS_RENDER = 400

/**
 * Hostname limpio para pills de cita (siempre dominio, nunca la URL completa).
 */
export function linkHostname(href) {
  try {
    const host = new URL(String(href || '').trim()).hostname || ''
    return host.replace(/^www\./i, '')
  } catch {
    return ''
  }
}

/**
 * Etiqueta corta para links: nunca mostrar la URL completa como texto visible.
 */
export function shortLinkLabel(text, href) {
  const rawText = String(text || '').trim()
  const host = linkHostname(href)
  const rawHref = String(href || '').trim()

  if (!rawText || /^https?:\/\//i.test(rawText) || rawText === rawHref) {
    return host || (rawText ? rawText.slice(0, 48) : 'link')
  }

  const stripped = rawText.replace(/^https?:\/\//i, '').replace(/^www\./i, '')
  if (host && (stripped === host || stripped.startsWith(`${host}/`))) {
    return host
  }

  if (rawText.length > 64 && /[/.]/.test(rawText)) {
    return host || rawText.slice(0, 48)
  }

  return rawText
}

function consumePlainTextRun(src, start) {
  const rest = src.slice(start)
  const next = rest.search(/[\[*`]|https?:\/\/|\u0000CIT:|_(?=[^_\n]+_)/)
  if (next === -1) return { text: rest, nextIndex: src.length }
  if (next === 0) return { text: '', nextIndex: start }
  return { text: rest.slice(0, next), nextIndex: start + next }
}

function consumeBracketLiteral(src, start) {
  const close = src.indexOf(']', start + 1)
  if (close === -1) {
    return { text: src.slice(start), nextIndex: src.length }
  }
  if (src[close + 1] !== '(') {
    return { text: src.slice(start, close + 1), nextIndex: close + 1 }
  }
  const closeParen = src.indexOf(')', close + 2)
  if (closeParen === -1) {
    return { text: src.slice(start, close + 1), nextIndex: close + 1 }
  }
  return { text: src.slice(start, closeParen + 1), nextIndex: closeParen + 1 }
}

export function tokenizeInlineMarkdown(text) {
  const src = decorateCitationMarkersInText(text)
  const tokens = []
  let i = 0

  const pushText = (value) => {
    if (!value) return
    const prev = tokens[tokens.length - 1]
    if (prev?.type === 'text') {
      prev.value += value
      return
    }
    tokens.push({ type: 'text', value })
  }

  while (i < src.length) {
    if (src.startsWith('\u0000CIT:', i)) {
      const end = src.indexOf('\u0000', i + 5)
      if (end === -1) {
        const run = consumePlainTextRun(src, i)
        pushText(run.text || src[i])
        i = run.nextIndex > i ? run.nextIndex : i + 1
        continue
      }
      tokens.push({ type: 'cite', value: src.slice(i + 5, end) })
      i = end + 1
      continue
    }

    // Permite un nivel de corchetes anidados y título opcional: [text](url "title")
    const link = src
      .slice(i)
      .match(/^\[((?:[^\[\]]|\[[^\]]*\])*)\]\(\s*([^)\s]+)(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)/)
    if (link) {
      const href = link[2]
      if (/^data:/i.test(href) || href.length > MAX_LINK_HREF_LEN) {
        pushText(link[1] || link[0])
        i += link[0].length
        continue
      }
      const original = String(link[1] || '').trim()
      const host = linkHostname(href) || shortLinkLabel(original, href)
      tokens.push({ type: 'link', text: host, title: original, href })
      i += link[0].length
      continue
    }

    const autolink = src.slice(i).match(/^(https?:\/\/[^\s<>()[\]"']+)/)
    if (autolink) {
      const href = autolink[1]
      if (/^data:/i.test(href) || href.length > MAX_LINK_HREF_LEN) {
        pushText(href.slice(0, MAX_LINK_HREF_LEN))
        i += autolink[0].length
        continue
      }
      const host = linkHostname(href) || shortLinkLabel(href, href)
      tokens.push({ type: 'link', text: host, title: '', href })
      i += autolink[0].length
      continue
    }

    // Negrita cerrada
    const bold = src.slice(i).match(/^\*\*([^*]+)\*\*/)
    if (bold) {
      tokens.push({ type: 'bold', value: bold[1] })
      i += bold[0].length
      continue
    }

    // Negrita sin cierre: nombre Title Case (no absorber el siguiente **ítem)
    const boldOpenName = src
      .slice(i)
      .match(
        /^\*\*([A-ZÁÉÍÓÚÑÜ][A-Za-zÁÉÍÓÚÑÜ0-9.&'’+/-]*(?:\s+[A-ZÁÉÍÓÚÑÜ][A-Za-zÁÉÍÓÚÑÜ0-9.&'’+/-]*){0,6})(?=\s*[:：]?(?:\s|$|\n|[.,;!?()]|\*\*))/,
      )
    if (boldOpenName && boldOpenName[1]) {
      tokens.push({ type: 'bold', value: boldOpenName[1] })
      i += 2 + boldOpenName[1].length
      continue
    }

    // Resto de línea con un solo ** de apertura (sin otro ** después)
    if (src.startsWith('**', i)) {
      const after = src.slice(i + 2)
      const nl = after.search(/\n/)
      const lineRest = nl === -1 ? after : after.slice(0, nl)
      if (lineRest && !lineRest.includes('**')) {
        tokens.push({ type: 'bold', value: lineRest })
        i += 2 + lineRest.length
        continue
      }
      // ** literales sueltos (AI Mode): no pintarlos
      i += 2
      continue
    }

    const underscoreItalic = src.slice(i).match(/^_([^_\n]+)_/)
    if (underscoreItalic) {
      tokens.push({ type: 'italic', value: underscoreItalic[1] })
      i += underscoreItalic[0].length
      continue
    }

    // Cierre * no puede ser el primer * de un ** (si no, *texto\n**Bold deja ** literal)
    const italic = src.slice(i).match(/^\*([^*\n]+)\*(?!\*)/)
    if (italic) {
      tokens.push({ type: 'italic', value: italic[1] })
      i += italic[0].length
      continue
    }

    const code = src.slice(i).match(/^`([^`]+)`/)
    if (code) {
      tokens.push({ type: 'code', value: code[1] })
      i += code[0].length
      continue
    }

    if (src[i] === '[') {
      const chunk = consumeBracketLiteral(src, i)
      pushText(chunk.text)
      i = chunk.nextIndex > i ? chunk.nextIndex : i + 1
      continue
    }

    if (src[i] === '*') {
      let j = i + 1
      while (j < src.length && src[j] === '*') j += 1
      pushText(src.slice(i, j))
      i = j
      continue
    }

    if (src[i] === '`') {
      const close = src.indexOf('`', i + 1)
      if (close === -1) {
        pushText(src.slice(i))
        break
      }
      pushText(src.slice(i, close + 1))
      i = close + 1
      continue
    }

    const run = consumePlainTextRun(src, i)
    if (run.text) pushText(run.text)
    i = run.nextIndex > i ? run.nextIndex : i + 1
  }

  return tokens
}

export function splitBrandHighlightParts(text, variations) {
  const input = String(text || '')
  if (!input) return ['']
  if (!Array.isArray(variations) || variations.length === 0) return [input]

  const sorted = [...variations].filter(Boolean).sort((a, b) => b.length - a.length)
  let parts = [input]

  for (const variation of sorted) {
    const src = variationHighlightRegexSource(variation)
    if (!src) continue
    const re = new RegExp(`(${src})`, 'gi')
    const next = []
    for (const chunk of parts) {
      if (typeof chunk !== 'string') {
        next.push(chunk)
        continue
      }
      let last = 0
      re.lastIndex = 0
      let m
      while ((m = re.exec(chunk))) {
        if (m.index > last) next.push(chunk.slice(last, m.index))
        next.push({ type: 'brand', value: m[1] })
        last = m.index + m[0].length
        if (m[0].length === 0) {
          re.lastIndex += 1
          if (re.lastIndex > chunk.length) break
        }
      }
      if (last < chunk.length) next.push(chunk.slice(last))
    }
    parts = next.length ? next : parts
  }

  return parts.length ? parts : [input]
}

/**
 * Separa menciones de todas las marcas conocidas.
 * Cada marca admite `{ name, domain, isOwnBrand, aliases }`.
 */
export function splitBrandMentionParts(text, brands) {
  const input = String(text || '')
  if (!input) return ['']
  if (!Array.isArray(brands) || brands.length === 0) return [input]

  const aliases = []
  const seen = new Set()
  for (const brand of brands) {
    if (!brand || typeof brand !== 'object') continue
    const candidates = [
      brand.name,
      ...(Array.isArray(brand.aliases) ? brand.aliases : []),
    ]
    for (const candidate of candidates) {
      const alias = String(candidate || '').trim()
      const key = alias.toLocaleLowerCase()
      if (!alias || seen.has(key)) continue
      seen.add(key)
      aliases.push({ alias, brand })
    }
  }
  aliases.sort((a, b) => b.alias.length - a.alias.length)

  let parts = [input]
  for (const { alias, brand } of aliases) {
    const src = variationHighlightRegexSource(alias)
    if (!src) continue
    const re = new RegExp(`(${src})`, 'gi')
    const next = []
    for (const chunk of parts) {
      if (typeof chunk !== 'string') {
        next.push(chunk)
        continue
      }
      let last = 0
      re.lastIndex = 0
      let match
      while ((match = re.exec(chunk))) {
        if (match.index > last) next.push(chunk.slice(last, match.index))
        next.push({
          type: 'brand',
          value: match[1],
          name: brand.name,
          domain: brand.domain || null,
          isOwnBrand: Boolean(brand.isOwnBrand),
        })
        last = match.index + match[0].length
        if (match[0].length === 0) re.lastIndex += 1
      }
      if (last < chunk.length) next.push(chunk.slice(last))
    }
    parts = next.length ? next : parts
  }

  return parts.length ? parts : [input]
}

/**
 * Un enlace a la web de la marca propia sigue siendo una mención de marca.
 * Se resuelve antes de convertir todos los links en píldoras genéricas de fuente.
 */
export function ownBrandForLink(link, brands) {
  if (!link || !Array.isArray(brands)) return null
  const hrefHost = normalizeHostnameForFavicon(link.href)
  const visibleText = [link.title, link.text].filter(Boolean).join(' ')
  const ownBrands = brands.filter((brand) => brand?.isOwnBrand)

  for (const brand of ownBrands) {
    const candidates = [
      brand.domain,
      brand.name,
      ...(Array.isArray(brand.aliases) ? brand.aliases : []),
    ]
      .map((value) => String(value || '').trim())
      .filter(Boolean)

    if (hrefHost) {
      const domains = candidates.map(normalizeHostnameForFavicon).filter((value) => value.includes('.'))
      if (domains.some((domain) => hrefHost === domain || hrefHost.endsWith(`.${domain}`))) return brand
    }

    for (const candidate of candidates) {
      const source = variationHighlightRegexSource(candidate)
      if (source && new RegExp(source, 'i').test(visibleText)) return brand
    }
  }
  return null
}

function escapeHtmlLite(s) {
  return String(s || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function brandHighlightHtml(text, variations) {
  const parts = splitBrandHighlightParts(text, variations)
  return parts
    .map((part) => {
      if (typeof part === 'string') return escapeHtmlLite(part)
      if (part?.type === 'brand') {
        return `<mark class="bg-amber-200 text-crece-ink rounded px-0.5 font-medium">${escapeHtmlLite(part.value)}</mark>`
      }
      return ''
    })
    .join('')
}

/** HTML inline para vista previa en tabla (negritas, links, marcas). */
export function inlineMarkdownPreviewHtml(text, variations = []) {
  const tokens = tokenizeInlineMarkdown(String(text || '').replace(/\s+/g, ' ').trim())
  return tokens
    .map((token) => {
      if (token.type === 'text') return brandHighlightHtml(token.value, variations)
      if (token.type === 'bold') {
        return `<strong class="font-semibold">${brandHighlightHtml(token.value, variations)}</strong>`
      }
      if (token.type === 'italic') {
        return `<em>${brandHighlightHtml(token.value, variations)}</em>`
      }
      if (token.type === 'code') {
        return `<code class="rounded bg-gray-100 px-0.5 text-[0.92em]">${escapeHtmlLite(token.value)}</code>`
      }
      if (token.type === 'cite') {
        return `<sup class="text-[0.65em] text-zinc-500">${escapeHtmlLite(token.value)}</sup>`
      }
      if (token.type === 'link') {
        const label = brandHighlightHtml(token.text, variations)
        return `<span class="text-emerald-800 underline decoration-emerald-700/40">${label}</span>`
      }
      return ''
    })
    .join('')
}

function clipPreviewText(text, maxLen) {
  const t = String(text || '').replace(/\s+/g, ' ').trim()
  if (!t) return ''
  if (t.length <= maxLen) return t
  let cut = maxLen
  const lastOpen = t.lastIndexOf('**', cut)
  if (lastOpen > 0) {
    const nextClose = t.indexOf('**', lastOpen + 2)
    if (nextClose === -1 || nextClose > cut) cut = lastOpen
  }
  const clipped = t.slice(0, cut).trimEnd()
  return clipped.length > 0 ? `${clipped}…` : `${t.slice(0, maxLen).trimEnd()}…`
}

function flattenForPreview(prepared) {
  return prepared
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^\s*[-|:\s]{3,}\s*$/gm, '')
    .replace(/^\s*[-*•–·]\s+/gm, '')
    .replace(/\|/g, ' · ')
    .replace(/\n+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

/** Vista previa con estilo markdown para filas de la tabla de prompts. */
export function llmResponsePreviewHtml(raw, { provider, extracts, variations = [], maxLen = 240 } = {}) {
  const prepared = prepareLlmMarkdownForDisplay(raw, { provider, extracts, variations })
  const flat = flattenForPreview(prepared)
  if (!flat) return '—'
  const html = inlineMarkdownPreviewHtml(clipPreviewText(flat, maxLen), variations)
  return html.trim() ? html : inlineMarkdownPreviewHtml(flat.slice(0, maxLen), variations)
}

export { MAX_BLOCKS_RENDER, MAX_TABLE_ROWS }

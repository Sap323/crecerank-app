/** Coloca un prompt del corpus en el primer hueco vacío. No pisa un texto ya escrito. */
export function applyCorpusPrompt(lines, text, maxSlots) {
  const value = (text || '').trim()
  if (!value) return { lines, placed: false }
  const cap = Math.max(1, maxSlots || lines.length || 1)
  const next = lines.slice(0, cap).map((line) => ({ ...line }))
  while (next.length < cap) next.push({ text: '', included: true, promptSet: 'primary' })
  if (next.some((line) => (line.text || '').trim() === value)) {
    return { lines: next, placed: true }
  }
  const empty = next.findIndex((line) => !(line.text || '').trim())
  if (empty < 0) return { lines: next, placed: false }
  next[empty] = { ...next[empty], text: value, included: true, promptSet: 'primary' }
  return { lines: next, placed: true }
}

/**
 * Texto buscable de una fuente, sin parámetros utm_*.
 * `utm_medium` no debe hacer que un dominio coincida al buscar "medium".
 */
export function stripUtmForSearch(value) {
  return String(value || '')
    .replace(/(?:[?#&]|&amp;)utm_[^=?#&\s]*(?:=[^?#&\s]*)?/gi, '')
    .replace(/(?:^|\s)utm_[a-z0-9_]+(?:=[^\s?#&]*)?/gi, ' ')
    .replace(/[?&](?=\s|$)/g, '')
}

export function textIncludesSourceQuery(text, q) {
  const needle = (q || '').trim().toLowerCase()
  if (!needle) return true
  return stripUtmForSearch(text).toLowerCase().includes(needle)
}

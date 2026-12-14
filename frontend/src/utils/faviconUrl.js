/**
 * Favicons de competidores / marcas vía servicios públicos (sin API key).
 * Varias URLs de respaldo porque s2 a veces devuelve icono genérico o falla según el host.
 */

/**
 * Host limpio para parámetros `domain` / favicon (sin protocolo, path, puerto, www).
 * @param {unknown} input — hostname, URL completa o vacío
 * @returns {string}
 */
export function normalizeHostnameForFavicon(input) {
  if (input == null || input === '') return ''
  const s0 = String(input).trim()
  if (!s0 || /\s/.test(s0)) return ''
  try {
    const hasProto = /^https?:\/\//i.test(s0)
    const forParse = hasProto ? s0 : /^\/\//.test(s0) ? `https:${s0}` : `https://${s0.split('/')[0]}`
    const u = new URL(forParse)
    let h = (u.hostname || '').replace(/^www\./i, '')
    const noPort = h.split(':')[0]
    if (!noPort || noPort.length > 253) return ''
    return noPort.toLowerCase()
  } catch {
    return ''
  }
}

/**
 * CDNs primero. El icono del propio sitio va al final: `/apple-touch-icon.png` responde
 * 404 en la mayoría de los dominios y, si es el primer intento, el navegador se queda
 * con la imagen rota y no llega a mostrar un respaldo.
 * @param {unknown} hostname
 * @param {number} [size]
 * @returns {string[]}
 */
export function faviconCandidateUrlsForHost(hostname, size = 32) {
  const cdn = faviconCdnUrlsForHost(hostname, size)
  if (!cdn.length) return []
  const h = normalizeHostnameForFavicon(hostname)
  const pageUrl = `https://${h}/`
  return [...cdn, `${pageUrl}favicon.ico`, `${pageUrl}apple-touch-icon.png`]
}

/** @deprecated prefer normalizeHostnameForFavicon + faviconCandidateUrlsForHost */
export function hostnameFromBrandUrl(url) {
  return normalizeHostnameForFavicon(url) || ''
}

/**
 * Solo CDNs. No pega al sitio de la marca: esos pedidos se cuelgan y frenan listas largas.
 * @param {unknown} hostname
 * @param {number} [size]
 * @returns {string[]}
 */
export function faviconCdnUrlsForHost(hostname, size = 32) {
  const h = normalizeHostnameForFavicon(hostname)
  if (!h) return []
  const sz = Number(size) > 0 ? Math.min(128, Math.round(Number(size))) : 32
  const pageUrl = `https://${h}/`
  return [
    `https://www.google.com/s2/favicons?domain=${encodeURIComponent(h)}&sz=${sz}`,
    `https://t2.gstatic.com/faviconV2?client=SOCIAL&type=FAVICON&fallback_opts=TYPE,SIZE,URL&url=${encodeURIComponent(pageUrl)}&size=${sz}`,
    `https://icons.duckduckgo.com/ip3/${encodeURIComponent(h)}.ico`,
  ]
}

export function faviconUrlForHostname(hostname, size = 64) {
  const h = normalizeHostnameForFavicon(hostname)
  if (!h) return ''
  const sz = Number(size) > 0 ? Math.min(128, Math.round(Number(size))) : 64
  return `https://www.google.com/s2/favicons?domain=${encodeURIComponent(h)}&sz=${sz}`
}

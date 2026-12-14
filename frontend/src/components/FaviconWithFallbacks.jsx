import { useEffect, useMemo, useRef, useState } from 'react'
import { faviconCandidateUrlsForHost, faviconCdnUrlsForHost } from '../utils/faviconUrl.js'

const LOAD_TIMEOUT_MS = 4000

/**
 * Prueba varias URLs de favicon. El icono queda invisible hasta que carga:
 * un 404 no muestra la imagen rota, y un origen que no responde pasa al siguiente.
 */
export default function FaviconWithFallbacks({
  hostOrUrl,
  size = 32,
  className = '',
  imgClassName = '',
  fallback = null,
  referrerPolicy = 'no-referrer',
  sources = 'full',
  title,
}) {
  const [idx, setIdx] = useState(0)
  const [dead, setDead] = useState(false)
  const [loadedSrc, setLoadedSrc] = useState('')
  const [prevHost, setPrevHost] = useState(hostOrUrl)

  if (prevHost !== hostOrUrl) {
    setPrevHost(hostOrUrl)
    setIdx(0)
    setDead(false)
    setLoadedSrc('')
  }

  // Pedir una imagen mayor que su tamaño visual evita ampliar favicons de 16–20 px
  // en pantallas de alta densidad.
  const requestedSize = Math.min(128, Math.max(64, Math.round(Number(size) * 3) || 64))
  const urls = useMemo(
    () =>
      (sources === 'cdn' ? faviconCdnUrlsForHost : faviconCandidateUrlsForHost)(
        hostOrUrl,
        requestedSize,
      ),
    [hostOrUrl, requestedSize, sources],
  )

  const src = !dead && urls.length ? urls[Math.min(idx, urls.length - 1)] : ''
  const srcRef = useRef(src)
  srcRef.current = src

  useEffect(() => {
    if (!src || loadedSrc === src) return undefined
    const expected = src
    const timer = window.setTimeout(() => {
      if (srcRef.current !== expected) return
      if (idx + 1 < urls.length) setIdx(idx + 1)
      else setDead(true)
    }, LOAD_TIMEOUT_MS)
    return () => window.clearTimeout(timer)
  }, [src, loadedSrc, idx, urls.length])

  if (!src) {
    return fallback ? (
      <span className={className} title={title}>
        {fallback}
      </span>
    ) : null
  }

  const visible = loadedSrc === src

  function giveUpOn(failedSrc) {
    if (srcRef.current !== failedSrc) return
    if (idx + 1 < urls.length) setIdx(idx + 1)
    else setDead(true)
  }

  return (
    <span className={`relative ${className}`} title={title}>
      {visible ? null : fallback}
      <img
        key={src}
        src={src}
        alt=""
        width={size}
        height={size}
        className={
          visible
            ? imgClassName
            : `pointer-events-none absolute inset-0 h-full w-full opacity-0 ${imgClassName}`
        }
        decoding="async"
        referrerPolicy={referrerPolicy}
        onLoad={() => {
          if (srcRef.current !== src) return
          setLoadedSrc(src)
        }}
        onError={() => giveUpOn(src)}
      />
    </span>
  )
}

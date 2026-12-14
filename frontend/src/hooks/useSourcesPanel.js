import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { getSources } from '../api'
import { readScanBundle, writeScanBundlePatch } from '../utils/scanBundleCache.js'
import { readPersistedSources, writePersistedSources } from '../utils/sourcesPanelPersist.js'

function sourcesPayloadHasRows(d) {
  return (
    (Array.isArray(d?.sources) && d.sources.length > 0) ||
    (Array.isArray(d?.by_prompt) && d.by_prompt.length > 0)
  )
}

function readCachedSourcesPayload(normalizedScanId, providerCacheKey = '__all__') {
  if (normalizedScanId === undefined) return null
  const fromMemory = readScanBundle(normalizedScanId, providerCacheKey)?.sources
  const fromSession = readPersistedSources(normalizedScanId, fromMemory?.cache_token, providerCacheKey)
  const initial = fromMemory || fromSession
  if (sourcesPayloadHasRows(initial)) return initial
  return null
}

function sourcesNeedPoll(d, reloadToken = 0, polls = 0) {
  if (d?.brand_mentions_pending) return true
  // Con filas ya visibles no pollar rebuilding: el listado stale es usable y el bucle tumba la RAM.
  if (d?.sources_rebuilding && !sourcesPayloadHasRows(d)) return true
  const token = String(reloadToken || '')
  if (!sourcesPayloadHasRows(d) && (token.includes(':live:') || token.endsWith(':0'))) return true
  if (!sourcesPayloadHasRows(d) && token.includes(':done:') && polls < 8) return true
  return false
}

/**
 * Carga GET /dashboard/sources con la misma estrategia que la página Fuentes:
 * sessionStorage + memoria, revalidación en background, polling si sources_rebuilding
 * o si aún se está detectando si la marca aparece en cada fuente.
 *
 * @param {string|null|undefined} scanId
 * @param {number|string} reloadToken
 * @param {string} providerCacheKey
 */
export function useSourcesPanel(scanId, reloadToken = 0, providerCacheKey = '__all__') {
  const ready = scanId !== undefined
  const normalizedScanId = ready ? scanId || null : undefined

  const [payload, setPayload] = useState(() =>
    ready ? readCachedSourcesPayload(normalizedScanId, providerCacheKey) : null,
  )
  const [loading, setLoading] = useState(() => {
    if (!ready) return true
    return readCachedSourcesPayload(normalizedScanId, providerCacheKey) == null
  })

  const applyPayload = useCallback(
    (d) => {
      if (!d || normalizedScanId === undefined) return
      setPayload(d)
      const waiting = !sourcesPayloadHasRows(d) && Boolean(d?.sources_rebuilding || d?.brand_mentions_pending)
      if (!waiting) setLoading(false)
      writeScanBundlePatch(normalizedScanId, { sources: d }, providerCacheKey)
      if (d.cache_token) {
        writePersistedSources(normalizedScanId, d.cache_token, d, providerCacheKey)
      }
    },
    [normalizedScanId, providerCacheKey],
  )

  const applyPayloadRef = useRef(applyPayload)
  applyPayloadRef.current = applyPayload

  useLayoutEffect(() => {
    if (!ready) {
      setLoading(true)
      return
    }
    const initial = readCachedSourcesPayload(normalizedScanId, providerCacheKey)
    if (initial) {
      setPayload(initial)
      setLoading(false)
    }
  }, [ready, normalizedScanId, reloadToken, providerCacheKey])

  useEffect(() => {
    if (!ready) return undefined

    let cancelled = false
    let timeoutId = null
    let polls = 0
    const maxPolls = 80
    const pollDelayMs = 3500

    const doPoll = async () => {
      if (cancelled) return
      polls += 1
      try {
        const d = await getSources(normalizedScanId, providerCacheKey)
        if (cancelled) return
        applyPayloadRef.current(d)
        if (sourcesNeedPoll(d, reloadToken, polls) && polls < maxPolls) {
          timeoutId = window.setTimeout(doPoll, pollDelayMs)
        }
      } catch {
        if (!cancelled && polls < maxPolls) {
          timeoutId = window.setTimeout(doPoll, Math.min(pollDelayMs * 2, 12000))
        }
      }
    }

    const hasCached = Boolean(readCachedSourcesPayload(normalizedScanId, providerCacheKey))

    if (!hasCached) setLoading(true)

    ;(async () => {
      try {
        const d = await getSources(normalizedScanId, providerCacheKey)
        if (cancelled) return
        applyPayloadRef.current(d)
        if (sourcesNeedPoll(d, reloadToken, 0)) {
          polls = 0
          timeoutId = window.setTimeout(doPoll, pollDelayMs)
        }
      } catch {
        if (!cancelled && !hasCached) {
          setPayload(null)
          setLoading(false)
        }
      }
    })()

    return () => {
      cancelled = true
      if (timeoutId) window.clearTimeout(timeoutId)
    }
  }, [ready, normalizedScanId, reloadToken, providerCacheKey])

  return { payload, loading: !ready || loading, scanId: normalizedScanId }
}

/** Lista plana de fuentes (sources o fallback by_prompt), igual que Fuentes. */
export function sourcesListFromPayload(payload) {
  const fromApi = Array.isArray(payload?.sources) ? payload.sources : []
  if (fromApi.length > 0) return fromApi
  const fromPrompts = (payload?.by_prompt || []).flatMap((b) => b.sources || [])
  return fromPrompts
}

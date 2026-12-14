import { useCallback, useEffect, useRef, useState } from 'react'
import { validateBrandUrl } from '../api'

const EMPTY_URLS = new Set(['', 'https://', 'http://'])

const BLOCKED_RAW_PATTERNS = [
  { re: /instagram\.com|instagr\.am/i, message: 'No aceptamos perfiles de Instagram. Ingresa la URL de tu sitio web propio.' },
  { re: /youtube\.com|youtu\.be/i, message: 'No aceptamos canales de YouTube. Ingresa la URL de tu sitio web propio.' },
  { re: /netlify\.app|netlify\.com/i, message: 'No aceptamos sitios alojados en Netlify. Usa el dominio propio de tu marca.' },
]

function trimUrl(url) {
  return String(url || '').trim()
}

/** Añade https:// cuando el usuario escribe solo el dominio. */
export function normalizeBrandUrl(url) {
  const trimmed = trimUrl(url)
  if (!trimmed || EMPTY_URLS.has(trimmed) || /^https?:\/\//i.test(trimmed)) return trimmed
  return `https://${trimmed.replace(/^\/+/, '')}`
}

function hostFromUrlInput(url) {
  const trimmed = trimUrl(url)
  if (!trimmed || EMPTY_URLS.has(trimmed)) return ''
  try {
    const withProto = /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`
    return new URL(withProto).hostname.toLowerCase().replace(/^www\./, '')
  } catch {
    return ''
  }
}

/** Rechazo instantáneo en cliente (mismas reglas que el backend). */
export function instantBlockedBrandUrlMessage(url) {
  const trimmed = trimUrl(url)
  if (EMPTY_URLS.has(trimmed)) return null

  for (const { re, message } of BLOCKED_RAW_PATTERNS) {
    if (re.test(trimmed)) return message
  }

  const host = hostFromUrlInput(trimmed)
  if (!host) return null
  if (host === 'instagram.com' || host.endsWith('.instagram.com') || host === 'instagr.am') {
    return 'No aceptamos perfiles de Instagram. Ingresa la URL de tu sitio web propio.'
  }
  if (
    host === 'youtube.com' ||
    host.endsWith('.youtube.com') ||
    host === 'youtu.be' ||
    host.endsWith('.youtu.be')
  ) {
    return 'No aceptamos canales de YouTube. Ingresa la URL de tu sitio web propio.'
  }
  if (
    host === 'netlify.app' ||
    host.endsWith('.netlify.app') ||
    host === 'netlify.com' ||
    host.endsWith('.netlify.com')
  ) {
    return 'No aceptamos sitios alojados en Netlify. Usa el dominio propio de tu marca.'
  }
  return null
}

/**
 * Valida la URL en background (debounced). Al continuar, ensureValid espera o revalida.
 */
export function useBrandUrlValidation(url, { enabled = true, debounceMs = 500 } = {}) {
  const [status, setStatus] = useState('idle')
  const [error, setError] = useState('')
  const reqIdRef = useRef(0)
  const pendingRef = useRef(null)

  useEffect(() => {
    if (!enabled) return undefined
    const trimmed = normalizeBrandUrl(url)
    if (EMPTY_URLS.has(trimmed)) {
      setStatus('idle')
      setError('')
      pendingRef.current = null
      return undefined
    }

    const instant = instantBlockedBrandUrlMessage(trimmed)
    if (instant) {
      setStatus('error')
      setError(instant)
      pendingRef.current = null
      return undefined
    }

    const reqId = ++reqIdRef.current
    setStatus('pending')
    setError('')

    const timer = setTimeout(() => {
      const promise = validateBrandUrl({ url: trimmed })
        .then((res) => {
          if (reqId !== reqIdRef.current) return res
          if (res.ok) {
            setStatus('ok')
            setError('')
          } else {
            setStatus('error')
            setError(res.detail || 'URL inválida.')
          }
          return res
        })
        .catch((e) => {
          if (reqId !== reqIdRef.current) throw e
          setStatus('error')
          setError(e.message || 'No se pudo validar la URL.')
          throw e
        })
        .finally(() => {
          if (pendingRef.current === promise) pendingRef.current = null
        })

      pendingRef.current = promise
    }, debounceMs)

    return () => clearTimeout(timer)
  }, [url, enabled, debounceMs])

  const ensureValid = useCallback(
    async (urlOverride) => {
      const trimmed = normalizeBrandUrl(urlOverride ?? url)
      if (EMPTY_URLS.has(trimmed)) {
        throw new Error('Completa la URL de la marca.')
      }
      const instant = instantBlockedBrandUrlMessage(trimmed)
      if (instant) throw new Error(instant)

      if (pendingRef.current) {
        const res = await pendingRef.current
        if (!res?.ok) throw new Error(res?.detail || error || 'URL inválida.')
        return trimmed
      }
      if (status === 'ok') return trimmed

      const res = await validateBrandUrl({ url: trimmed })
      if (!res.ok) {
        setStatus('error')
        setError(res.detail || 'URL inválida.')
        throw new Error(res.detail || 'URL inválida.')
      }
      setStatus('ok')
      setError('')
      return trimmed
    },
    [url, status, error],
  )

  return {
    status,
    error: status === 'error' ? error : '',
    validating: status === 'pending',
    ensureValid,
  }
}

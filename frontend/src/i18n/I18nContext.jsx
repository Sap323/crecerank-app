import { createContext, useContext, useState, useEffect, useMemo, useCallback } from 'react'
import es from './locales/es.json'
import en from './locales/en.json'
import pt from './locales/pt.json'

const STORAGE_KEY = 'crecerank_locale'

const MESSAGES = { es, en, pt }
const LOCALE_TAGS = { es: 'es-AR', en: 'en-US', pt: 'pt-BR' }

function normalizeLocaleParam(raw) {
  const v = String(raw || '').trim().toLowerCase()
  if (v === 'en' || v === 'en-us' || v === 'english') return 'en'
  if (v === 'pt' || v === 'pt-br' || v === 'portuguese' || v === 'portugues' || v === 'português') return 'pt'
  if (v === 'es' || v === 'es-ar' || v === 'spanish' || v === 'español' || v === 'espanol') return 'es'
  return null
}

function readLocaleFromUrl() {
  if (typeof window === 'undefined') return null
  const params = new URLSearchParams(window.location.search)
  return normalizeLocaleParam(params.get('lang') || params.get('locale'))
}

function readStoredLocale() {
  if (typeof window === 'undefined') return 'es'
  try {
    const s = localStorage.getItem(STORAGE_KEY)
    if (s === 'en' || s === 'pt') return s
    return 'es'
  } catch {
    return 'es'
  }
}

function persistLocale(locale) {
  try {
    localStorage.setItem(STORAGE_KEY, locale)
  } catch {
    /* ignore */
  }
}

function stripLocaleFromUrl() {
  if (typeof window === 'undefined') return
  const url = new URL(window.location.href)
  if (!url.searchParams.has('lang') && !url.searchParams.has('locale')) return
  url.searchParams.delete('lang')
  url.searchParams.delete('locale')
  const next = `${url.pathname}${url.search}${url.hash}`
  window.history.replaceState(null, '', next)
}

function getNested(obj, path) {
  if (!obj || !path) return undefined
  return path.split('.').reduce((o, k) => (o != null && typeof o === 'object' ? o[k] : undefined), obj)
}

function interpolate(str, vars) {
  if (!vars || typeof str !== 'string') return str
  let out = str
  for (const [k, v] of Object.entries(vars)) {
    out = out.split(`{${k}}`).join(String(v))
  }
  return out
}

const I18nContext = createContext(null)

export function I18nProvider({ children }) {
  const [locale, setLocaleState] = useState(() => readLocaleFromUrl() || readStoredLocale())

  useEffect(() => {
    const fromUrl = readLocaleFromUrl()
    if (fromUrl) {
      setLocaleState(fromUrl)
      persistLocale(fromUrl)
      stripLocaleFromUrl()
    }
  }, [])

  useEffect(() => {
    persistLocale(locale)
    document.documentElement.lang = locale === 'en' ? 'en' : locale === 'pt' ? 'pt' : 'es'
  }, [locale])

  const setLocale = useCallback((l) => {
    if (l === 'en' || l === 'es' || l === 'pt') setLocaleState(l)
  }, [])

  const messages = MESSAGES[locale] || MESSAGES.es

  const t = useCallback(
    (key, vars) => {
      let str = getNested(messages, key)
      if (str == null || typeof str !== 'string') {
        str = getNested(MESSAGES.es, key)
      }
      if (str == null || typeof str !== 'string') {
        return key
      }
      return interpolate(str, vars)
    },
    [messages],
  )

  const value = useMemo(
    () => ({
      locale,
      setLocale,
      t,
      /** Para Intl (fechas, moneda) */
      localeTag: LOCALE_TAGS[locale] || 'es-AR',
    }),
    [locale, setLocale, t],
  )

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export function useI18n() {
  const ctx = useContext(I18nContext)
  if (!ctx) {
    throw new Error('useI18n must be used within I18nProvider')
  }
  return ctx
}

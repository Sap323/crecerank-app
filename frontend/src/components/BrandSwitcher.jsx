import { useEffect, useState, useRef, useMemo, useCallback } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'
import { listBrands, setActiveBrand } from '../api'
import { brandDisplayLabel } from '../utils/brandDisplayLabel.js'
import { useI18n } from '../i18n/I18nContext.jsx'
import { isAppleIapApp, isIosApp } from '../utils/nativeApp.js'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'

function BrandFavicon({ url, label = '', className = 'h-5 w-5' }) {
  return (
    <FaviconWithFallbacks
      hostOrUrl={url}
      size={24}
      sources="cdn"
      className={`inline-flex shrink-0 items-center justify-center ${className}`}
      imgClassName="h-full w-full rounded object-contain bg-white ring-1 ring-black/10 dark:ring-white/15"
      fallback={
        <span className="flex h-full w-full items-center justify-center rounded bg-crece-mint-soft text-[10px] font-bold text-crece-mint-hover ring-1 ring-black/10 dark:ring-white/15">
          {String(label || '?').charAt(0).toUpperCase()}
        </span>
      }
    />
  )
}

function ChevronIcon({ open }) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      aria-hidden="true"
      className={`h-4 w-4 shrink-0 text-crece-muted transition-transform duration-200 ${open ? '-rotate-180' : ''}`}
    >
      <path d="M6 8l4 4 4-4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function SearchIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" className="h-4 w-4 shrink-0 text-crece-muted">
      <circle cx="9" cy="9" r="6" stroke="currentColor" strokeWidth="1.6" />
      <path d="M13.5 13.5L17 17" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" className="h-4 w-4 shrink-0 text-crece-mint-hover dark:text-emerald-400">
      <path d="M4.5 10.5l3.5 3.5 7.5-8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function PlusIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" className="h-4 w-4">
      <path d="M10 4.5v11M4.5 10h11" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  )
}

/**
 * @param {{ afterPickPath?: string }} props Tras elegir marca: recarga (default /dashboard; en onboarding usá /setup).
 */
export default function BrandSwitcher({ afterPickPath = '/dashboard' }) {
  const { t, localeTag } = useI18n()
  const posthog = usePostHog()
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  const [query, setQuery] = useState('')
  const [menuStyle, setMenuStyle] = useState(null)
  const rootRef = useRef(null)
  const menuRef = useRef(null)
  const btnRef = useRef(null)
  const searchRef = useRef(null)

  const updateMenuPosition = useCallback(() => {
    const btn = btnRef.current
    if (!btn) return
    const rect = btn.getBoundingClientRect()
    setMenuStyle({
      top: rect.bottom + 8,
      left: rect.left,
      width: Math.max(rect.width, 230),
      maxWidth: Math.min(300, window.innerWidth * 0.92),
    })
  }, [])

  useEffect(() => {
    let cancelled = false
    const load = () => {
      listBrands()
        .then((d) => {
          if (!cancelled) {
            setData(d)
            setErr('')
          }
        })
        .catch((e) => {
          if (!cancelled) setErr(e.message || 'Error')
        })
        .finally(() => {
          if (!cancelled) setLoading(false)
        })
    }
    load()
    const onBrandChange = () => load()
    window.addEventListener('crece-brand-config-changed', onBrandChange)
    return () => {
      cancelled = true
      window.removeEventListener('crece-brand-config-changed', onBrandChange)
    }
  }, [])

  useEffect(() => {
    const onDoc = (e) => {
      if (!open) return
      const target = e.target
      if (rootRef.current?.contains(target) || menuRef.current?.contains(target)) return
      setOpen(false)
    }
    const onKey = (e) => {
      if (open && e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('click', onDoc)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('click', onDoc)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  useEffect(() => {
    if (!open) {
      setMenuStyle(null)
      return
    }
    updateMenuPosition()
    const onLayout = () => updateMenuPosition()
    window.addEventListener('resize', onLayout)
    window.addEventListener('scroll', onLayout, true)
    const id = requestAnimationFrame(() => searchRef.current?.focus())
    return () => {
      cancelAnimationFrame(id)
      window.removeEventListener('resize', onLayout)
      window.removeEventListener('scroll', onLayout, true)
    }
  }, [open, updateMenuPosition])

  useEffect(() => {
    if (open) return
    // eslint-disable-next-line react-hooks/set-state-in-effect -- limpiar búsqueda al cerrar
    setQuery('')
  }, [open])

  const brands = useMemo(() => {
    const raw = data?.brands || []
    const byId = new Map()
    for (const b of raw) {
      const id = b?.id
      if (id && !byId.has(id)) byId.set(id, b)
    }
    return Array.from(byId.values()).sort((a, b) =>
      brandDisplayLabel(a).localeCompare(brandDisplayLabel(b), localeTag, { sensitivity: 'base' }),
    )
  }, [data?.brands, localeTag])
  const max = data?.max_brands ?? 1
  const ownedCount = brands.filter((b) => !b.is_shared).length
  const canAdd = ownedCount < max
  const iosApp = isIosApp()
  const appleIap = isAppleIapApp()
  const trialNoNewBrands =
    (!iosApp || appleIap) && !data?.native_app_free && data?.plan === 'prueba'

  const onPick = async (id) => {
    if (!id) return
    setOpen(false)
    try {
      await setActiveBrand(id)
      posthog?.capture('brand_switched', { brand_id: id })
      window.location.assign(afterPickPath)
    } catch (e) {
      setErr(e.message || t('brandSwitcher.switchError'))
    }
  }

  const active = brands.find((b) => b.is_active) || brands[0]

  const labelForBrand = (b) => {
    if (!b) return ''
    const base = brandDisplayLabel(b)
    return b.is_shared ? `${base}${t('brandSwitcher.sharedSuffix')}` : base
  }

  const showSearch = brands.length > 5
  const filteredBrands = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return brands
    return brands.filter((b) => {
      const name = brandDisplayLabel(b).toLowerCase()
      const url = (b.url || '').toLowerCase()
      const iso = (b.country_iso || '').toLowerCase()
      const variations = (Array.isArray(b.variations) ? b.variations : [])
        .map((item) => (typeof item === 'string' ? item : item?.variation || '').toLowerCase())
        .join(' ')
      return name.includes(q) || url.includes(q) || iso.includes(q) || variations.includes(q)
    })
  }, [brands, query])

  const footer = trialNoNewBrands ? (
    <div className="border-t border-black/5 px-3 py-2.5 text-xs text-crece-muted dark:border-white/10">
      {t('brandSwitcher.trialNoNewBrands')}
    </div>
  ) : canAdd ? (
    <Link
      to="/marcas/nueva"
      className="flex items-center justify-between gap-2 border-t border-black/5 px-3 py-2.5 font-semibold text-crece-ink hover:bg-gray-50 dark:border-white/10 dark:text-zinc-100 dark:hover:bg-zinc-800"
      onClick={() => setOpen(false)}
    >
      <span className="flex items-center gap-2.5">
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-black/12 text-crece-muted dark:border-white/18">
          <PlusIcon />
        </span>
        {t('brandSwitcher.newBrand')}
      </span>
      <span className="shrink-0 text-xs font-medium text-crece-muted tabular-nums">
        {ownedCount}/{max}
      </span>
    </Link>
  ) : (
    <div className="flex items-center justify-between gap-2 border-t border-black/5 px-3 py-2.5 text-xs text-crece-muted dark:border-white/10">
      <span>
        {iosApp && !appleIap ? t('brandSwitcher.iosLimitReached', { max }) : t('brandSwitcher.limitReached', { max })}
      </span>
      <span className="shrink-0 font-medium tabular-nums">
        {ownedCount}/{max}
      </span>
    </div>
  )

  const dropdown =
    open && menuStyle
      ? createPortal(
          <div
            ref={menuRef}
            className="fixed z-[9999] overflow-hidden rounded-2xl border border-black/10 bg-white text-sm shadow-2xl dark:border-white/15 dark:bg-zinc-900"
            style={{
              top: menuStyle.top,
              left: menuStyle.left,
              width: menuStyle.width,
              maxWidth: menuStyle.maxWidth,
            }}
            role="listbox"
          >
            {showSearch ? (
              <div className="flex items-center gap-2 border-b border-black/5 px-3 py-2.5 dark:border-white/10">
                <SearchIcon />
                <input
                  ref={searchRef}
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={t('brandSwitcher.searchPlaceholder')}
                  className="min-w-0 flex-1 bg-transparent text-sm text-crece-ink placeholder:text-crece-muted focus:outline-none dark:text-zinc-100"
                  aria-label={t('brandSwitcher.searchPlaceholder')}
                />
              </div>
            ) : null}
            <ul className="max-h-72 overflow-auto p-1.5">
              {filteredBrands.length === 0 ? (
                <li className="px-3 py-3 text-center text-xs text-crece-muted">{t('brandSwitcher.noResults')}</li>
              ) : (
                filteredBrands.map((b) => (
                  <li key={b.id}>
                    <button
                      type="button"
                      role="option"
                      aria-selected={b.is_active}
                      className={`flex w-full items-center gap-2.5 rounded-lg px-2 py-2 text-left transition-colors hover:bg-gray-50 dark:hover:bg-zinc-800 ${
                        b.is_active ? 'bg-crece-mint-soft/70 dark:bg-emerald-950/40' : ''
                      }`}
                      onClick={() => onPick(b.id)}
                    >
                      <BrandFavicon url={b.url} label={labelForBrand(b)} className="h-6 w-6" />
                      <span
                        className={`block min-w-0 flex-1 truncate text-crece-ink dark:text-zinc-100 ${
                          b.is_active ? 'font-semibold' : 'font-medium'
                        }`}
                        title={labelForBrand(b)}
                      >
                        {labelForBrand(b)}
                      </span>
                      {b.is_active ? <CheckIcon /> : null}
                    </button>
                  </li>
                ))
              )}
            </ul>
            {footer}
          </div>,
          document.body,
        )
      : null

  return (
    <div className="relative min-w-0 max-w-full" ref={rootRef}>
      <button
        ref={btnRef}
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="group flex w-full items-center gap-2.5 rounded-xl border border-black/12 bg-white px-2.5 py-1.5 text-left text-[13px] font-semibold text-crece-ink shadow-sm transition-colors hover:bg-gray-50 dark:border-white/18 dark:bg-zinc-900/90 dark:text-zinc-100 dark:hover:bg-zinc-800"
        aria-expanded={open}
        aria-haspopup="listbox"
      >
        {active?.url ? (
          <BrandFavicon url={active.url} label={labelForBrand(active)} className="h-6 w-6" />
        ) : (
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-crece-mint-soft text-[11px] font-bold text-crece-mint-hover ring-1 ring-black/10 dark:bg-emerald-950/40 dark:text-emerald-300 dark:ring-white/15">
            {(active ? labelForBrand(active) : '?').charAt(0).toUpperCase()}
          </span>
        )}
        <span className="min-w-0 flex-1 truncate" title={active ? labelForBrand(active) : ''}>
          {loading ? '…' : active ? labelForBrand(active) : t('brandSwitcher.noBrand')}
        </span>
        <ChevronIcon open={open} />
      </button>
      {err ? <p className="mt-1 text-xs text-red-600 dark:text-red-400">{err}</p> : null}
      {dropdown}
    </div>
  )
}

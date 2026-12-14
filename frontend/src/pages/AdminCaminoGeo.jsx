import { useEffect, useMemo, useRef, useState } from 'react'
import { Navigate, useSearchParams } from 'react-router-dom'
import { adminActiveBrandVisibility, adminCaminoGeo } from '../api'
import CaminoGeoScreen from '../components/caminoGeo/CaminoGeoScreen.jsx'

/** Redirección de URLs viejas de Testing → sección Piloto automático (conserva ?brand=). */
export function LegacyCaminoGeoRedirect() {
  const [params] = useSearchParams()
  const qs = params.toString()
  return <Navigate to={`/admin/piloto-automatico${qs ? `?${qs}` : ''}`} replace />
}

export function LegacyPilotoMailsRedirect() {
  return <Navigate to="/admin/piloto-automatico/mails" replace />
}

function hostKey(row) {
  return String(row?.host || row?.url || '').toLowerCase()
}

function normalizeSearch(text) {
  return String(text || '')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase()
    .trim()
}

/** Si hay dos marcas con el mismo sitio, quédate con la que ya tiene prompts. */
export function pickPreferredBrand(rows) {
  const list = Array.isArray(rows) ? rows : []
  const crm-demo = list.filter((row) => hostKey(row).includes('crm-demo.com'))
  const pool = crm-demo.length ? crm-demo : list
  return [...pool].sort((a, b) => (Number(b?.prompt_count) || 0) - (Number(a?.prompt_count) || 0))[0] || null
}

export function brandOptionLabel(row, rows) {
  const name = row?.name || 'Marca'
  const n = Number(row?.prompt_count) || 0
  const prompts = n === 1 ? '1 prompt' : `${n} prompts`
  const vis = row?.visibility_pct != null ? ` · ${row.visibility_pct}%` : ''
  const key = hostKey(row)
  const shared = key && (rows || []).filter((other) => hostKey(other) === key).length > 1
  const who = shared && row?.owner_email ? ` · ${row.owner_email}` : ''
  return `${name} · ${prompts}${vis}${who}`
}

/** Filtra por nombre, host, URL o email del dueño. */
export function filterBrands(rows, query) {
  const list = Array.isArray(rows) ? rows : []
  const q = normalizeSearch(query)
  if (!q) return list
  return list.filter((row) => {
    const haystack = normalizeSearch(
      [
        row?.name,
        row?.host,
        row?.url,
        row?.owner_email,
        brandOptionLabel(row, list),
      ]
        .filter(Boolean)
        .join(' '),
    )
    return haystack.includes(q)
  })
}

function BrandSearcher({ brands, brandId, disabled, onSelect }) {
  const selected = brands.find((b) => b.brand_id === brandId) || null
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const rootRef = useRef(null)
  const inputRef = useRef(null)

  const filtered = useMemo(() => filterBrands(brands, query), [brands, query])

  useEffect(() => {
    if (!open) return undefined
    const onDoc = (event) => {
      if (!rootRef.current?.contains(event.target)) setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [open])

  useEffect(() => {
    setActiveIndex(0)
  }, [query, open])

  const openList = () => {
    if (disabled) return
    setOpen(true)
    setQuery('')
    requestAnimationFrame(() => inputRef.current?.focus())
  }

  const choose = (row) => {
    if (!row?.brand_id) return
    onSelect(row.brand_id)
    setOpen(false)
    setQuery('')
  }

  const onKeyDown = (event) => {
    if (!open) {
      if (event.key === 'ArrowDown' || event.key === 'Enter') {
        event.preventDefault()
        openList()
      }
      return
    }
    if (event.key === 'Escape') {
      event.preventDefault()
      setOpen(false)
      setQuery('')
      return
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActiveIndex((i) => Math.min(i + 1, Math.max(filtered.length - 1, 0)))
      return
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActiveIndex((i) => Math.max(i - 1, 0))
      return
    }
    if (event.key === 'Enter') {
      event.preventDefault()
      const row = filtered[activeIndex]
      if (row) choose(row)
    }
  }

  return (
    <div ref={rootRef} className="relative min-w-[min(100%,22rem)]">
      <label className="text-sm font-medium text-crece-ink dark:text-zinc-100" htmlFor="piloto-brand-search">
        Marca
      </label>
      <div className="mt-1 flex items-center gap-2 rounded-xl border border-black/10 bg-white px-3 py-2 dark:border-white/10 dark:bg-zinc-900 focus-within:border-sky-400 focus-within:ring-2 focus-within:ring-sky-200 dark:focus-within:ring-sky-900/40">
        <input
          id="piloto-brand-search"
          ref={inputRef}
          type="search"
          role="combobox"
          aria-expanded={open}
          aria-controls="piloto-brand-list"
          aria-autocomplete="list"
          autoComplete="off"
          disabled={disabled}
          placeholder={selected ? brandOptionLabel(selected, brands) : 'Buscar marca…'}
          value={open ? query : (selected ? brandOptionLabel(selected, brands) : '')}
          onChange={(e) => {
            setQuery(e.target.value)
            if (!open) setOpen(true)
          }}
          onFocus={openList}
          onClick={openList}
          onKeyDown={onKeyDown}
          className="min-w-0 flex-1 bg-transparent text-sm text-crece-ink outline-none placeholder:text-crece-muted dark:text-zinc-100"
        />
        <button
          type="button"
          tabIndex={-1}
          disabled={disabled}
          aria-label={open ? 'Cerrar lista de marcas' : 'Abrir lista de marcas'}
          onClick={() => (open ? setOpen(false) : openList())}
          className="shrink-0 text-crece-muted"
        >
          <span aria-hidden="true">{open ? '▴' : '▾'}</span>
        </button>
      </div>
      {open ? (
        <ul
          id="piloto-brand-list"
          role="listbox"
          className="absolute z-30 mt-1 max-h-72 w-full overflow-y-auto rounded-xl border border-black/10 bg-white py-1 shadow-lg dark:border-white/10 dark:bg-zinc-900"
        >
          {!filtered.length ? (
            <li className="px-3 py-2 text-sm text-crece-muted">No hay marcas con “{query.trim() || '…'}”.</li>
          ) : (
            filtered.map((row, index) => {
              const active = index === activeIndex
              const on = row.brand_id === brandId
              return (
                <li key={row.brand_id} role="option" aria-selected={on}>
                  <button
                    type="button"
                    className={`flex w-full flex-col gap-0.5 px-3 py-2 text-left text-sm ${
                      active || on
                        ? 'bg-emerald-50 text-crece-ink dark:bg-emerald-950/40 dark:text-zinc-100'
                        : 'hover:bg-zinc-50 dark:hover:bg-zinc-800/60'
                    }`}
                    onMouseEnter={() => setActiveIndex(index)}
                    onClick={() => choose(row)}
                  >
                    <span className="font-medium text-crece-ink dark:text-zinc-100">{row.name || 'Marca'}</span>
                    <span className="text-xs text-crece-muted">{brandOptionLabel(row, brands)}</span>
                  </button>
                </li>
              )
            })
          )}
        </ul>
      ) : null}
    </div>
  )
}

export default function AdminCaminoGeo() {
  const [params, setParams] = useSearchParams()
  const [brands, setBrands] = useState([])
  const [snapshot, setSnapshot] = useState(null)
  const [loadingBrands, setLoadingBrands] = useState(true)
  const [loadingSnap, setLoadingSnap] = useState(false)
  const [error, setError] = useState('')
  const brandId = params.get('brand') || ''

  useEffect(() => {
    let cancelled = false
    setLoadingBrands(true)
    adminActiveBrandVisibility({ paidOrAdminOnly: true })
      .then((data) => {
        if (cancelled) return
        const rows = Array.isArray(data?.brands) ? data.brands : []
        setBrands(rows)
        setParams((prev) => {
          const current = prev.get('brand') || ''
          const stillValid = current && rows.some((row) => row.brand_id === current)
          if (stillValid) return prev
          const preferred = pickPreferredBrand(rows)
          if (!preferred?.brand_id) {
            if (!current) return prev
            const cleared = new URLSearchParams(prev)
            cleared.delete('brand')
            return cleared
          }
          const next = new URLSearchParams(prev)
          next.set('brand', preferred.brand_id)
          return next
        }, { replace: true })
      })
      .catch((e) => {
        if (!cancelled) setError(e.message || 'No se pudieron cargar las marcas')
      })
      .finally(() => {
        if (!cancelled) setLoadingBrands(false)
      })
    return () => {
      cancelled = true
    }
  }, [setParams])

  useEffect(() => {
    if (!brandId) return undefined
    let cancelled = false
    setLoadingSnap(true)
    setSnapshot(null)
    setError('')
    adminCaminoGeo(brandId)
      .then((data) => {
        if (!cancelled) setSnapshot(data)
      })
      .catch((e) => {
        if (!cancelled) {
          setSnapshot(null)
          setError(e.message || 'No se pudo cargar la marca')
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingSnap(false)
      })
    return () => {
      cancelled = true
    }
  }, [brandId])

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">Piloto automático</h2>
          <p className="text-sm text-crece-muted">Marcas de admin o clientes de pago. No incluye trial. No se envía al cliente y no se publica.</p>
        </div>
        <BrandSearcher
          brands={brands}
          brandId={brandId}
          disabled={loadingBrands || !brands.length}
          onSelect={(id) => setParams({ brand: id })}
        />
      </div>
      {error ? <p className="text-sm text-red-600">{error}</p> : null}
      {loadingBrands || loadingSnap ? <p className="text-sm text-crece-muted">Cargando la marca…</p> : null}
      {snapshot ? <CaminoGeoScreen snapshot={snapshot} testing /> : null}
    </section>
  )
}

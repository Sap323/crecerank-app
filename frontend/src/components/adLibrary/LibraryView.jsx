import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  adminAdLibraryAds,
  adminAdLibraryAssetUrl,
  adminAdLibraryCoverage,
  adminAdLibraryDuplicates,
  adminAdLibraryFacets,
} from '../../api.js'
import { countryFlagEmoji } from '../../countriesData.js'
import { AdDetailModal, AdvertiserDetailModal } from './AdLibraryDetails.jsx'
import { fieldClass, formatDate, sortLibraryAds } from './utils.js'

const FILTER_KEYS = ['q', 'advertiser', 'category', 'country']

function isPendingDomain(domain) {
  return /\.pending\.invalid$/i.test(String(domain || ''))
}

function brandLine(ad) {
  const domain = ad.advertiser?.domain || ''
  const name = ad.advertiser?.name || (!isPendingDomain(domain) ? domain : '')
  if (name && domain && name !== domain && !isPendingDomain(domain)) return `${name} · ${domain}`
  return name || domain || 'Anunciante'
}

function AdCard({ ad, onAd, onAdvertiser }) {
  const [imageBroken, setImageBroken] = useState(false)
  const destHref = ad.dest_url_raw_sample || ad.dest_url_normalized
  const destLabel = ad.dest_url_normalized || destHref
  if (!ad.image_asset_id || imageBroken) return null
  return (
    <article className="overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-sm dark:border-white/10 dark:bg-zinc-900">
      <button type="button" onClick={() => onAd(ad.id)} className="block w-full text-left">
        <div className="aspect-square overflow-hidden bg-white">
          <img
            src={adminAdLibraryAssetUrl(ad.image_asset_id)}
            alt=""
            loading="lazy"
            className="h-full w-full origin-center scale-[1.14] object-cover object-center"
            onError={() => setImageBroken(true)}
          />
        </div>
      </button>
      <div className="space-y-3 p-4">
        <button
          type="button"
          onClick={() => ad.advertiser?.id && onAdvertiser(ad.advertiser.id)}
          className="flex max-w-full items-center gap-2 text-left text-xs font-semibold text-crece-muted hover:underline"
        >
          {ad.advertiser?.favicon_asset_id ? (
            <img src={adminAdLibraryAssetUrl(ad.advertiser.favicon_asset_id)} alt="" className="h-5 w-5 rounded" />
          ) : null}
          <span className="truncate">{brandLine(ad)}</span>
        </button>
        <button type="button" onClick={() => onAd(ad.id)} className="block w-full text-left">
          <h3 className="line-clamp-2 font-bold text-crece-ink dark:text-zinc-100">{ad.title}</h3>
          <p className="mt-1 line-clamp-3 text-sm text-crece-muted">{ad.body || 'Sin descripción'}</p>
        </button>
        {destHref && !isPendingDomain(ad.advertiser?.domain) ? (
          <a
            href={destHref}
            target="_blank"
            rel="nofollow noopener"
            className="block truncate text-xs font-medium text-sky-800 hover:underline dark:text-emerald-400"
          >
            {destLabel}
          </a>
        ) : (
          <p className="text-xs font-medium text-amber-800 dark:text-amber-300">
            Falta URL — pegala en la extensión Chrome
          </p>
        )}
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-crece-muted">
          <span>{formatDate(ad.first_seen_at)}–{formatDate(ad.last_seen_at)}</span>
          <span>{ad.impressions_total || 0} impresiones</span>
          <span>{(ad.countries || []).map((c) => `${countryFlagEmoji(c)} ${c}`).join(' · ')}</span>
        </div>
      </div>
    </article>
  )
}

export default function LibraryView() {
  const [params, setParams] = useSearchParams()
  const [result, setResult] = useState({ ads: [], total: 0 })
  const [facets, setFacets] = useState({
    advertisers: [],
    categories: [],
    countries: [],
    stats: {
      ads: 0,
      advertisers: 0,
      categories: 0,
      searches: 0,
      searches_with_ads: 0,
      fill_rate_pct: 0,
      prompts_analyzed: 0,
      prompts_with_ads: 0,
      chrome_fill_rate_pct: 0,
      cloro_searches: 0,
      cloro_fill_rate_pct: 0,
    },
  })
  const [coverage, setCoverage] = useState([])
  const [duplicates, setDuplicates] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selectedAd, setSelectedAd] = useState('')
  const [selectedAdvertiser, setSelectedAdvertiser] = useState('')

  const filterState = useMemo(() => Object.fromEntries(
    FILTER_KEYS.map((key) => [key, params.get(key) || '']),
  ), [params])

  const apiFilters = useMemo(() => ({
    search: filterState.q,
    advertiserId: filterState.advertiser,
    category: filterState.category,
    country: filterState.country,
  }), [filterState])

  const setFilter = (key, value) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  const refresh = useCallback(() => {
    setLoading(true)
    setError('')
    adminAdLibraryAds({ limit: 200, ...apiFilters })
      .then(setResult)
      .catch((e) => setError(e.message || 'No se pudo cargar la biblioteca'))
      .finally(() => setLoading(false))
  }, [apiFilters])

  useEffect(() => {
    refresh()
  }, [refresh])

  useEffect(() => {
    adminAdLibraryFacets({ country: filterState.country })
      .then(setFacets)
      .catch((e) => setError(e.message || 'No se pudieron cargar las métricas'))
  }, [filterState.country])

  useEffect(() => {
    Promise.all([adminAdLibraryCoverage(), adminAdLibraryDuplicates()])
      .then(([coverageData, duplicateData]) => {
        setCoverage(coverageData?.countries || [])
        setDuplicates(duplicateData?.groups || [])
      })
      .catch((e) => setError(e.message || 'No se pudieron cargar los metadatos'))
  }, [])

  const ads = useMemo(
    () => sortLibraryAds((result.ads || []).filter((ad) => ad.image_asset_id)),
    [result.ads],
  )

  return (
    <div className="space-y-5">
      <section className="crece-card space-y-4 p-4 sm:p-6">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(16rem,2fr)_repeat(3,minmax(9rem,1fr))_auto]">
          <label>
            <span className="mb-1 block text-xs font-semibold text-crece-muted">Buscar</span>
            <input
              value={filterState.q}
              onChange={(e) => setFilter('q', e.target.value)}
              placeholder="Título, body, anunciante o dominio"
              className={fieldClass}
            />
          </label>
          <label>
            <span className="mb-1 block text-xs font-semibold text-crece-muted">Anunciante</span>
            <select value={filterState.advertiser} onChange={(e) => setFilter('advertiser', e.target.value)} className={fieldClass}>
              <option value="">Todos</option>
              {facets.advertisers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <label>
            <span className="mb-1 block text-xs font-semibold text-crece-muted">Categoría</span>
            <select value={filterState.category} onChange={(e) => setFilter('category', e.target.value)} className={fieldClass}>
              <option value="">Todas</option>
              {facets.categories.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
          <label>
            <span className="mb-1 block text-xs font-semibold text-crece-muted">País</span>
            <select value={filterState.country} onChange={(e) => setFilter('country', e.target.value)} className={fieldClass}>
              <option value="">Todos</option>
              {facets.countries.map((item) => <option key={item} value={item}>{countryFlagEmoji(item)} {item}</option>)}
            </select>
          </label>
          <button
            type="button"
            onClick={() => {
              const next = new URLSearchParams(params)
              FILTER_KEYS.forEach((key) => next.delete(key))
              setParams(next, { replace: true })
            }}
            className="self-end whitespace-nowrap px-2 py-2.5 text-xs font-semibold text-crece-muted hover:underline"
          >
            Limpiar filtros
          </button>
        </div>
      </section>

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ['Cantidad de anuncios', facets.stats?.ads ?? 0, 'Creativos distintos'],
          ['Cantidad de marcas', facets.stats?.advertisers ?? 0, 'Anunciantes distintos'],
          ['Cantidad de categorías', facets.stats?.categories ?? 0, 'Categorías con anuncios'],
          [
            'Búsquedas con anuncios',
            `${facets.stats?.fill_rate_pct ?? facets.stats?.chrome_fill_rate_pct ?? 0}%`,
            `${facets.stats?.searches_with_ads ?? facets.stats?.prompts_with_ads ?? 0} de ${facets.stats?.searches ?? facets.stats?.prompts_analyzed ?? 0} búsquedas`,
          ],
        ].map(([label, value, detail]) => (
          <div key={label} className="crece-card p-5 sm:p-6">
            <p className="text-sm font-semibold text-crece-muted">{label}</p>
            <p className="mt-2 text-3xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">{value}</p>
            <p className="mt-1 text-xs text-crece-muted">{detail}</p>
          </div>
        ))}
      </div>

      <div className="flex items-center justify-between">
        <h2 className="font-bold text-crece-ink dark:text-zinc-100">Creativos</h2>
        <span className="text-xs tabular-nums text-crece-muted">{result.total} resultados</span>
      </div>
      {loading ? (
        <p className="text-sm text-crece-muted">Cargando anuncios…</p>
      ) : ads.length === 0 ? (
        <p className="crece-card p-6 text-sm text-crece-muted">No hay anuncios para estos filtros.</p>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {ads.map((ad) => (
            <AdCard key={ad.id} ad={ad} onAd={setSelectedAd} onAdvertiser={setSelectedAdvertiser} />
          ))}
        </div>
      )}

      <section className="crece-card overflow-hidden p-4 sm:p-6">
        <h2 className="mb-3 font-bold text-crece-ink dark:text-zinc-100">Cobertura por país</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-crece-muted"><tr><th className="py-2">País</th><th>Creativos</th><th>Anunciantes</th><th>Impresiones</th><th>Desde</th><th>Hasta</th></tr></thead>
            <tbody>
              {coverage.map((row) => (
                <tr key={row.country} className="border-t border-gray-100 dark:border-white/10">
                  <td className="py-2">{countryFlagEmoji(row.country)} {row.country}</td>
                  <td>{row.ads}</td><td>{row.advertisers}</td><td>{row.impressions}</td>
                  <td>{formatDate(row.first_seen_at)}</td><td>{formatDate(row.last_seen_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <details className="crece-card p-4 sm:p-6">
        <summary className="cursor-pointer font-bold text-crece-ink dark:text-zinc-100">
          Posibles duplicados ({duplicates.length})
        </summary>
        <p className="mt-2 text-xs text-crece-muted">Mismo anunciante y título con distinta URL normalizada.</p>
        <div className="mt-3 space-y-2">
          {duplicates.map((group) => (
            <div key={`${group.advertiser.id}-${group.title}`} className="rounded-xl border border-amber-200 p-3 text-sm dark:border-amber-500/30">
              <p className="font-semibold">{group.advertiser.name} · {group.title}</p>
              {group.normalized_urls.map((url) => <p key={url} className="break-all text-xs text-crece-muted">{url}</p>)}
            </div>
          ))}
          {!duplicates.length ? <p className="text-sm text-crece-muted">Sin alertas.</p> : null}
        </div>
      </details>

      {selectedAd ? (
        <AdDetailModal
          adId={selectedAd}
          onClose={() => setSelectedAd('')}
          onAdvertiser={(id) => {
            setSelectedAd('')
            setSelectedAdvertiser(id)
          }}
        />
      ) : null}
      {selectedAdvertiser ? (
        <AdvertiserDetailModal
          advertiserId={selectedAdvertiser}
          onClose={() => setSelectedAdvertiser('')}
          onAd={(id) => {
            setSelectedAdvertiser('')
            setSelectedAd(id)
          }}
        />
      ) : null}
    </div>
  )
}

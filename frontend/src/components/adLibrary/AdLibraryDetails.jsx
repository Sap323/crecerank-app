import { useEffect, useState } from 'react'
import {
  adminAdLibraryAd,
  adminAdLibraryAdvertiser,
  adminAdLibraryAssetUrl,
} from '../../api.js'
import { formatDate, sortLibraryAds } from './utils.js'

function Modal({ title, onClose, children }) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/45 p-0 sm:items-center sm:p-5"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-t-2xl bg-white p-4 shadow-2xl dark:bg-zinc-950 sm:rounded-2xl sm:p-6"
      >
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 className="text-lg font-bold text-crece-ink dark:text-zinc-100">{title}</h2>
          <button type="button" onClick={onClose} className="text-sm font-semibold text-crece-muted hover:underline">
            Cerrar
          </button>
        </div>
        {children}
      </section>
    </div>
  )
}

function LoadingDetail({ error }) {
  return (
    <p className={`text-sm ${error ? 'text-red-600 dark:text-red-400' : 'text-crece-muted'}`}>
      {error || 'Cargando…'}
    </p>
  )
}

export function AdDetailModal({ adId, onClose, onAdvertiser }) {
  const [ad, setAd] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    adminAdLibraryAd(adId)
      .then((data) => active && setAd(data))
      .catch((e) => active && setError(e.message || 'No se pudo cargar el anuncio'))
    return () => {
      active = false
    }
  }, [adId])

  return (
    <Modal title={ad?.title || 'Ficha del anuncio'} onClose={onClose}>
      {!ad ? <LoadingDetail error={error} /> : (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-[12rem_1fr]">
            <div className="aspect-square overflow-hidden rounded-xl bg-white">
              {ad.image_asset_id ? (
                <img src={adminAdLibraryAssetUrl(ad.image_asset_id)} alt="" className="h-full w-full origin-center scale-[1.14] object-cover object-center" />
              ) : null}
            </div>
            <div className="space-y-2">
              <button
                type="button"
                onClick={() => onAdvertiser(ad.advertiser.id)}
                className="font-semibold text-sky-800 hover:underline dark:text-emerald-400"
              >
                {ad.advertiser.name} · {ad.advertiser.domain}
              </button>
              <p className="whitespace-pre-wrap text-sm text-crece-muted">{ad.body || 'Sin descripción'}</p>
              <span className="inline-flex rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300">
                {ad.category || 'otros'}
              </span>
              <a
                href={ad.dest_url_raw_sample}
                target="_blank"
                rel="nofollow noopener"
                className="block break-all text-sm text-sky-800 hover:underline dark:text-emerald-400"
              >
                {ad.dest_url_normalized}
              </a>
              <p className="text-xs text-crece-muted">
                {formatDate(ad.first_seen_at)}–{formatDate(ad.last_seen_at)} · {ad.impressions_total} impresiones ·{' '}
                {(ad.countries || []).join(', ')}
              </p>
            </div>
          </div>

          <div>
            <h3 className="mb-2 text-sm font-bold text-crece-ink dark:text-zinc-100">
              Prompts en los que apareció ({ad.prompts?.length || 0})
            </h3>
            <div className="space-y-2">
              {(ad.prompts || []).map((prompt) => (
                <div
                  key={`${prompt.prompt_id || ''}-${prompt.prompt_text}`}
                  className="rounded-xl border border-gray-200 p-3 dark:border-white/10"
                >
                  <p className="text-sm text-crece-ink dark:text-zinc-100">{prompt.prompt_text}</p>
                  <p className="mt-1 text-xs text-crece-muted">
                    {prompt.prompt_id || 'sin prompt_id'} · {(prompt.countries || []).join(', ')} ·{' '}
                    {prompt.impressions} {prompt.impressions === 1 ? 'impresión' : 'impresiones'}
                  </p>
                </div>
              ))}
            </div>
          </div>

          <div>
            <h3 className="mb-2 text-sm font-bold text-crece-ink dark:text-zinc-100">
              Impresiones ({ad.impressions?.length || 0})
            </h3>
            <div className="space-y-2">
              {(ad.impressions || []).map((impression) => (
                <details key={impression.id} className="rounded-xl border border-gray-200 p-3 dark:border-white/10">
                  <summary className="cursor-pointer text-sm font-medium text-crece-ink dark:text-zinc-100">
                    {formatDate(impression.captured_at, true)} · {impression.country} ·{' '}
                    {impression.rendered ? 'rendered' : 'no rendered'} · posición {impression.ads_response_index ?? '—'}
                  </summary>
                  <div className="mt-3 space-y-2 text-xs">
                    <p><strong>Prompt:</strong> {impression.prompt_text}</p>
                    <p className="text-crece-muted">
                      {impression.prompt_id || 'sin prompt_id'} · {impression.prompt_category || 'sin categoría de prompt'} ·{' '}
                      {impression.visibility || 'sin visibility'}
                    </p>
                    <details>
                      <summary className="cursor-pointer font-semibold">JSON crudo</summary>
                      <pre className="mt-2 max-h-80 overflow-auto rounded-lg bg-zinc-950 p-3 text-[11px] text-zinc-100">
                        {JSON.stringify(impression.raw_json, null, 2)}
                      </pre>
                    </details>
                  </div>
                </details>
              ))}
            </div>
          </div>
        </div>
      )}
    </Modal>
  )
}

export function AdvertiserDetailModal({ advertiserId, onClose, onAd }) {
  const [advertiser, setAdvertiser] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    adminAdLibraryAdvertiser(advertiserId)
      .then((data) => active && setAdvertiser(data))
      .catch((e) => active && setError(e.message || 'No se pudo cargar el anunciante'))
    return () => {
      active = false
    }
  }, [advertiserId])

  return (
    <Modal title={advertiser?.name || 'Ficha del anunciante'} onClose={onClose}>
      {!advertiser ? <LoadingDetail error={error} /> : (
        <div className="space-y-5">
          <p className="text-sm text-crece-muted">
            {advertiser.domain} · {(advertiser.countries || []).join(', ')} · {advertiser.ads_count} creativos ·{' '}
            {formatDate(advertiser.first_seen_at)}–{formatDate(advertiser.last_seen_at)}
          </p>
          <div>
            <h3 className="mb-2 text-sm font-bold">Categorías y países</h3>
            <div className="flex flex-wrap gap-2">
              {(advertiser.timeline || []).map((item) => (
                <span key={`${item.category}-${item.country}`} className="rounded-full bg-gray-100 px-2.5 py-1 text-xs dark:bg-zinc-800">
                  {item.category || 'sin categoría'} · {item.country}: {item.impressions}
                </span>
              ))}
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {(sortLibraryAds(advertiser.ads) || []).map((ad) => (
              <button
                type="button"
                key={ad.id}
                onClick={() => onAd(ad.id)}
                className="rounded-xl border border-gray-200 p-3 text-left hover:bg-gray-50 dark:border-white/10 dark:hover:bg-zinc-900"
              >
                <span className="block font-semibold text-crece-ink dark:text-zinc-100">{ad.title}</span>
                <span className="mt-1 block text-xs text-crece-muted">
                  {ad.impressions_total} impresiones · {(ad.countries || []).join(', ')}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
    </Modal>
  )
}

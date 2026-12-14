import { useEffect, useMemo, useState } from 'react'
import { osmStaticMapUrlFromEntries, mapEntryImageUrl, mapEntryCoordinates } from '../utils/cloroEnrichedFormat.js'
import { chatgptAdsForDisplay } from '../utils/chatgptAds.js'

/** Títulos de bloques enriquecidos: negro en claro (contraste), mint en oscuro */
const ENRICHED_SECTION_TITLE =
  'mb-2 text-[11px] font-semibold uppercase tracking-wide text-crece-ink dark:text-emerald-400'
/** Precio u otro acento sin subrayado */
const ENRICHED_ACCENT_TEXT = 'font-semibold text-emerald-900 dark:text-emerald-400'
/** Enlaces CTA: verde oscuro en claro, mint en oscuro */
const ENRICHED_ACCENT_LINK = `${ENRICHED_ACCENT_TEXT} hover:text-emerald-950 hover:underline dark:hover:text-emerald-300`

function safeStr(v) {
  return typeof v === 'string' ? v.trim() : v != null && typeof v !== 'object' ? String(v).trim() : ''
}

/** category/type/hours a veces vienen como array de objetos desde Cloro. */
function formatMapFieldLabel(value) {
  if (value == null) return ''
  if (typeof value === 'string') return value.trim()
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  if (Array.isArray(value)) {
    return value.map(formatMapFieldLabel).filter(Boolean).join(' · ')
  }
  if (typeof value === 'object') {
    return safeStr(value.name || value.title || value.label || value.text || value.type || value.status || '')
  }
  return ''
}

function googleMapsUrl(lat, lng, label) {
  if (typeof lat === 'number' && typeof lng === 'number') {
    const q = label ? `${lat},${lng}(${encodeURIComponent(label).slice(0, 80)})` : `${lat},${lng}`
    return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}`
  }
  return null
}

function MapPlaceCard({ entry, t }) {
  const name = safeStr(entry.name) || t('prompts.detail.modalEnrichedPlaceFallback')
  const loc = entry.location && typeof entry.location === 'object' ? entry.location : null
  const img = mapEntryImageUrl(entry)
  const addr = [
    entry.address || loc?.address,
    entry.city || loc?.city,
    entry.state || loc?.state,
  ]
    .map(safeStr)
    .filter(Boolean)
    .join(', ')
  const reviewsArr = Array.isArray(entry.reviews) ? entry.reviews : []
  const review0 = reviewsArr.find((r) => r && typeof r === 'object') || null
  const rating =
    typeof entry.rating === 'number'
      ? entry.rating
      : typeof review0?.rating === 'number'
        ? review0.rating
        : typeof review0?.value === 'number'
          ? review0.value
          : null
  const reviews =
    typeof entry.reviewCount === 'number'
      ? entry.reviewCount
      : typeof review0?.count === 'number'
        ? review0.count
        : typeof review0?.reviewCount === 'number'
          ? review0.reviewCount
          : null
  const coords = mapEntryCoordinates(entry)
  const lat = coords?.latitude ?? null
  const lng = coords?.longitude ?? null
  const category = formatMapFieldLabel(entry.category || entry.type || entry.layerLabel)
  const openStatus = formatMapFieldLabel(
    entry.openStatus || entry.openState || entry.status || entry.hours,
  )
  const extUrl =
    googleMapsUrl(lat, lng, name) ||
    safeStr(entry.providerUrl) ||
    safeStr(entry.websiteUrl) ||
    safeStr(entry.url) ||
    null

  return (
    <article className="flex gap-3 rounded-xl border border-zinc-200/90 bg-white p-3 shadow-sm ring-1 ring-black/[0.03]">
      <div className="h-20 w-20 shrink-0 overflow-hidden rounded-lg bg-zinc-100">
        {img ? (
          <img
            src={img}
            alt=""
            className="h-full w-full object-cover"
            loading="lazy"
            referrerPolicy="no-referrer"
          />
        ) : (
          <div className="flex h-full w-full items-center justify-center text-[10px] text-zinc-400">—</div>
        )}
      </div>
      <div className="min-w-0 flex-1">
        <h4 className="text-sm font-semibold leading-snug text-crece-ink line-clamp-2">{name}</h4>
        {addr ? <p className="mt-0.5 text-[11px] leading-snug text-crece-muted line-clamp-2">{addr}</p> : null}
        {rating != null || category || openStatus ? (
          <p className="mt-1 text-[11px] text-zinc-600">
            {rating != null ? `★ ${rating.toFixed(1)}` : null}
            {rating != null && reviews != null
              ? ` · ${reviews.toLocaleString()} ${t('prompts.detail.modalEnrichedReviews')}`
              : null}
            {category ? `${rating != null ? ' · ' : ''}${category}` : null}
            {openStatus ? ` · ${openStatus}` : null}
          </p>
        ) : null}
        {extUrl ? (
          <a
            href={extUrl}
            target="_blank"
            rel="noopener noreferrer"
            className={`mt-2 inline-flex text-[11px] ${ENRICHED_ACCENT_LINK}`}
          >
            {t('prompts.detail.modalEnrichedOpenMaps')}
          </a>
        ) : null}
      </div>
    </article>
  )
}

function VideoCard({ v, t }) {
  const url = safeStr(v?.url || v?.link || v?.videoUrl || v?.href)
  if (!url) return null

  const title = safeStr(v?.title || v?.name || v?.text || v?.label)
  const source = safeStr(v?.source || v?.channel || v?.author)
  const platform = safeStr(v?.platform || v?.provider)
  const duration = safeStr(v?.duration)
  const date = safeStr(v?.date || v?.publishedAt)

  let thumb = safeStr(
    v?.thumbnail || v?.thumbnailUrl || v?.image || v?.imageUrl || v?.thumb || v?.poster,
  )
  const ytMatch = url.match(
    /(?:youtube\.com\/(?:watch\?(?:[^#]*&)?v=|embed\/|shorts\/|live\/)|youtu\.be\/)([A-Za-z0-9_-]{6,})/i,
  )
  const ytId = ytMatch?.[1] || ''
  if (ytId) {
    const weakThumb =
      !thumb ||
      /favicon|googleusercontent|gstatic\.com\/youtube|ytimg\.com\/.*\/default\.jpg/i.test(thumb) ||
      thumb.length < 12
    if (weakThumb) {
      thumb = `https://i.ytimg.com/vi/${ytId}/hqdefault.jpg`
    }
  }

  const displayTitle =
    title || source || platform || (ytId ? 'YouTube' : t('prompts.detail.modalEnrichedVideoFallback'))
  const meta = [platform || (ytId ? 'YouTube' : ''), source, duration, date].filter(Boolean)

  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="group flex gap-3 overflow-hidden rounded-xl border border-zinc-200/90 bg-white p-2 pr-3 shadow-sm ring-1 ring-black/[0.03] transition-colors hover:border-emerald-800/35 dark:border-zinc-700 dark:bg-zinc-900 dark:hover:border-emerald-500/35"
    >
      <div className="relative h-[76px] w-[136px] shrink-0 overflow-hidden rounded-lg bg-zinc-900">
        {thumb ? (
          <img
            src={thumb}
            alt=""
            className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-[1.03]"
            loading="lazy"
            referrerPolicy="no-referrer"
          />
        ) : (
          <div className="flex h-full w-full items-center justify-center bg-gradient-to-br from-zinc-800 to-zinc-950" />
        )}
        <span
          className="absolute inset-0 flex items-center justify-center bg-black/25 text-white opacity-90"
          aria-hidden
        >
          <span className="flex h-9 w-9 items-center justify-center rounded-full bg-black/65 text-sm shadow-md ring-1 ring-white/20">
            ▶
          </span>
        </span>
        {duration ? (
          <span className="absolute bottom-1.5 right-1.5 rounded bg-black/80 px-1.5 py-0.5 text-[10px] font-medium tabular-nums text-white">
            {duration}
          </span>
        ) : null}
      </div>
      <div className="min-w-0 flex-1 py-1">
        <p className="text-sm font-semibold leading-snug text-crece-ink line-clamp-2 dark:text-zinc-100">
          {displayTitle}
        </p>
        {meta.length > 0 ? (
          <p className="mt-1 text-[11px] leading-snug text-crece-muted line-clamp-2">{meta.join(' · ')}</p>
        ) : (
          <p className="mt-1 text-[11px] text-crece-muted truncate">{url.replace(/^https?:\/\//i, '')}</p>
        )}
      </div>
    </a>
  )
}

function AdRow({ ad }) {
  const title = safeStr(ad.title)
  const url = safeStr(ad.url)
  const domain = safeStr(ad.domain)
  if (!title && !url) return null
  const inner = (
    <>
      <p className="text-xs font-medium text-crece-ink line-clamp-2">{title || domain || url}</p>
      {domain ? <p className="text-[10px] text-amber-800/90">{domain}</p> : null}
    </>
  )
  return (
    <li className="rounded-lg border border-amber-100/90 bg-amber-50/40 px-3 py-2">
      {url ? (
        <a href={url} target="_blank" rel="noopener noreferrer" className="block hover:underline">
          {inner}
        </a>
      ) : (
        inner
      )}
    </li>
  )
}

/** ChatGPT sponsored ad (Cloro result.ads): brand + carousel cards. */
function ChatgptSponsoredAd({ ad, t }) {
  const brand = ad?.brand && typeof ad.brand === 'object' ? ad.brand : {}
  const brandName = safeStr(brand.name) || t('prompts.detail.modalEnrichedAdBrandFallback')
  const brandUrl = safeStr(brand.url)
  const favicon = safeStr(brand.favicon)
  const [failedFavicon, setFailedFavicon] = useState('')
  const cards = Array.isArray(ad?.cards) ? ad.cards : []
  const visibility = safeStr(ad?.visibility).toLowerCase()
  const rendered = ad?.rendered === true

  return (
    <article className="rounded-xl border border-amber-200/80 bg-amber-50/50 p-3 shadow-sm ring-1 ring-amber-900/[0.04] dark:border-amber-500/25 dark:bg-amber-950/30">
      <div className="flex items-center gap-2.5">
        <div className="h-8 w-8 shrink-0 overflow-hidden rounded-lg bg-white ring-1 ring-amber-200/80 dark:bg-zinc-900 dark:ring-amber-500/30">
          {favicon && failedFavicon !== favicon ? (
            <img
              src={favicon}
              alt=""
              className="h-full w-full object-contain"
              onError={() => setFailedFavicon(favicon)}
            />
          ) : (
            <div className="flex h-full w-full items-center justify-center text-[10px] text-amber-700/70">Ad</div>
          )}
        </div>
        <div className="min-w-0 flex-1">
          {brandUrl ? (
            <a
              href={brandUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="text-sm font-semibold text-crece-ink hover:underline dark:text-zinc-100"
            >
              {brandName}
            </a>
          ) : (
            <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{brandName}</p>
          )}
          <p className="text-[10px] uppercase tracking-wide text-amber-800/80 dark:text-amber-200/80">
            {rendered
              ? t('prompts.detail.modalEnrichedAdShown')
              : visibility === 'hidden'
                ? t('prompts.detail.modalEnrichedAdHidden')
                : t('prompts.detail.modalEnrichedAdServed')}
          </p>
        </div>
      </div>
      {cards.length > 0 ? (
        <div className="mt-2.5 grid gap-2 sm:grid-cols-2">
          {cards.slice(0, 6).map((card, i) => {
            const title = safeStr(card?.title)
            const body = safeStr(card?.body)
            const url = safeStr(card?.url)
            const img = safeStr(card?.image)
            if (!title && !url) return null
            const inner = (
              <>
                <div className="h-14 w-14 shrink-0 overflow-hidden rounded-md bg-white dark:bg-zinc-900">
                  {img ? <img src={img} alt="" className="h-full w-full object-cover" loading="lazy" /> : null}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-xs font-medium text-crece-ink line-clamp-2 dark:text-zinc-100">{title || '—'}</p>
                  {body ? <p className="mt-0.5 text-[11px] text-crece-muted line-clamp-2">{body}</p> : null}
                </div>
              </>
            )
            return url ? (
              <a
                key={url || title || i}
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                className="flex gap-2 rounded-lg border border-amber-100/90 bg-white/80 p-2 hover:border-amber-300 transition-colors dark:border-amber-500/20 dark:bg-zinc-900/60"
              >
                {inner}
              </a>
            ) : (
              <div
                key={title || i}
                className="flex gap-2 rounded-lg border border-amber-100/90 bg-white/80 p-2 dark:border-amber-500/20 dark:bg-zinc-900/60"
              >
                {inner}
              </div>
            )
          })}
        </div>
      ) : null}
    </article>
  )
}

function ProductMiniRow({ title, price, url, img }) {
  const row = (
    <>
      <div className="h-12 w-12 shrink-0 overflow-hidden rounded-md bg-zinc-100">
        {img ? <img src={img} alt="" className="h-full w-full object-cover" loading="lazy" /> : null}
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-xs font-medium text-crece-ink line-clamp-2">{title || '—'}</p>
        {price ? <p className={`text-[11px] mt-0.5 ${ENRICHED_ACCENT_TEXT}`}>{price}</p> : null}
      </div>
    </>
  )
  if (url) {
    return (
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="flex gap-2 rounded-lg border border-zinc-100 bg-white p-2 hover:border-emerald-800/35 dark:hover:border-emerald-500/35 transition-colors"
      >
        {row}
      </a>
    )
  }
  return <div className="flex gap-2 rounded-lg border border-zinc-100 bg-white p-2">{row}</div>
}

function flattenChatgptShoppingCards(cards) {
  if (!Array.isArray(cards)) return []
  const out = []
  for (const c of cards) {
    const prods = c?.products
    if (Array.isArray(prods)) {
      for (const p of prods) {
        if (p && typeof p === 'object') out.push(p)
      }
    }
  }
  return out
}

/**
 * Vista previa de mapas, videos, anuncios y productos devueltos por Cloro en la misma corrida.
 * @param {{ extracts?: Record<string, unknown>, t: (k: string, v?: object) => string }} props
 */
export function CloroEnrichedContent({ extracts, t }) {
  const [mapImgHidden, setMapImgHidden] = useState(false)

  useEffect(() => {
    setMapImgHidden(false)
  }, [extracts])

  const mapEntries = useMemo(() => (Array.isArray(extracts?.map) ? extracts.map : []), [extracts])
  const staticMapUrl = useMemo(() => {
    if (mapEntries.length === 0 || mapImgHidden) return null
    return osmStaticMapUrlFromEntries(mapEntries)
  }, [mapEntries, mapImgHidden])

  const inlineProducts = useMemo(() => {
    const raw = extracts?.inline_products
    if (!Array.isArray(raw)) return []
    return raw
      .map((row) => {
        const pr = row?.product && typeof row.product === 'object' ? row.product : row
        if (!pr || typeof pr !== 'object') return null
        const title = safeStr(pr.title)
        const url = safeStr(pr.url)
        const price = safeStr(pr.price)
        const imgs = pr.image_urls || pr.imageUrls
        const img = Array.isArray(imgs) && imgs.length ? safeStr(imgs[0]) : ''
        if (!title && !url) return null
        return { title, url, price, img }
      })
      .filter(Boolean)
  }, [extracts])

  const flatShopping = useMemo(() => flattenChatgptShoppingCards(extracts?.shopping_cards), [extracts])

  const videos = useMemo(() => {
    const raw = extracts?.aioverview_videos ?? extracts?.videos
    if (Array.isArray(raw)) return raw.filter((v) => v && typeof v === 'object')
    if (raw && typeof raw === 'object' && (raw.url || raw.link || raw.videoUrl)) return [raw]
    return []
  }, [extracts])
  const aioAds = useMemo(() => (Array.isArray(extracts?.aioverview_ads) ? extracts.aioverview_ads : []), [extracts])
  const chatgptAds = useMemo(() => chatgptAdsForDisplay(extracts), [extracts])

  const hotels = useMemo(() => (Array.isArray(extracts?.hotels) ? extracts.hotels : []), [extracts])
  const places = useMemo(() => (Array.isArray(extracts?.places) ? extracts.places : []), [extracts])

  const hasAnything =
    mapEntries.length > 0 ||
    inlineProducts.length > 0 ||
    flatShopping.length > 0 ||
    videos.length > 0 ||
    aioAds.length > 0 ||
    chatgptAds.length > 0 ||
    hotels.length > 0 ||
    places.length > 0

  if (!hasAnything) return null

  return (
    <div className="mb-5 space-y-5" data-cloro-enriched>
      {mapEntries.length > 0 ? (
        <section>
          <h3 className={ENRICHED_SECTION_TITLE}>{t('prompts.detail.modalEnrichedMapHeading')}</h3>
          {staticMapUrl ? (
            <div className="mb-3 overflow-hidden rounded-xl border border-zinc-200/90 bg-zinc-50 shadow-sm">
              <img
                src={staticMapUrl}
                alt={t('prompts.detail.modalEnrichedMapPreviewAlt')}
                className="h-auto w-full max-h-[200px] object-cover"
                loading="lazy"
                onError={() => setMapImgHidden(true)}
              />
            </div>
          ) : null}
          <div className="grid gap-2 sm:grid-cols-1">
            {mapEntries.map((entry, i) => (
              <MapPlaceCard key={entry.id || entry.name || i} entry={entry} t={t} />
            ))}
          </div>
        </section>
      ) : null}

      {videos.length > 0 ? (
        <section>
          <h3 className={ENRICHED_SECTION_TITLE}>{t('prompts.detail.modalEnrichedVideosHeading')}</h3>
          <div className="grid gap-2">
            {videos.map((v, i) => (
              <VideoCard key={v.url || i} v={v} t={t} />
            ))}
          </div>
        </section>
      ) : null}

      {chatgptAds.length > 0 ? (
        <section>
          <h3 className={ENRICHED_SECTION_TITLE}>{t('prompts.detail.modalEnrichedChatgptAdsHeading')}</h3>
          <div className="space-y-2.5">
            {chatgptAds.map((ad, i) => (
              <ChatgptSponsoredAd
                key={ad?.brand?.url || ad?.brand?.name || ad?.adsResponseIndex || i}
                ad={ad}
                t={t}
              />
            ))}
          </div>
        </section>
      ) : null}

      {aioAds.length > 0 ? (
        <section>
          <h3 className={ENRICHED_SECTION_TITLE}>{t('prompts.detail.modalEnrichedAdsHeading')}</h3>
          <ul className="space-y-2">
            {aioAds.map((ad, i) => (
              <AdRow key={ad.url || ad.title || i} ad={ad} />
            ))}
          </ul>
        </section>
      ) : null}

      {inlineProducts.length > 0 ? (
        <section>
          <h3 className={ENRICHED_SECTION_TITLE}>{t('prompts.detail.modalEnrichedProductsHeading')}</h3>
          <div className="grid gap-2">
            {inlineProducts.map((p, i) => (
              <ProductMiniRow key={p.url || p.title || i} title={p.title} price={p.price} url={p.url} img={p.img} />
            ))}
          </div>
        </section>
      ) : null}

      {flatShopping.length > 0 ? (
        <section>
          <h3 className={ENRICHED_SECTION_TITLE}>{t('prompts.detail.modalEnrichedShoppingHeading')}</h3>
          <div className="grid gap-2">
            {flatShopping.slice(0, 12).map((p, i) => {
              const title = safeStr(p.title || p.product_name)
              const url = safeStr(p.url)
              const price = safeStr(p.price)
              const imgs = p.image_urls || p.imageUrls
              const img = Array.isArray(imgs) && imgs.length ? safeStr(imgs[0]) : safeStr(p.imageUrl)
              return <ProductMiniRow key={url || title || i} title={title} price={price} url={url} img={img} />
            })}
          </div>
        </section>
      ) : null}

      {hotels.length > 0 || places.length > 0 ? (
        <section>
          <h3 className={ENRICHED_SECTION_TITLE}>{t('prompts.detail.modalEnrichedTravelHeading')}</h3>
          <div className="grid gap-2">
            {[...hotels, ...places].slice(0, 12).map((pl, i) => {
              const name = safeStr(pl.name || pl.title || pl.hotel_name)
              const url = safeStr(pl.url || pl.link)
              const lat = pl.latitude ?? pl.lat
              const lng = pl.longitude ?? pl.lng ?? pl.lon
              const ext = googleMapsUrl(typeof lat === 'number' ? lat : null, typeof lng === 'number' ? lng : null, name) || url
              const img = safeStr(pl.image || pl.thumbnail || (Array.isArray(pl.images) ? pl.images[0] : ''))
              return <ProductMiniRow key={ext || name || i} title={name} price="" url={ext} img={img} />
            })}
          </div>
        </section>
      ) : null}
    </div>
  )
}

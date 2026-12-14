import { useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'
import { providerLabels } from '../api'
import { prepareLlmMarkdownForDisplay } from '../utils/llmMarkdownParse.js'
import { CloroEnrichedContent } from './CloroEnrichedContent.jsx'
import { LlmResponseMarkdown } from './LlmResponseMarkdown.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import {
  variationMatchesForUiScan,
} from '../utils/brandLiteralMatch.js'
import { chatgptAdsForDisplay } from '../utils/chatgptAds.js'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'

/** Emoji bandera desde ISO 3166-1 alpha-2 */
function countryFlagEmoji(iso) {
  if (!iso || typeof iso !== 'string' || iso.length !== 2) return '🌐'
  const u = iso.toUpperCase()
  try {
    return String.fromCodePoint(...[...u].map((c) => 0x1f1e6 - 65 + c.charCodeAt(0)))
  } catch {
    return '🌐'
  }
}

function countryLabel(iso, localeTag) {
  if (!iso || typeof iso !== 'string' || iso.length !== 2) return ''
  const u = iso.toUpperCase()
  try {
    return new Intl.DisplayNames([localeTag || 'es-AR'], { type: 'region' }).of(u) || u
  } catch {
    return u
  }
}

function normalizeVariations(variations) {
  if (!Array.isArray(variations)) return []
  const uniq = new Set()
  for (const raw of variations) {
    const v = String(raw || '').trim()
    if (!v) continue
    uniq.add(v)
  }
  return [...uniq]
}

/** El resaltado usa las mismas variantes que el punto verde. Sin hits del servidor, se deja el texto como está. */
function brandsMatchingHits(brands, variations, hits) {
  if (!Array.isArray(brands) || !Array.isArray(hits)) return brands
  const allow = (value) => {
    const key = String(value || '').trim()
    if (!key) return false
    const idx = variations.indexOf(key)
    if (idx === -1) return true
    return hits[idx] === true
  }
  return brands.map((brand) => {
    if (!brand?.isOwnBrand) return brand
    return {
      ...brand,
      name: allow(brand.name) ? brand.name : '',
      aliases: (Array.isArray(brand.aliases) ? brand.aliases : []).filter(allow),
    }
  })
}

function sourceHostname(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url || ''
  }
}

function _cloroBlockCount(v) {
  if (Array.isArray(v)) return v.length
  if (v && typeof v === 'object') return 1
  return 0
}

/** Resumen de `cloro_extracts` por proveedor (misma corrida del modal). */
function cloroExtractSummaryLines(ex, t, provider) {
  if (!ex || typeof ex !== 'object') return []
  const lines = []
  const pv = (provider || '').toLowerCase()
  if (_cloroBlockCount(ex.map) > 0) lines.push(t('prompts.detail.modalCloroMap', { n: _cloroBlockCount(ex.map) }))
  if (_cloroBlockCount(ex.inline_products) > 0) {
    lines.push(t('prompts.detail.modalCloroInlineProducts', { n: _cloroBlockCount(ex.inline_products) }))
  }
  if (_cloroBlockCount(ex.shopping_cards) > 0) {
    lines.push(
      pv === 'perplexity'
        ? t('prompts.detail.modalCloroShoppingCardsPx', { n: _cloroBlockCount(ex.shopping_cards) })
        : t('prompts.detail.modalCloroShoppingCards', { n: _cloroBlockCount(ex.shopping_cards) }),
    )
  }
  if (_cloroBlockCount(ex.aioverview_videos) > 0 || _cloroBlockCount(ex.videos) > 0) {
    lines.push(
      t('prompts.detail.modalCloroAioVideos', {
        n: _cloroBlockCount(ex.aioverview_videos) || _cloroBlockCount(ex.videos),
      }),
    )
  }
  if (_cloroBlockCount(ex.aioverview_ads) > 0) {
    lines.push(t('prompts.detail.modalCloroAioAds', { n: _cloroBlockCount(ex.aioverview_ads) }))
  }
  const chatgptAdsN = chatgptAdsForDisplay(ex).length
  if (chatgptAdsN > 0) {
    lines.push(t('prompts.detail.modalCloroChatgptAds', { n: chatgptAdsN }))
  }
  if (_cloroBlockCount(ex.aioverview_map) > 0) {
    lines.push(t('prompts.detail.modalCloroAioMap', { n: _cloroBlockCount(ex.aioverview_map) }))
  }
  if (_cloroBlockCount(ex.hotels) > 0) lines.push(t('prompts.detail.modalCloroHotels', { n: _cloroBlockCount(ex.hotels) }))
  if (_cloroBlockCount(ex.places) > 0) lines.push(t('prompts.detail.modalCloroPlaces', { n: _cloroBlockCount(ex.places) }))
  return lines
}

/**
 * @param {{
 *   open: boolean,
 *   onClose: () => void,
 *   provider: string,
 *   countryIso: string,
 *   promptText: string,
 *   run: { response_text?: string, sources?: unknown[], cloro_extracts?: Record<string, unknown>, brand_mentioned?: boolean, position?: number|null, run_index?: number },
 *   variations: string[],
 *   brands?: Array<{ name: string, domain?: string|null, isOwnBrand?: boolean, aliases?: string[] }>,
 * }} props
 */
export function PromptRunDetailModal({
  open,
  onClose,
  provider,
  countryIso,
  promptText,
  run,
  variations,
  brands = [],
}) {
  const { t, localeTag } = useI18n()
  const [showAllSources, setShowAllSources] = useState(false)

  const textRaw = (run?.response_text || '').trim()
  const cleanVariations = normalizeVariations(variations)
  const text = useMemo(() => {
    if (!open || !textRaw) return ''
    return prepareLlmMarkdownForDisplay(textRaw, {
      provider,
      extracts: run?.cloro_extracts,
      variations: cleanVariations,
    })
  }, [open, textRaw, run?.cloro_extracts, provider, cleanVariations])
  const hitFlags = cleanVariations.map((v, i) => {
    const serverHit = Array.isArray(run?.variation_hits) ? run.variation_hits[i] : undefined
    return typeof serverHit === 'boolean' ? serverHit : variationMatchesForUiScan(textRaw, v)
  })
  const anyBrandHit = hitFlags.some(Boolean)
  const brandsForText = brandsMatchingHits(brands, cleanVariations, run?.variation_hits)
  const sources = Array.isArray(run?.sources) ? run.sources.filter((s) => s && typeof s === 'object') : []
  const cloroExtraLines = cloroExtractSummaryLines(run?.cloro_extracts, t, provider)
  const previewLimit = 6
  const visibleSources = showAllSources ? sources : sources.slice(0, previewLimit)

  useEffect(() => {
    if (!open) {
      setShowAllSources(false)
      return
    }
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = prev
    }
  }, [open, onClose])

  if (!open) return null

  const providerName = providerLabels[provider] || provider
  const flag = countryFlagEmoji(countryIso)
  const countryName = countryLabel(countryIso, localeTag)

  const modal = (
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center p-3 sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-labelledby="prompt-run-modal-title"
    >
      <button
        type="button"
        className="absolute inset-0 bg-black/60 backdrop-blur-[2px] cursor-default border-0 w-full"
        aria-label={t('common.close')}
        onClick={onClose}
      />
      <div className="relative flex max-h-[min(92vh,900px)] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl ring-1 ring-black/5 md:flex-row">
        {/* Columna principal: conversación */}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col border-gray-200 md:border-r">
          <header className="flex shrink-0 flex-wrap items-center gap-3 border-b border-gray-100 bg-white px-4 py-3">
            <LlmProviderIcon provider={provider} size="sm" />
            <span id="prompt-run-modal-title" className="text-sm font-semibold text-crece-ink">
              {providerName}
            </span>
            <span
              className="inline-flex items-center gap-1.5 rounded-full bg-gray-100 px-2.5 py-1 text-xs font-medium text-crece-muted"
              title={countryName}
            >
              <span className="text-base leading-none" aria-hidden>
                {flag}
              </span>
              <span>{countryIso?.toUpperCase() || '—'}</span>
            </span>
            <button
              type="button"
              onClick={onClose}
              className="ml-auto flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-crece-muted hover:bg-gray-100 hover:text-crece-ink md:hidden"
              aria-label={t('common.close')}
            >
              ✕
            </button>
          </header>

          <div className="min-h-0 flex-1 overflow-y-auto overflow-x-auto px-4 py-5 sm:px-6">
            {/* Burbuja usuario (prompt) */}
            <div className="mb-6 flex justify-end">
              <div className="max-w-[min(100%,560px)] rounded-2xl rounded-tr-md bg-gray-100 px-4 py-3 text-left text-sm leading-relaxed text-crece-ink shadow-sm">
                {promptText || '—'}
              </div>
            </div>

            {/* Respuesta del modelo */}
            <div className="flex gap-3">
              <div className="shrink-0 pt-0.5">
                <LlmProviderIcon provider={provider} size="sm" />
              </div>
              <div className="min-w-0 flex-1">
                {!text ? (
                  <p className="text-sm text-amber-800 bg-amber-50 border border-amber-100 rounded-xl px-3 py-2">
                    {t('prompts.detail.modalNoResponse')}
                  </p>
                ) : (
                  <div>
                    <CloroEnrichedContent extracts={run?.cloro_extracts} t={t} />
                    <LlmResponseMarkdown text={text} variations={cleanVariations.filter((_, i) => hitFlags[i])} brands={brandsForText} />
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Sidebar: detalles y fuentes (solo desktop; en mobile el mapa/productos ya van en la columna principal) */}
        <aside className="hidden md:flex max-h-none w-[min(100%,300px)] shrink-0 flex-col border-l border-gray-200 bg-gray-50/95">
          <div className="flex shrink-0 items-center justify-between border-b border-gray-200/80 px-4 py-3">
            <h2 className="text-sm font-bold text-crece-ink">{t('prompts.detail.modalDetails')}</h2>
            <button
              type="button"
              onClick={onClose}
              className="flex h-8 w-8 items-center justify-center rounded-lg text-crece-muted hover:bg-gray-200 hover:text-crece-ink"
              aria-label={t('common.close')}
            >
              ✕
            </button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4 space-y-5">
            <section>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-crece-muted mb-2">
                {t('prompts.detail.modalBrands')}
              </h3>
              {cleanVariations.length === 0 ? (
                <p className="text-xs text-crece-muted">{t('prompts.detail.modalBrandsEmpty')}</p>
              ) : (
                <ul className="space-y-2">
                  {cleanVariations.map((v, i) => {
                    const hit = hitFlags[i]
                    return (
                      <li
                        key={i}
                        className="flex items-center justify-between gap-2 rounded-lg bg-white px-3 py-2 text-sm border border-gray-100 shadow-sm"
                      >
                        <span className="font-medium text-crece-ink truncate">{v}</span>
                        <span
                          className={`shrink-0 h-2 w-2 rounded-full ${hit ? 'bg-emerald-500' : 'bg-gray-300'}`}
                          title={hit ? t('prompts.detail.modalBrandInText') : t('prompts.detail.modalBrandNotInText')}
                        />
                      </li>
                    )
                  })}
                </ul>
              )}
              {anyBrandHit && run?.position != null ? (
                <p className="mt-2 text-xs text-crece-muted">
                  {t('prompts.detail.modalApproxPosition')} <strong>{run.position}</strong>
                </p>
              ) : null}
            </section>

            {cloroExtraLines.length > 0 ? (
              <section>
                <h3 className="text-[11px] font-semibold uppercase tracking-wide text-crece-muted mb-2">
                  {t('prompts.detail.modalCloroExtrasTitle')}
                </h3>
                <p className="text-[10px] text-crece-muted leading-snug mb-2">{t('prompts.detail.modalCloroExtrasHintShort')}</p>
                <ul className="space-y-1.5">
                  {cloroExtraLines.map((line, i) => (
                    <li
                      key={i}
                      className="text-xs font-medium text-crece-ink rounded-lg bg-white px-3 py-2 border border-violet-100 shadow-sm"
                    >
                      {line}
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            <section>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-crece-muted mb-2">
                {t('prompts.detail.modalSources')}
              </h3>
              {sources.length === 0 ? (
                <p className="text-xs text-crece-muted">{t('prompts.detail.modalSourcesEmpty')}</p>
              ) : (
                <ul className="space-y-3">
                  {visibleSources.map((s, i) => {
                    const url = typeof s.url === 'string' ? s.url.trim() : ''
                    const label = (s.label || s.title || url || t('prompts.detail.modalLinkFallback')).trim()
                    const inner = (
                      <>
                        <FaviconWithFallbacks
                          hostOrUrl={url}
                          size={20}
                          sources="cdn"
                          className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center"
                          imgClassName="h-5 w-5 rounded object-contain"
                          fallback={<span className="h-5 w-5 shrink-0 rounded bg-gray-200" />}
                        />
                        <span className="min-w-0 flex-1">
                          <span className="block text-xs font-semibold text-crece-ink dark:text-white group-hover:underline group-hover:text-emerald-900 dark:group-hover:text-emerald-300 line-clamp-2">
                            {label}
                          </span>
                          {url ? (
                            <span className="block text-[10px] text-crece-muted truncate mt-0.5" title={url}>
                              {sourceHostname(url)}
                            </span>
                          ) : null}
                        </span>
                      </>
                    )
                    return (
                      <li key={i}>
                        {url ? (
                          <a
                            href={url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="group flex gap-2.5 rounded-lg p-1 -m-1 hover:bg-white/80 dark:hover:bg-white/10 transition-colors"
                          >
                            {inner}
                          </a>
                        ) : (
                          <div className="group flex gap-2.5 rounded-lg p-1 -m-1 opacity-80">{inner}</div>
                        )}
                      </li>
                    )
                  })}
                </ul>
              )}
              {sources.length > previewLimit ? (
                <button
                  type="button"
                  onClick={() => setShowAllSources((v) => !v)}
                  className="mt-3 text-xs font-semibold text-emerald-900 hover:text-emerald-950 hover:underline dark:text-emerald-400 dark:hover:text-emerald-300"
                >
                  {showAllSources
                    ? t('prompts.detail.modalShowLess')
                    : t('prompts.detail.modalShowAll', { n: sources.length })}
                </button>
              ) : null}
            </section>
          </div>
        </aside>
      </div>
    </div>
  )

  return createPortal(modal, document.body)
}

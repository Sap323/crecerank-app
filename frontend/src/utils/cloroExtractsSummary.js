import { chatgptAdsForDisplay } from './chatgptAds.js'

/** LLMs cuyo monitor de Cloro puede devolver bloques estructurados (mapa, productos, etc.). */
export const PROVIDERS_WITH_CLORO_EXTRA_COLUMN = new Set(['chatgpt', 'aioverview', 'perplexity'])

export function nonemptyBlockCount(v) {
  if (Array.isArray(v)) return v.length
  if (v && typeof v === 'object') return 1
  return 0
}

/**
 * Etiquetas cortas para la columna «Extra» (una corrida).
 * @param {Record<string, unknown>|null|undefined} extracts
 * @param {(k: string) => string} t
 * @returns {string[]}
 */
export function cloroExtrasTableLabels(extracts, t) {
  if (!extracts || typeof extracts !== 'object') return []
  const n = nonemptyBlockCount
  const out = []
  if (n(extracts.map) || n(extracts.aioverview_map)) out.push(t('prompts.detail.runsExtraMap'))
  if (n(extracts.inline_products) || n(extracts.shopping_cards)) out.push(t('prompts.detail.runsExtraProducts'))
  if (n(extracts.aioverview_videos)) out.push(t('prompts.detail.runsExtraVideo'))
  if (n(extracts.aioverview_ads) || chatgptAdsForDisplay(extracts).length > 0) {
    out.push(t('prompts.detail.runsExtraAds'))
  }
  if (n(extracts.hotels) || n(extracts.places)) out.push(t('prompts.detail.runsExtraTravel'))
  return [...new Set(out)]
}

export function cloroExtrasTableCell(extracts, t) {
  const labels = cloroExtrasTableLabels(extracts, t)
  if (!labels.length) return null
  return labels.join(' · ')
}

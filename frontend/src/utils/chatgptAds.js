/**
 * ChatGPT sponsored ads from Cloro (`result.ads` → `cloro_extracts.ads`).
 * Schema: https://docs.cloro.dev/api-reference/endpoint/chatgpt/ads
 *
 * Prefer `rendered: true` for user-visible impressions. `visibility: "hidden"`
 * means OpenAI filtered the ad (never shown).
 */

export function chatgptAdsFromExtracts(extracts) {
  if (!extracts || typeof extracts !== 'object') return []
  return Array.isArray(extracts.ads) ? extracts.ads.filter((a) => a && typeof a === 'object') : []
}

/** True when at least one ad was actually shown to the user. */
export function chatgptAdsWereShown(extracts) {
  const ads = chatgptAdsFromExtracts(extracts)
  if (!ads.length) return false
  const hasRenderedFlag = ads.some((a) => typeof a.rendered === 'boolean')
  if (hasRenderedFlag) {
    return ads.some(
      (a) => a.rendered === true && String(a.visibility || 'allowed').toLowerCase() !== 'hidden',
    )
  }
  // Legacy payloads without rendered/visibility: any ad with a brand counts.
  return ads.some((a) => a.brand && typeof a.brand === 'object' && (a.brand.name || a.brand.url))
}

/** Ads to display in the prompt detail (prefer rendered; else served non-hidden brands). */
export function chatgptAdsForDisplay(extracts) {
  const ads = chatgptAdsFromExtracts(extracts)
  if (!ads.length) return []
  const shown = ads.filter(
    (a) => a.rendered === true && String(a.visibility || 'allowed').toLowerCase() !== 'hidden',
  )
  if (shown.length) return shown
  // Cloro a veces marca rendered=false aunque el scrape traiga Ad/Sponsored en el markdown.
  return ads.filter(
    (a) =>
      String(a.visibility || 'allowed').toLowerCase() !== 'hidden' &&
      a.brand &&
      typeof a.brand === 'object' &&
      (a.brand.name || a.brand.url),
  )
}

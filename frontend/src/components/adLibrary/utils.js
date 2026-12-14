export function formatDate(value, withTime = false) {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString(undefined, withTime
      ? { dateStyle: 'medium', timeStyle: 'short' }
      : { dateStyle: 'medium' })
  } catch {
    return value
  }
}

export function dateFilterStart(value) {
  return value ? `${value}T00:00:00.000Z` : ''
}

export function dateFilterEnd(value) {
  return value ? `${value}T23:59:59.999Z` : ''
}

export const fieldClass =
  'w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100'

export const secondaryButtonClass =
  'rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm font-semibold text-crece-ink hover:bg-gray-50 disabled:opacity-40 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800'

function recencyMs(value) {
  const ms = Date.parse(value || '')
  return Number.isFinite(ms) ? ms : 0
}

export function sortLibraryAds(ads) {
  return [...(Array.isArray(ads) ? ads : [])].sort((a, b) => {
    const last = recencyMs(b.last_seen_at) - recencyMs(a.last_seen_at)
    if (last) return last
    const first = recencyMs(b.first_seen_at) - recencyMs(a.first_seen_at)
    if (first) return first
    return String(b.id || '').localeCompare(String(a.id || ''))
  })
}

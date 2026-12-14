/**
 * Identificación estable en PostHog: siempre el UUID del usuario en BD.
 * Evita funnels rotos (signup con email vs eventos posteriores con user.id).
 */

/**
 * @param {import('posthog-js').PostHog | null | undefined} posthog
 * @param {{ id?: string, user_id?: string, email?: string, name?: string, plan?: string, plan_name?: string } | null | undefined} user
 */
export function identifyCreceUser(posthog, user) {
  if (!posthog || !user) return
  const id = user.id ?? user.user_id
  if (!id) return
  posthog.identify(String(id), {
    email: user.email || undefined,
    name: user.name || undefined,
    plan: user.plan ?? user.plan_name ?? undefined,
  })
}

/**
 * @param {import('posthog-js').PostHog | null | undefined} posthog
 * @param {string} email
 */
export function identifyCreceUserByEmail(posthog, email) {
  if (!posthog || !email) return
  const e = String(email).trim().toLowerCase()
  if (!e) return
  posthog.identify(e, { email: e })
}

const ONCE_PREFIX = 'crece.ph.once.'

/**
 * @param {import('posthog-js').PostHog | null | undefined} posthog
 * @param {string} event
 * @param {Record<string, unknown>} properties
 * @param {string} dedupeKey
 */
export function capturePosthogOnce(posthog, event, properties, dedupeKey) {
  if (!posthog || typeof posthog.capture !== 'function') return false
  const key = `${ONCE_PREFIX}${dedupeKey}`
  try {
    if (sessionStorage.getItem(key) === '1') return false
    sessionStorage.setItem(key, '1')
  } catch {
    /* private mode */
  }
  posthog.capture(event, properties)
  return true
}

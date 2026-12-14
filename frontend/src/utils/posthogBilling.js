/** Precios alineados con BillingPlanCards / app/plans.py */
const PLAN_PRICE_USD = {
  inicial: 49,
  profesional: 89,
  agencia: 299,
}

/**
 * @param {{ id?: string, email?: string, plan?: string, plan_stored?: string, subscription_blocked?: boolean } | null | undefined} user
 */
export function billingPersonProps(user) {
  if (!user) return {}
  return {
    user_id: user.id != null ? String(user.id) : undefined,
    email: user.email || undefined,
    plan: user.plan || undefined,
    plan_stored: user.plan_stored || undefined,
    subscription_blocked: user.subscription_blocked === true,
    trial_active: user.plan === 'prueba' || user.plan_stored === 'prueba',
  }
}

/**
 * Asegura que PostHog envíe el evento antes de un reload/redirect.
 * Sin esto, `billing_checkout_success` se pierde casi siempre.
 * @param {import('posthog-js').PostHog | null | undefined} posthog
 */
export async function flushPosthog(posthog) {
  if (!posthog) return
  try {
    if (typeof posthog.flush === 'function') {
      await Promise.resolve(posthog.flush())
      return
    }
  } catch {
    /* ignore */
  }
  // Fallback: dar tiempo al beacon/XHR antes de reload.
  await new Promise((r) => setTimeout(r, 250))
}

/**
 * Usuario entró a una superficie de planes / pago.
 * @param {import('posthog-js').PostHog | null | undefined} posthog
 * @param {{
 *   surface: 'pagos' | 'perfil' | 'trial_paywall',
 *   user?: object,
 *   reason?: string,
 *   polar_checkout_enabled?: boolean,
 *   current_plan?: string | null,
 * }} props
 */
export function captureBillingPageViewed(posthog, props) {
  if (!posthog || typeof posthog.capture !== 'function') return
  const { surface, user, reason, polar_checkout_enabled, current_plan } = props || {}
  if (!surface) return
  posthog.capture('billing_page_viewed', {
    surface,
    reason: reason || undefined,
    polar_checkout_enabled: polar_checkout_enabled === true ? true : polar_checkout_enabled === false ? false : undefined,
    current_plan: current_plan || user?.plan_stored || user?.plan || undefined,
    ...billingPersonProps(user),
  })
}

/**
 * Clic en «Contratar» / comprar un plan.
 * @param {import('posthog-js').PostHog | null | undefined} posthog
 * @param {{
 *   surface: 'pagos' | 'perfil' | 'trial_paywall',
 *   plan: string,
 *   user?: object,
 *   polar_checkout_enabled?: boolean,
 *   current_plan?: string | null,
 * }} props
 */
export function captureBillingPurchaseClicked(posthog, props) {
  if (!posthog || typeof posthog.capture !== 'function') return
  const { surface, plan, user, polar_checkout_enabled, current_plan } = props || {}
  if (!surface || !plan) return
  const planKey = String(plan).toLowerCase()
  posthog.capture('billing_purchase_clicked', {
    surface,
    plan: planKey,
    price_usd: PLAN_PRICE_USD[planKey] ?? undefined,
    polar_checkout_enabled: polar_checkout_enabled === true,
    current_plan: current_plan || user?.plan_stored || user?.plan || undefined,
    ...billingPersonProps(user),
  })
}

/**
 * Checkout Polar abierto tras el clic (embed creado).
 */
export function captureBillingCheckoutStarted(posthog, props) {
  if (!posthog || typeof posthog.capture !== 'function') return
  const { surface, plan, user, checkout_id } = props || {}
  if (!surface || !plan) return
  const planKey = String(plan).toLowerCase()
  posthog.capture('billing_checkout_started', {
    surface,
    plan: planKey,
    price_usd: PLAN_PRICE_USD[planKey] ?? undefined,
    checkout_id: checkout_id || undefined,
    ...billingPersonProps(user),
  })
}

export function captureBillingCheckoutSuccess(posthog, props) {
  if (!posthog || typeof posthog.capture !== 'function') return
  const { surface, plan, user, checkout_id, source } = props || {}
  if (!surface || !plan) return
  const planKey = String(plan).toLowerCase()
  posthog.capture('billing_checkout_success', {
    surface,
    plan: planKey,
    price_usd: PLAN_PRICE_USD[planKey] ?? undefined,
    checkout_id: checkout_id || undefined,
    source: source || undefined,
    ...billingPersonProps(user),
  })
}

export function captureBillingCheckoutClosed(posthog, props) {
  if (!posthog || typeof posthog.capture !== 'function') return
  const { surface, plan, user, paid, checkout_id } = props || {}
  if (!surface || !plan) return
  const planKey = String(plan).toLowerCase()
  posthog.capture('billing_checkout_closed', {
    surface,
    plan: planKey,
    paid: paid === true,
    checkout_id: checkout_id || undefined,
    ...billingPersonProps(user),
  })
}

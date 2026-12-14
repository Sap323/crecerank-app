/**
 * Código de referido, aparte del UTM. Primer toque durante 30 días.
 */

const STORAGE_KEY = 'crece.referral.v1'
const VISITOR_KEY = 'crece.referral.visitor'
const MAX_AGE_MS = 30 * 24 * 60 * 60 * 1000
const SLUG_RE = /^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])$/

function readRaw() {
  if (typeof localStorage === 'undefined') return null
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null')
    if (!parsed || typeof parsed !== 'object') return null
    const code = String(parsed.code || '').trim().toLowerCase()
    const at = Number(parsed.at)
    if (!SLUG_RE.test(code) || !Number.isFinite(at)) return null
    return { code, at }
  } catch {
    return null
  }
}

export function referralVisitorId() {
  if (typeof localStorage === 'undefined') return ''
  try {
    let id = localStorage.getItem(VISITOR_KEY) || ''
    if (!/^[A-Za-z0-9_-]{8,64}$/.test(id)) {
      id = (typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `v${Date.now().toString(36)}`).replace(
        /[^A-Za-z0-9_-]/g,
        '',
      )
      if (id.length < 8) id = `${id}visitorid`.slice(0, 36)
      localStorage.setItem(VISITOR_KEY, id.slice(0, 64))
    }
    return localStorage.getItem(VISITOR_KEY) || ''
  } catch {
    return ''
  }
}

/** Código vigente, o vacío si venció. */
export function getReferralCode() {
  const current = readRaw()
  if (!current) return ''
  if (Date.now() - current.at >= MAX_AGE_MS) {
    try {
      localStorage.removeItem(STORAGE_KEY)
    } catch {
      /* private mode */
    }
    return ''
  }
  return current.code
}

/**
 * Guarda `?ref=` solo si no hay uno vigente.
 * Devuelve counted=true cuando hay que avisar al servidor.
 */
export function captureReferral(loc = typeof window !== 'undefined' ? window.location : null) {
  const params = new URLSearchParams(loc?.search || '')
  const incoming = String(params.get('ref') || '').trim().toLowerCase()
  if (!SLUG_RE.test(incoming)) return { code: getReferralCode(), counted: false }
  const current = readRaw()
  const fresh = current && Date.now() - current.at < MAX_AGE_MS
  if (fresh) return { code: current.code, counted: false }
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ code: incoming, at: Date.now() }))
  } catch {
    return { code: incoming, counted: true }
  }
  return { code: incoming, counted: true }
}

export function referralDiscountSentence(t, discount) {
  if (!discount || !t) return ''
  const months = discount.months
  if (discount.type === 'percentage' && discount.percent) {
    const percent = discount.percent
    if (discount.duration === 'forever') return t('referrals.discountPercentForever', { percent })
    if (discount.duration === 'repeating') return t('referrals.discountPercentMonths', { percent, months })
    return t('referrals.discountPercentOnce', { percent })
  }
  if (discount.type === 'fixed_usd' && discount.amount_cents) {
    const amount = (discount.amount_cents / 100).toFixed(2)
    if (discount.duration === 'forever') return t('referrals.discountFixedForever', { amount })
    if (discount.duration === 'repeating') return t('referrals.discountFixedMonths', { amount, months })
    return t('referrals.discountFixedOnce', { amount })
  }
  return ''
}

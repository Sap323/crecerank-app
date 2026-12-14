/**
 * Checkout externo (Polar). En iOS no se abre: el cobro es In-App Purchase.
 * /perfil?tab=pagos es la pantalla de suscripción dentro de la app.
 */
const EXTERNAL_BILLING_HOSTS = new Set([
  'app.crecerank.com',
  'crecerank.com',
  'www.crecerank.com',
  'crecerank.onrender.com',
  'buy.polar.sh',
  'polar.sh',
  'sandbox.polar.sh',
]);

function hostnameOf(url: URL): string {
  return url.hostname.replace(/^www\./, '');
}

export function isBillingUrl(url: string): boolean {
  try {
    const target = new URL(url)
    const host = hostnameOf(target)
    const path = target.pathname.toLowerCase()
    if (path.includes('checkout')) {
      return true
    }
    if (host.endsWith('polar.sh') || host.includes('polar')) {
      return true
    }
  } catch {
    return false
  }
  return false
}

export function shouldOpenInSystemBrowser(
  url: string,
  webAppOrigin: string,
  platform?: string,
): boolean {
  if (platform === 'ios' && isBillingUrl(url)) {
    return false
  }
  try {
    const target = new URL(url)
    const app = new URL(webAppOrigin)

    if (isBillingUrl(url)) {
      return platform !== 'ios'
    }
    if (target.origin !== app.origin && EXTERNAL_BILLING_HOSTS.has(target.hostname)) {
      return platform !== 'ios'
    }
  } catch {
    return false
  }
  return false
}

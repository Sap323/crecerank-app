import { isAppleIapApp, isIosApp, isNativeApp } from './nativeApp.js'

/**
 * Misma regla que el recordatorio de prueba en sidebar / planes en Perfil:
 * plan Prueba en BD y efectivo, sin admin de plataforma.
 * Con impersonación, /auth/me usa is_platform_admin del usuario objetivo.
 */
export function isTrialPlanRestricted(user) {
  if (!isAppleIapApp() && (isIosApp() || isNativeApp() || user?.native_app_free)) return false
  if (!user || user.plan_stored !== 'prueba' || user.plan !== 'prueba') return false
  if (user.impersonating) return true
  return !user.is_platform_admin
}

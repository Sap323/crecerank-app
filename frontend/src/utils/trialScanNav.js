/**
 * Plan Prueba: un solo análisis completado; “Análisis nuevo” y enlaces equivalentes → pagos en Perfil.
 * App nativa (macOS/iOS): siempre setup, sin referencias a pagos.
 */
import { profilePaymentsPath } from './profilePaymentsNav.js'

export function setupPathOrTrialPayments(user) {
  if (user?.native_app_free) {
    return '/setup'
  }
  if (user?.trial_extra_scan_blocked) {
    return profilePaymentsPath({ reason: 'trial_second_scan' })
  }
  return '/setup'
}

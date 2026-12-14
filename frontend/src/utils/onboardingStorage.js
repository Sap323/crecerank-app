/** localStorage: tour etapa 1 (URL + keywords), tour prompts en etapa 2, dashboard. Solo aplica en viewport ≥md (OnboardingTour). */

/** Clave antigua: todo el setup en un solo flag. */
export const ONBOARDING_SETUP_LEGACY_KEY = 'crece_onboarding_setup_v1'

/**
 * Tour de la etapa 1 del formulario: dos pasos (URL → keywords) en un solo componente.
 * Al terminar 2/2 o saltar, no cambia la etapa del formulario; Continuar pasa a etapa 2.
 */
export const ONBOARDING_SETUP_STEP1_MERGED_KEY = 'crece_onboarding_setup_step1_v1'

/** Migración: tours viejos partidos en 1a/1b. */
export const ONBOARDING_SETUP_STEP1A_URL_KEY = 'crece_onboarding_setup_step1a_url_v1'
export const ONBOARDING_SETUP_STEP1B_KW_KEY = 'crece_onboarding_setup_step1b_kw_v1'

/** Etapa 2 del formulario: prompts. */
export const ONBOARDING_SETUP_STEP2_KEY = 'crece_onboarding_setup_step2_v1'

export const ONBOARDING_DASHBOARD_KEY = 'crece_onboarding_dashboard_v1'

export const ONBOARDING_GEO_PLAYBOOK_KEY = 'crece_onboarding_geo_playbook_v1'

/** Onboarding cinematográfico post-registro (antes de crear la primera marca). */
export const ONBOARDING_POST_REGISTRATION_KEY = 'crece_onboarding_post_registration_v1'

export const ONBOARDING_RESET_EVENT = 'crece-onboarding-reset'

/** @deprecated ONBOARDING_SETUP_LEGACY_KEY */
export const ONBOARDING_SETUP_KEY = ONBOARDING_SETUP_LEGACY_KEY

/** @deprecated ONBOARDING_SETUP_STEP1_MERGED_KEY */
export const ONBOARDING_SETUP_STEP1_KEY = ONBOARDING_SETUP_STEP1_MERGED_KEY

export function readOnboardingDone(key) {
  try {
    return localStorage.getItem(key) === '1'
  } catch {
    return true
  }
}

export function writeOnboardingDone(key) {
  try {
    localStorage.setItem(key, '1')
  } catch {
    /* */
  }
}

/** Tour 1 del setup (URL + keywords) ya completado o migrado. */
export function readSetupStep1TourDone() {
  return (
    readOnboardingDone(ONBOARDING_SETUP_STEP1_MERGED_KEY) ||
    readOnboardingDone(ONBOARDING_SETUP_LEGACY_KEY) ||
    (readOnboardingDone(ONBOARDING_SETUP_STEP1A_URL_KEY) &&
      readOnboardingDone(ONBOARDING_SETUP_STEP1B_KW_KEY))
  )
}

export function readSetupStep2TourDone() {
  return (
    readOnboardingDone(ONBOARDING_SETUP_STEP2_KEY) || readOnboardingDone(ONBOARDING_SETUP_LEGACY_KEY)
  )
}

function postRegistrationStorageKey(userId) {
  const id = userId != null && String(userId).trim() ? String(userId).trim() : 'anon'
  return `${ONBOARDING_POST_REGISTRATION_KEY}.${id}`
}

export function readPostRegistrationOnboardingDone(userId) {
  return readOnboardingDone(postRegistrationStorageKey(userId))
}

export function writePostRegistrationOnboardingDone(userId) {
  writeOnboardingDone(postRegistrationStorageKey(userId))
}

/** Admin «Simular primer registro»: ocultar onboarding hasta volver a pulsar simular. */
export const SIM_POST_REG_PREVIEW_DISMISSED_KEY = 'crece_post_reg_sim_preview_dismissed_v1'

export function readSimPostRegPreviewDismissed() {
  try {
    return sessionStorage.getItem(SIM_POST_REG_PREVIEW_DISMISSED_KEY) === '1'
  } catch {
    return false
  }
}

export function writeSimPostRegPreviewDismissed() {
  try {
    sessionStorage.setItem(SIM_POST_REG_PREVIEW_DISMISSED_KEY, '1')
  } catch {
    /* */
  }
}

export function clearSimPostRegPreviewDismissed() {
  try {
    sessionStorage.removeItem(SIM_POST_REG_PREVIEW_DISMISSED_KEY)
  } catch {
    /* */
  }
}

export function clearAllOnboardingFlags() {
  try {
    localStorage.removeItem(ONBOARDING_SETUP_LEGACY_KEY)
    localStorage.removeItem(ONBOARDING_SETUP_STEP1_MERGED_KEY)
    localStorage.removeItem(ONBOARDING_SETUP_STEP1A_URL_KEY)
    localStorage.removeItem(ONBOARDING_SETUP_STEP1B_KW_KEY)
    localStorage.removeItem(ONBOARDING_SETUP_STEP2_KEY)
    localStorage.removeItem(ONBOARDING_DASHBOARD_KEY)
    localStorage.removeItem(ONBOARDING_GEO_PLAYBOOK_KEY)
    Object.keys(localStorage)
      .filter((k) => k.startsWith(`${ONBOARDING_POST_REGISTRATION_KEY}.`))
      .forEach((k) => localStorage.removeItem(k))
  } catch {
    /* */
  }
}

export function notifyOnboardingReset() {
  if (typeof window === 'undefined') return
  try {
    window.dispatchEvent(new Event(ONBOARDING_RESET_EVENT))
  } catch {
    /* */
  }
}

/** Solo el tour del dashboard: para «Ver mini tutorial» sin borrar guías del setup. */
export function restartDashboardTourFromStorage() {
  try {
    localStorage.removeItem(ONBOARDING_DASHBOARD_KEY)
  } catch {
    /* */
  }
  notifyOnboardingReset()
}

export function resetAllOnboarding() {
  clearAllOnboardingFlags()
  notifyOnboardingReset()
}

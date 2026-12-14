/**
 * Avisos al terminar un análisis: animación del título de pestaña.
 */

import { startScanCompleteTabTitle, stopScanCompleteTabTitle } from './scanCompleteTabTitle.js'

export const CRECE_SCAN_COMPLETED_EVENT = 'crece-scan-completed'
export const CRECE_WATCHING_SCAN_KEY = 'crece.watchingScanId'

/**
 * @param {{ scanId?: string|null, brandUrl?: string|null, source?: string }} opts
 */
export function celebrateScanComplete(_opts = {}) {
  startScanCompleteTabTitle()
}

export function dispatchScanCompletedEvent(detail) {
  if (typeof window === 'undefined') return
  window.dispatchEvent(new CustomEvent(CRECE_SCAN_COMPLETED_EVENT, { detail: detail || {} }))
}

export function persistWatchingScanId(scanId) {
  if (!scanId) return
  try {
    sessionStorage.setItem(CRECE_WATCHING_SCAN_KEY, String(scanId).trim())
  } catch {
    /* ignore */
  }
}

export function clearWatchingScanId() {
  try {
    sessionStorage.removeItem(CRECE_WATCHING_SCAN_KEY)
  } catch {
    /* ignore */
  }
}

export function readWatchingScanId() {
  try {
    return sessionStorage.getItem(CRECE_WATCHING_SCAN_KEY)
  } catch {
    return null
  }
}

/** Al iniciar un análisis nuevo: restaurar título. */
export function resetScanCompleteCelebration() {
  stopScanCompleteTabTitle()
}

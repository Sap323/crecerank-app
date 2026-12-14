/**
 * Envío de errores del navegador al backend (/auth/client-error-report) para auditoría + correo al operador.
 * Solo con usuario autenticado (cookie / Bearer); si no hay sesión, el POST devuelve 401 y se ignora.
 */

import { reportClientErrorReport } from './api.js'

const MAX_REPORTS_PER_SESSION = 30

/** Patrones ruidosos (extensiones, loops benignos de ResizeObserver). */
const IGNORE_MESSAGE_RE = /ResizeObserver loop|chrome-extension:\/\/|moz-extension:\/\/|safari-extension:\/\//i

/** Sin mensaje, archivo ni línea: casi siempre extensión, favicon de terceros o recurso bloqueado. */
const GENERIC_WINDOW_ERROR_RE =
  /Error global sin mensaje ni archivo|Error en script\/recurso \(\?\. El navegador no expone el mensaje/i

let sessionReports = 0
let handlersInstalled = false

function shouldIgnoreMessage(message) {
  const m = (message && String(message)) || ''
  return !m.trim() || IGNORE_MESSAGE_RE.test(m)
}

/** Mensaje útil cuando ErrorEvent no trae `message` (típico: script cross-origin, recurso bloqueado). */
function describeWindowError(ev) {
  const err = ev?.error
  const msg = (ev?.message && String(ev.message).trim()) || (err && err.message) || ''
  if (msg) return msg

  const file = ev?.filename || ''
  const line = ev?.lineno
  const col = ev?.colno
  const loc =
    file !== '' || line != null || col != null
      ? `${file || '?'}:${line ?? '?'}:${col ?? '?'}`
      : ''
  if (loc)
    return `Error en script/recurso (${loc}). El navegador no expone el mensaje (suele pasar con JS de otro dominio sin CORS o con recurso bloqueado).`
  return 'Error global sin mensaje ni archivo (posible extensión del navegador, bloqueo de red o política de seguridad).'
}

function stackForWindowError(ev) {
  const err = ev?.error
  if (err && err.stack) return String(err.stack)
  const file = ev?.filename || ''
  const line = ev?.lineno
  const col = ev?.colno
  if (file || line != null || col != null) {
    return `Origen: ${file || '?'} línea ${line ?? '?'} col ${col ?? '?'}`
  }
  return ''
}

async function send(payload) {
  if (typeof window === 'undefined') return
  if (sessionReports >= MAX_REPORTS_PER_SESSION) return
  sessionReports += 1
  try {
    await reportClientErrorReport({
      kind: payload.kind || 'client_error',
      message: (payload.message && String(payload.message).slice(0, 2000)) || '',
      stack: payload.stack ? String(payload.stack).slice(0, 8000) : undefined,
      url: window.location?.href,
      route: window.location?.pathname,
      user_agent: typeof navigator !== 'undefined' ? navigator.userAgent : undefined,
      api_path: payload.api_path,
      api_status: payload.api_status,
      component_stack: payload.component_stack ? String(payload.component_stack).slice(0, 4000) : undefined,
    })
  } catch {
    /* silencio */
  }
}

/**
 * Errores globales no capturados por React.
 */
export function installGlobalClientErrorHandlers() {
  if (handlersInstalled || typeof window === 'undefined') return
  handlersInstalled = true

  window.addEventListener(
    'error',
    (ev) => {
      const message = describeWindowError(ev)
      if (shouldIgnoreMessage(message)) return
      // Evento vacío (sin error, filename ni línea): no reportar — genera spam sin acción posible.
      const err = ev?.error
      const hasLocation = Boolean(ev?.filename) || ev?.lineno != null || ev?.colno != null
      if (!err && !hasLocation && GENERIC_WINDOW_ERROR_RE.test(message)) return
      void send({
        kind: 'window_error',
        message,
        stack: stackForWindowError(ev) || undefined,
      })
    },
    true,
  )

  window.addEventListener('unhandledrejection', (ev) => {
    const reason = ev.reason
    const message =
      reason && typeof reason === 'object' && reason.message
        ? String(reason.message)
        : String(reason || 'unhandledrejection')
    if (shouldIgnoreMessage(message)) return
    const stack = reason && typeof reason === 'object' && reason.stack ? String(reason.stack) : undefined
    void send({
      kind: 'unhandled_rejection',
      message,
      stack,
    })
  })
}

/**
 * Llamar desde ErrorBoundary tras PostHog.
 */
export function reportReactBoundaryError(error, info) {
  const message = error?.message || String(error || 'ErrorBoundary')
  if (shouldIgnoreMessage(message)) return
  const componentStack = (info?.componentStack && String(info.componentStack).trim()) || ''
  void send({
    kind: 'react_boundary',
    message,
    stack: error?.stack,
    component_stack: componentStack || undefined,
  })
}

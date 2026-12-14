import { isWebMcpEnabled } from './constants.js'

/** Nombres registrados en esta pestaña (fallback si listTools no está). */
const registeredNames = []

export function hasModelContextApi() {
  return (
    typeof navigator !== 'undefined' &&
    navigator.modelContext &&
    typeof navigator.modelContext.registerTool === 'function'
  )
}

export function hasModelContextTestingApi() {
  return (
    typeof navigator !== 'undefined' &&
    navigator.modelContextTesting &&
    typeof navigator.modelContextTesting.listTools === 'function'
  )
}

/** Inspector Chrome usa modelContextTesting; la app registra en modelContext. */
export async function getRegisteredToolNames() {
  if (hasModelContextTestingApi()) {
    try {
      const tools = navigator.modelContextTesting.listTools()
      const names = (tools || []).map((t) => t.name).filter(Boolean)
      if (names.length) return names
    } catch {
      /* noop */
    }
  }
  if (hasModelContextApi() && typeof navigator.modelContext.getTools === 'function') {
    try {
      const tools = await navigator.modelContext.getTools()
      return (tools || []).map((t) => t.name).filter(Boolean)
    } catch {
      /* noop */
    }
  }
  return [...registeredNames]
}

export function unregisterAllWebMcpTools() {
  if (!hasModelContextApi()) return
  const names = [...registeredNames]
  for (const name of names) {
    try {
      if (typeof navigator.modelContext.unregisterTool === 'function') {
        navigator.modelContext.unregisterTool(name)
      }
    } catch {
      /* noop */
    }
  }
  registeredNames.length = 0
}

/**
 * Registro seguro (compatible con HMR y Model Context Tool Inspector).
 * @param {object} toolDef
 */
export function registerWebMcpTool(toolDef) {
  if (!isWebMcpEnabled() || !hasModelContextApi() || !toolDef?.name) {
    return
  }

  if (registeredNames.includes(toolDef.name)) {
    return
  }

  try {
    navigator.modelContext.registerTool(toolDef)
    registeredNames.push(toolDef.name)
    return
  } catch (e) {
    const msg = String(e?.message || e)
    if (!/already exists|duplicate/i.test(msg)) {
      console.warn('[WebMCP] registerTool:', toolDef.name, e)
      return
    }
  }

  try {
    if (typeof navigator.modelContext.unregisterTool === 'function') {
      navigator.modelContext.unregisterTool(toolDef.name)
    }
    navigator.modelContext.registerTool(toolDef)
    if (!registeredNames.includes(toolDef.name)) {
      registeredNames.push(toolDef.name)
    }
  } catch (e) {
    console.error('[WebMCP] registerTool falló:', toolDef.name, e)
  }
}

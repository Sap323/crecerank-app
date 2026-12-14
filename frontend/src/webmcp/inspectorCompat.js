/**
 * Misma lógica que public/webmcp-inspector-compat.js (importable desde módulos).
 */
export function applyWebMcpInspectorCompat() {
  const mc = typeof navigator !== 'undefined' && navigator.modelContext
  const testing = typeof navigator !== 'undefined' && navigator.modelContextTesting
  if (!mc || !testing || typeof testing.executeTool !== 'function') {
    return false
  }

  try {
    if (typeof mc.executeTool === 'function' && !mc.__crecerankExecuteToolOriginal) {
      mc.__crecerankExecuteToolOriginal = mc.executeTool
    }
    delete mc.executeTool
  } catch {
    try {
      mc.executeTool = undefined
    } catch {
      return false
    }
  }

  mc.__crecerankInspectorCompat = true
  return true
}

export function isWebMcpInspectorCompatApplied() {
  return Boolean(navigator?.modelContext?.__crecerankInspectorCompat)
}

export function usesModelContextExecuteTool() {
  return Boolean(
    typeof navigator !== 'undefined' &&
      navigator.modelContext &&
      'executeTool' in navigator.modelContext &&
      typeof navigator.modelContext.executeTool === 'function',
  )
}

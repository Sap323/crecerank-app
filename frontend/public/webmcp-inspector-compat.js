/**
 * Compatibilidad con Model Context Tool Inspector (Chrome).
 *
 * El content script de la extensión hace:
 *   tools.find((t) => t.name === name && t.window === window)
 * con `window` del mundo aislado del content script. Las tools registradas desde
 * la app (Vite/React) pertenecen al mundo de la página → find() falla →
 * "Tool not found".
 *
 * Si existe modelContextTesting.executeTool, ocultamos modelContext.executeTool
 * para que la extensión use el API de testing (por nombre), que sí funciona.
 */
(function applyCreceRankWebMcpInspectorCompat() {
  var mc = typeof navigator !== 'undefined' && navigator.modelContext
  var testing = typeof navigator !== 'undefined' && navigator.modelContextTesting
  if (!mc || !testing || typeof testing.executeTool !== 'function') {
    return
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
      /* noop */
    }
  }

  mc.__crecerankInspectorCompat = true
})()

import { isWebMcpEnabled } from './constants.js'
import { applyWebMcpInspectorCompat, isWebMcpInspectorCompatApplied, usesModelContextExecuteTool } from './inspectorCompat.js'
import {
  getRegisteredToolNames,
  hasModelContextApi,
  hasModelContextTestingApi,
  unregisterAllWebMcpTools,
} from './registry.js'

export { isWebMcpEnabled } from './constants.js'
export {
  hasModelContextApi,
  hasModelContextTestingApi,
  getRegisteredToolNames,
} from './registry.js'
export { setWebMcpDeps, getWebMcpDeps } from './depsStore.js'

import { registerGetPageContextTool } from './tools/read.js'
import { registerNavigateTool } from './tools/navigate.js'
import { registerLogoutTool } from './tools/auth.js'
import { registerSetupBrandTool, registerStartScanTool } from './tools/setup.js'
import { registerListBrandsTool, registerSwitchBrandTool, registerCreateBrandTool } from './tools/brand.js'
import { registerSelectScanTool, registerGetScanStatusTool } from './tools/scan.js'
import { registerAppendPromptsTool } from './tools/prompts.js'
import { registerDashboardSummaryTool, registerDashboardVisibilityTool } from './tools/dashboard.js'

const EXPECTED_TOOL_PREFIX = 'crecerank_'

function registerAllToolDefinitions() {
  registerGetPageContextTool()
  registerNavigateTool()
  registerLogoutTool()
  registerSetupBrandTool()
  registerStartScanTool()
  registerCreateBrandTool()
  registerListBrandsTool()
  registerSwitchBrandTool()
  registerSelectScanTool()
  registerGetScanStatusTool()
  registerAppendPromptsTool()
  registerDashboardSummaryTool()
  registerDashboardVisibilityTool()
}

export function installWebMcp({ force = false } = {}) {
  if (!isWebMcpEnabled()) {
    return false
  }
  if (!hasModelContextApi()) {
    if (import.meta.env.DEV) {
      console.info(
        '[WebMCP] Falta navigator.modelContext. Usá Chrome Canary, activá chrome://flags/#enable-webmcp-testing y reiniciá Chrome.',
      )
    }
    return false
  }

  if (force) {
    unregisterAllWebMcpTools()
  }

  registerAllToolDefinitions()

  if (import.meta.env.DEV) {
    void logToolsState('install')
  }

  return true
}

async function logToolsState(label) {
  const testing = hasModelContextTestingApi()
  const names = await getRegisteredToolNames()
  console.info(`[WebMCP] ${label}: testing API=${testing}, tools=`, names)
  if (isWebMcpEnabled() && testing && !names.some((n) => n.startsWith(EXPECTED_TOOL_PREFIX))) {
    console.warn(
      '[WebMCP] El inspector no verá tools hasta que registerTool termine bien. Probá window.__crecerankWebMcp.reinstall()',
    )
  }
}

export async function ensureWebMcpInstalled() {
  if (!isWebMcpEnabled() || !hasModelContextApi()) {
    return false
  }
  const names = await getRegisteredToolNames()
  const hasOurs = names.some((n) => n.startsWith(EXPECTED_TOOL_PREFIX))
  if (!hasOurs) {
    installWebMcp()
    return true
  }
  return false
}

async function runDiagnostics() {
  const names = await getRegisteredToolNames()
  const compat = isWebMcpInspectorCompatApplied()
  const usesExecute = usesModelContextExecuteTool()
  return {
    vite_webmcp: isWebMcpEnabled(),
    has_model_context: hasModelContextApi(),
    has_model_context_testing: hasModelContextTestingApi(),
    inspector_compat_applied: compat,
    uses_model_context_execute_tool: usesExecute,
    registered_tool_names: names,
    hint:
      names.length === 0
        ? 'Activá el flag WebMCP, reiniciá Chrome y recargá la pestaña. En consola: await __crecerankWebMcp.reinstall()'
        : usesExecute
          ? 'Parche inspector no aplicado: recargá con hard refresh (Cmd+Shift+R). Si persiste, actualizá la extensión Model Context Tool Inspector.'
          : 'En el inspector: Refresh en WebMCP Tools, luego Execute crecerank_list_brands con {}',
  }
}

async function testTool(name, args = {}) {
  if (!hasModelContextTestingApi()) {
    return { error: 'navigator.modelContextTesting no disponible (flag + reinicio Chrome)' }
  }
  try {
    const raw = await navigator.modelContextTesting.executeTool(name, JSON.stringify(args))
    return { ok: true, result: raw }
  } catch (e) {
    return { error: e?.message || String(e) }
  }
}

export function bootstrapWebMcp() {
  if (!isWebMcpEnabled()) return

  applyWebMcpInspectorCompat()

  const scheduleInstall = () => {
    if (hasModelContextApi()) {
      installWebMcp()
      return true
    }
    return false
  }

  if (!scheduleInstall()) {
    let attempts = 0
    const timer = setInterval(() => {
      attempts += 1
      if (scheduleInstall() || attempts > 80) {
        clearInterval(timer)
      }
    }, 100)
  }

  if (typeof window !== 'undefined') {
    window.__crecerankWebMcp = {
      reinstall: () => installWebMcp({ force: true }),
      listTools: () => getRegisteredToolNames(),
      diagnose: () => runDiagnostics(),
      testTool,
      enabled: () => isWebMcpEnabled(),
      hasApi: () => hasModelContextApi(),
      hasTestingApi: () => hasModelContextTestingApi(),
    }

    window.addEventListener('pageshow', () => {
      void ensureWebMcpInstalled()
    })

    if (hasModelContextApi() && typeof navigator.modelContext.addEventListener === 'function') {
      navigator.modelContext.addEventListener('toolchange', () => {
        if (import.meta.env.DEV) {
          void logToolsState('toolchange')
        }
      })
    }
  }
}

if (import.meta.hot) {
  import.meta.hot.accept(() => {
    installWebMcp({ force: true })
  })
}

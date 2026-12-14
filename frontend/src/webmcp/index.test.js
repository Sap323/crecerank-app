import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const enabled = vi.hoisted(() => vi.fn())
const compat = vi.hoisted(() => ({
  applyWebMcpInspectorCompat: vi.fn(),
  isWebMcpInspectorCompatApplied: vi.fn(),
  usesModelContextExecuteTool: vi.fn(),
}))
const registry = vi.hoisted(() => ({
  getRegisteredToolNames: vi.fn(),
  hasModelContextApi: vi.fn(),
  hasModelContextTestingApi: vi.fn(),
  unregisterAllWebMcpTools: vi.fn(),
}))
const registrations = vi.hoisted(() => ({
  read: vi.fn(),
  navigate: vi.fn(),
  logout: vi.fn(),
  setup: vi.fn(),
  start: vi.fn(),
  create: vi.fn(),
  list: vi.fn(),
  switchBrand: vi.fn(),
  select: vi.fn(),
  status: vi.fn(),
  prompts: vi.fn(),
  summary: vi.fn(),
  visibility: vi.fn(),
}))

vi.mock('./constants.js', () => ({ isWebMcpEnabled: enabled }))
vi.mock('./inspectorCompat.js', () => compat)
vi.mock('./registry.js', () => registry)
vi.mock('./tools/read.js', () => ({ registerGetPageContextTool: registrations.read }))
vi.mock('./tools/navigate.js', () => ({ registerNavigateTool: registrations.navigate }))
vi.mock('./tools/auth.js', () => ({ registerLogoutTool: registrations.logout }))
vi.mock('./tools/setup.js', () => ({
  registerSetupBrandTool: registrations.setup,
  registerStartScanTool: registrations.start,
}))
vi.mock('./tools/brand.js', () => ({
  registerCreateBrandTool: registrations.create,
  registerListBrandsTool: registrations.list,
  registerSwitchBrandTool: registrations.switchBrand,
}))
vi.mock('./tools/scan.js', () => ({
  registerSelectScanTool: registrations.select,
  registerGetScanStatusTool: registrations.status,
}))
vi.mock('./tools/prompts.js', () => ({ registerAppendPromptsTool: registrations.prompts }))
vi.mock('./tools/dashboard.js', () => ({
  registerDashboardSummaryTool: registrations.summary,
  registerDashboardVisibilityTool: registrations.visibility,
}))

import { bootstrapWebMcp, ensureWebMcpInstalled, installWebMcp } from './index.js'

describe('WebMCP installation lifecycle', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    enabled.mockReturnValue(true)
    registry.hasModelContextApi.mockReturnValue(true)
    registry.hasModelContextTestingApi.mockReturnValue(true)
    registry.getRegisteredToolNames.mockResolvedValue([])
    compat.isWebMcpInspectorCompatApplied.mockReturnValue(true)
    compat.usesModelContextExecuteTool.mockReturnValue(false)
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('refuses installation when disabled or the browser API is absent', () => {
    enabled.mockReturnValue(false)
    expect(installWebMcp()).toBe(false)
    enabled.mockReturnValue(true)
    registry.hasModelContextApi.mockReturnValue(false)
    expect(installWebMcp()).toBe(false)
    expect(registrations.read).not.toHaveBeenCalled()
  })

  it('registers every definition and supports forced clean reinstallation', () => {
    expect(installWebMcp({ force: true })).toBe(true)
    expect(registry.unregisterAllWebMcpTools).toHaveBeenCalledOnce()
    for (const register of Object.values(registrations)) {
      expect(register).toHaveBeenCalledOnce()
    }
  })

  it('repairs a missing CreceRank registration but leaves healthy state alone', async () => {
    registry.getRegisteredToolNames.mockResolvedValueOnce(['other_tool'])
    await expect(ensureWebMcpInstalled()).resolves.toBe(true)
    expect(registrations.read).toHaveBeenCalledOnce()

    vi.clearAllMocks()
    enabled.mockReturnValue(true)
    registry.hasModelContextApi.mockReturnValue(true)
    registry.getRegisteredToolNames.mockResolvedValue(['crecerank_list_brands'])
    await expect(ensureWebMcpInstalled()).resolves.toBe(false)
    expect(registrations.read).not.toHaveBeenCalled()

    enabled.mockReturnValue(false)
    await expect(ensureWebMcpInstalled()).resolves.toBe(false)
  })

  it('bootstraps immediately and exposes diagnostics and testing helpers', async () => {
    const listeners = new Map()
    const modelListeners = new Map()
    vi.stubGlobal('window', {
      addEventListener: vi.fn((name, handler) => listeners.set(name, handler)),
    })
    vi.stubGlobal('navigator', {
      modelContext: {
        addEventListener: vi.fn((name, handler) => modelListeners.set(name, handler)),
      },
      modelContextTesting: {
        executeTool: vi.fn().mockResolvedValue('tool result'),
      },
    })
    registry.getRegisteredToolNames.mockResolvedValue(['crecerank_list_brands'])

    bootstrapWebMcp()
    expect(compat.applyWebMcpInspectorCompat).toHaveBeenCalledOnce()
    expect(registrations.read).toHaveBeenCalledOnce()
    expect(window.__crecerankWebMcp).toBeTruthy()

    await expect(window.__crecerankWebMcp.listTools()).resolves.toEqual([
      'crecerank_list_brands',
    ])
    await expect(window.__crecerankWebMcp.testTool('crecerank_list_brands', { a: 1 })).resolves.toEqual(
      { ok: true, result: 'tool result' },
    )
    expect(navigator.modelContextTesting.executeTool).toHaveBeenCalledWith(
      'crecerank_list_brands',
      '{"a":1}',
    )
    const diagnosis = await window.__crecerankWebMcp.diagnose()
    expect(diagnosis).toMatchObject({
      vite_webmcp: true,
      has_model_context: true,
      registered_tool_names: ['crecerank_list_brands'],
    })

    await listeners.get('pageshow')()
    modelListeners.get('toolchange')()
    expect(window.__crecerankWebMcp.reinstall()).toBe(true)
    expect(registry.unregisterAllWebMcpTools).toHaveBeenCalled()
  })

  it('reports unavailable and failed testing execution', async () => {
    vi.stubGlobal('window', { addEventListener: vi.fn() })
    vi.stubGlobal('navigator', { modelContext: {} })
    bootstrapWebMcp()
    registry.hasModelContextTestingApi.mockReturnValue(false)
    await expect(window.__crecerankWebMcp.testTool('x')).resolves.toHaveProperty('error')

    registry.hasModelContextTestingApi.mockReturnValue(true)
    navigator.modelContextTesting = {
      executeTool: vi.fn().mockRejectedValue(new Error('execution failed')),
    }
    await expect(window.__crecerankWebMcp.testTool('x')).resolves.toEqual({
      error: 'execution failed',
    })
  })

  it('polls briefly when modelContext appears after bootstrap', () => {
    vi.useFakeTimers()
    vi.stubGlobal('window', { addEventListener: vi.fn() })
    vi.stubGlobal('navigator', { modelContext: {} })
    registry.hasModelContextApi.mockReturnValueOnce(false).mockReturnValue(true)

    bootstrapWebMcp()
    expect(registrations.read).not.toHaveBeenCalled()
    vi.advanceTimersByTime(100)
    expect(registrations.read).toHaveBeenCalledOnce()
  })

  it('skips bootstrap entirely when disabled', () => {
    enabled.mockReturnValue(false)
    bootstrapWebMcp()
    expect(compat.applyWebMcpInspectorCompat).not.toHaveBeenCalled()
  })
})

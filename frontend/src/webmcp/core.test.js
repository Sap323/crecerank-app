import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { getWebMcpDeps, setWebMcpDeps } from './depsStore.js'
import {
  applyWebMcpInspectorCompat,
  isWebMcpInspectorCompatApplied,
  usesModelContextExecuteTool,
} from './inspectorCompat.js'
import {
  getRegisteredToolNames,
  hasModelContextApi,
  hasModelContextTestingApi,
  registerWebMcpTool,
  unregisterAllWebMcpTools,
} from './registry.js'

describe('WebMCP dependency store', () => {
  it('merges injected application dependencies without dropping defaults', () => {
    const navigate = vi.fn()
    setWebMcpDeps({ navigate, getUser: () => ({ id: 1 }) })
    const deps = getWebMcpDeps()
    expect(deps.navigate).toBe(navigate)
    expect(deps.getUser()).toEqual({ id: 1 })
    expect(deps.getLocation()).toEqual({ pathname: '/', search: '' })
  })
})

describe('WebMCP browser API compatibility', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('detects absent and present browser MCP APIs', () => {
    vi.stubGlobal('navigator', {})
    expect(hasModelContextApi()).toBeFalsy()
    expect(hasModelContextTestingApi()).toBeFalsy()

    navigator.modelContext = { registerTool: vi.fn() }
    navigator.modelContextTesting = { listTools: vi.fn() }
    expect(hasModelContextApi()).toBe(true)
    expect(hasModelContextTestingApi()).toBe(true)
  })

  it('moves executeTool out of modelContext for inspector compatibility', () => {
    const original = vi.fn()
    vi.stubGlobal('navigator', {
      modelContext: { executeTool: original },
      modelContextTesting: { executeTool: vi.fn() },
    })
    expect(applyWebMcpInspectorCompat()).toBe(true)
    expect(navigator.modelContext.executeTool).toBeUndefined()
    expect(navigator.modelContext.__crecerankExecuteToolOriginal).toBe(original)
    expect(isWebMcpInspectorCompatApplied()).toBe(true)
    expect(usesModelContextExecuteTool()).toBe(false)
  })

  it('does nothing when the testing executor is unavailable', () => {
    vi.stubGlobal('navigator', { modelContext: { executeTool: vi.fn() } })
    expect(applyWebMcpInspectorCompat()).toBe(false)
    expect(usesModelContextExecuteTool()).toBe(true)
    expect(isWebMcpInspectorCompatApplied()).toBe(false)
  })
})

describe('WebMCP tool registry', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_WEBMCP', 'true')
    vi.stubGlobal('navigator', {
      modelContext: {
        registerTool: vi.fn(),
        unregisterTool: vi.fn(),
      },
    })
    unregisterAllWebMcpTools()
    vi.clearAllMocks()
  })

  afterEach(() => {
    unregisterAllWebMcpTools()
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
  })

  it('registers once, tracks fallback names, and unregisters safely', async () => {
    registerWebMcpTool({ name: 'crecerank_one', execute: vi.fn() })
    registerWebMcpTool({ name: 'crecerank_one', execute: vi.fn() })
    expect(navigator.modelContext.registerTool).toHaveBeenCalledOnce()
    await expect(getRegisteredToolNames()).resolves.toEqual(['crecerank_one'])

    unregisterAllWebMcpTools()
    expect(navigator.modelContext.unregisterTool).toHaveBeenCalledWith('crecerank_one')
    await expect(getRegisteredToolNames()).resolves.toEqual([])
  })

  it('prefers testing tools, then modelContext getTools, filtering unnamed entries', async () => {
    navigator.modelContextTesting = {
      listTools: vi.fn(() => [{ name: 'testing-tool' }, {}]),
    }
    await expect(getRegisteredToolNames()).resolves.toEqual(['testing-tool'])

    navigator.modelContextTesting.listTools.mockImplementation(() => {
      throw new Error('inspector unavailable')
    })
    navigator.modelContext.getTools = vi.fn().mockResolvedValue([{ name: 'runtime-tool' }, {}])
    await expect(getRegisteredToolNames()).resolves.toEqual(['runtime-tool'])

    navigator.modelContext.getTools.mockRejectedValue(new Error('runtime unavailable'))
    await expect(getRegisteredToolNames()).resolves.toEqual([])
  })

  it('replaces browser-level duplicate registrations', () => {
    navigator.modelContext.registerTool
      .mockImplementationOnce(() => {
        throw new Error('tool already exists')
      })
      .mockImplementationOnce(() => undefined)

    registerWebMcpTool({ name: 'crecerank_duplicate' })
    expect(navigator.modelContext.unregisterTool).toHaveBeenCalledWith('crecerank_duplicate')
    expect(navigator.modelContext.registerTool).toHaveBeenCalledTimes(2)
  })

  it('warns on ordinary registration failures and skips disabled or invalid tools', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    navigator.modelContext.registerTool.mockImplementation(() => {
      throw new Error('permission denied')
    })
    registerWebMcpTool({ name: 'crecerank_denied' })
    expect(warn).toHaveBeenCalled()

    vi.stubEnv('VITE_WEBMCP', 'false')
    registerWebMcpTool({ name: 'crecerank_disabled' })
    registerWebMcpTool(null)
    expect(navigator.modelContext.registerTool).toHaveBeenCalledOnce()
    warn.mockRestore()
  })
})

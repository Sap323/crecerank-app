import { beforeEach, describe, expect, it, vi } from 'vitest'

const registered = vi.hoisted(() => new Map())
const api = vi.hoisted(() => ({
  appendPromptsToScan: vi.fn(),
  getBrand: vi.fn(),
  getPanel: vi.fn(),
  getScanRunning: vi.fn(),
  getScanStatus: vi.fn(),
  listBrands: vi.fn(),
  logout: vi.fn(),
  setActiveBrand: vi.fn(),
}))
const services = vi.hoisted(() => ({
  webmcpCreateBrandProject: vi.fn(),
  webmcpSetupBrand: vi.fn(),
  webmcpStartScan: vi.fn(),
}))
const installWebMcp = vi.hoisted(() => vi.fn())

vi.mock('../registry.js', () => ({
  registerWebMcpTool: vi.fn((definition) => {
    registered.set(definition.name, definition)
    return definition
  }),
}))
vi.mock('../../api.js', () => api)
vi.mock('../services/brandSetup.js', () => services)
vi.mock('../index.js', () => ({ installWebMcp }))

import { setWebMcpDeps } from '../depsStore.js'
import { registerLogoutTool } from './auth.js'
import {
  registerCreateBrandTool,
  registerListBrandsTool,
  registerSwitchBrandTool,
} from './brand.js'
import {
  registerDashboardSummaryTool,
  registerDashboardVisibilityTool,
} from './dashboard.js'
import { registerNavigateTool } from './navigate.js'
import { registerAppendPromptsTool } from './prompts.js'
import { registerGetPageContextTool } from './read.js'
import { registerGetScanStatusTool, registerSelectScanTool } from './scan.js'
import { registerSetupBrandTool, registerStartScanTool } from './setup.js'

function tool(name) {
  const definition = registered.get(name)
  expect(definition, `${name} should be registered`).toBeTruthy()
  return definition
}

describe('WebMCP tool definitions', () => {
  const navigate = vi.fn()

  beforeEach(() => {
    registered.clear()
    vi.clearAllMocks()
    setWebMcpDeps({
      getUser: () => ({ email: 'owner@example.com' }),
      getLocation: () => ({ pathname: '/setup', search: '' }),
      navigate,
      hasCompletedScan: () => true,
    })
  })

  it('registers all tools with names, schemas, and executable handlers', () => {
    registerLogoutTool()
    registerCreateBrandTool()
    registerListBrandsTool()
    registerSwitchBrandTool()
    registerDashboardSummaryTool()
    registerDashboardVisibilityTool()
    registerNavigateTool()
    registerAppendPromptsTool()
    registerGetPageContextTool()
    registerGetScanStatusTool()
    registerSelectScanTool()
    registerSetupBrandTool()
    registerStartScanTool()

    expect(registered).toHaveLength(13)
    for (const definition of registered.values()) {
      expect(definition.name).toMatch(/^crecerank_/)
      expect(definition.inputSchema.type).toBe('object')
      expect(definition.execute).toBeTypeOf('function')
    }
  })

  it('authorizes logout and calls the API for an active session', async () => {
    registerLogoutTool()
    const execute = tool('crecerank_logout').execute

    setWebMcpDeps({ getUser: () => null })
    await expect(execute()).resolves.toBe('No hay sesión activa.')
    setWebMcpDeps({ getUser: () => ({ id: 1 }) })
    await expect(execute()).resolves.toContain('Sesión cerrada')
    expect(api.logout).toHaveBeenCalledOnce()
  })

  it('lists a privacy-limited brand representation and rejects guests', async () => {
    registerListBrandsTool()
    const execute = tool('crecerank_list_brands').execute
    setWebMcpDeps({ getUser: () => null })
    await expect(execute()).resolves.toContain('iniciá sesión')

    setWebMcpDeps({ getUser: () => ({ id: 1 }) })
    api.listBrands.mockResolvedValue({
      max_brands: 3,
      brands: [
        {
          id: 'b1',
          url: 'https://acme.test',
          country_iso: 'AR',
          is_active: 1,
          is_shared: 0,
          official_name: '',
          private: 'hidden',
        },
      ],
    })
    const result = JSON.parse(await execute())
    expect(result).toEqual({
      max_brands: 3,
      brands: [
        {
          id: 'b1',
          url: 'https://acme.test',
          country_iso: 'AR',
          is_active: true,
          is_shared: false,
          official_name: null,
        },
      ],
    })
  })

  it('validates and switches brands while constraining the destination', async () => {
    registerSwitchBrandTool()
    const execute = tool('crecerank_switch_brand').execute

    await expect(execute(null)).resolves.toContain('brand_id requerido')
    setWebMcpDeps({ getUser: () => null })
    await expect(execute({ brand_id: 'b1' })).resolves.toContain('iniciá sesión')

    const assign = vi.fn()
    vi.stubGlobal('window', { location: { assign } })
    setWebMcpDeps({ getUser: () => ({ id: 1 }) })
    await expect(execute({ brand_id: ' b1 ', after_path: '/admin/users' })).resolves.toContain(
      '/dashboard',
    )
    expect(api.setActiveBrand).toHaveBeenCalledWith('b1')
    expect(assign).toHaveBeenCalledWith('/dashboard')
    vi.unstubAllGlobals()
  })

  it('creates a brand and reports service errors', async () => {
    registerCreateBrandTool()
    const execute = tool('crecerank_create_brand').execute
    setWebMcpDeps({ getUser: () => null })
    await expect(execute({})).resolves.toContain('iniciá sesión')

    setWebMcpDeps({ getUser: () => ({ id: 1 }) })
    services.webmcpCreateBrandProject.mockResolvedValue({ brand_id: 'b2' })
    expect(JSON.parse(await execute({ url: 'https://two.test' }))).toEqual({ brand_id: 'b2' })
    expect(services.webmcpCreateBrandProject).toHaveBeenCalledWith({
      url: 'https://two.test',
      country_iso: 'AR',
    })
    services.webmcpCreateBrandProject.mockRejectedValue(new Error('plan limit'))
    await expect(execute({ url: 'x' })).resolves.toBe('Error: plan limit')
  })

  it('returns dashboard summaries and optionally navigates after reading', async () => {
    registerDashboardSummaryTool()
    const execute = tool('crecerank_dashboard_summary').execute

    setWebMcpDeps({ getUser: () => null })
    await expect(execute()).resolves.toContain('iniciá sesión')
    setWebMcpDeps({ getUser: () => ({ id: 1 }), hasCompletedScan: () => false })
    await expect(execute()).resolves.toContain('aún no hay análisis')

    setWebMcpDeps({
      getUser: () => ({ id: 1 }),
      hasCompletedScan: () => true,
      getLocation: () => ({ pathname: '/prompts' }),
      navigate,
    })
    api.getPanel.mockResolvedValue({
      brand_name: 'Acme',
      brand_url: 'https://acme.test',
      scan_id: 's1',
      visibility_pct: 42,
      visibility_override_active: 1,
      avg_position: 2,
    })
    const result = JSON.parse(await execute({ scan_id: ' s1 ', go_to_dashboard: true }))
    expect(api.getPanel).toHaveBeenCalledWith('s1')
    expect(result).toMatchObject({
      brand_name: 'Acme',
      visibility_pct: 42,
      pathname: '/prompts',
      navigated_to: '/dashboard',
    })
    expect(navigate).toHaveBeenCalledWith('/dashboard')
    await new Promise((resolve) => queueMicrotask(resolve))

    api.getPanel.mockResolvedValue(null)
    await expect(execute()).resolves.toContain('no hay datos')
    api.getPanel.mockRejectedValue(new Error('offline'))
    await expect(execute()).resolves.toBe('Error: offline')
  })

  it('reads dashboard visibility with authorization and failure handling', async () => {
    registerDashboardVisibilityTool()
    const execute = tool('crecerank_get_dashboard_visibility').execute

    setWebMcpDeps({ getUser: () => null })
    await expect(execute()).resolves.toContain('iniciá sesión')
    setWebMcpDeps({ getUser: () => ({}), hasCompletedScan: () => false })
    await expect(execute()).resolves.toContain('aún no hay')

    setWebMcpDeps({
      getUser: () => ({}),
      hasCompletedScan: () => true,
      getLocation: () => null,
    })
    api.getPanel.mockResolvedValue({ brand_url: 'https://acme.test', visibility_pct_scan: 33 })
    expect(JSON.parse(await execute(null))).toMatchObject({
      brand_name: 'https://acme.test',
      visibility_pct_scan: 33,
      pathname: null,
    })
    api.getPanel.mockResolvedValue(null)
    await expect(execute()).resolves.toContain('no hay datos')
    api.getPanel.mockRejectedValue('network')
    await expect(execute()).resolves.toBe('Error: network')
  })

  it('navigates only to routes authorized for the current account state', async () => {
    registerNavigateTool()
    const execute = tool('crecerank_navigate').execute

    await expect(execute({})).resolves.toContain('path requerido')
    await expect(execute({ path: '/admin' })).resolves.toContain('administración')
    setWebMcpDeps({
      getUser: () => ({ id: 1 }),
      hasCompletedScan: () => false,
      navigate,
    })
    await expect(execute({ path: '/dashboard' })).resolves.toContain('ruta no permitida')
    await expect(execute({ path: 'setup/', search: '?step=2' })).resolves.toBe(
      'Navegando a /setup?step=2.',
    )
    expect(navigate).toHaveBeenCalledWith('/setup?step=2')
    await new Promise((resolve) => queueMicrotask(resolve))
  })

  it('validates prompt input and appends prompts to the active scan', async () => {
    registerAppendPromptsTool()
    const execute = tool('crecerank_append_prompts').execute

    setWebMcpDeps({ getUser: () => null })
    await expect(execute({})).resolves.toContain('iniciá sesión')
    setWebMcpDeps({ getUser: () => ({ id: 1 }) })
    await expect(execute({})).resolves.toContain('al menos un prompt')
    await expect(execute({ prompts: ['short'] })).resolves.toContain('prompt 1')
    api.getBrand.mockResolvedValue(null)
    await expect(execute({ prompts_text: '\nPrompt válido de más de diez caracteres\n' })).resolves.toContain(
      'no hay marca activa',
    )

    api.getBrand.mockResolvedValue({ brand_id: 'b1' })
    api.appendPromptsToScan.mockResolvedValue({ scan_id: 's1' })
    const result = JSON.parse(
      await execute({ prompts: [' Primer prompt válido ', 'Segundo prompt también válido'] }),
    )
    expect(result).toMatchObject({ ok: true, brand_id: 'b1', prompts_added: 2 })
    api.appendPromptsToScan.mockRejectedValue(new Error('limit reached'))
    await expect(execute({ prompts: ['Prompt válido de más de diez'] })).resolves.toBe(
      'Error: limit reached',
    )
  })

  it('builds page context even when optional API reads fail', async () => {
    registerGetPageContextTool()
    const execute = tool('crecerank_get_page_context').execute
    api.getBrand.mockRejectedValue(new Error('no brand'))
    api.getScanRunning.mockRejectedValue(new Error('no scan'))
    const result = JSON.parse(await execute())
    expect(result).toMatchObject({ authenticated: true, brand: null, scan_running: null })

    setWebMcpDeps({ getUser: () => null })
    await execute()
    expect(api.getBrand).toHaveBeenCalledOnce()
  })

  it('selects scans and reads explicit or running scan status', async () => {
    registerSelectScanTool()
    registerGetScanStatusTool()
    const select = tool('crecerank_select_scan').execute
    const status = tool('crecerank_get_scan_status').execute

    await expect(select({})).resolves.toContain('scan_id requerido')
    setWebMcpDeps({ getUser: () => null })
    await expect(select({ scan_id: 's/1' })).resolves.toContain('iniciá sesión')
    await expect(status()).resolves.toContain('iniciá sesión')

    setWebMcpDeps({ getUser: () => ({}), navigate })
    await select({ scan_id: 's/1', page: '/unknown' })
    expect(navigate).toHaveBeenCalledWith('/dashboard?scan_id=s%2F1')
    api.getScanStatus.mockResolvedValue({ status: 'completed' })
    expect(JSON.parse(await status({ scan_id: ' s1 ' }))).toEqual({ status: 'completed' })
    api.getScanRunning.mockResolvedValue({ scan_running: true })
    expect(JSON.parse(await status(null))).toEqual({ scan_running: true })
  })

  it('delegates setup and scan actions with auth and error translation', async () => {
    registerSetupBrandTool()
    registerStartScanTool()
    const setup = tool('crecerank_setup_brand').execute
    const start = tool('crecerank_start_scan').execute

    setWebMcpDeps({ getUser: () => null })
    await expect(setup({})).resolves.toContain('iniciá sesión')
    await expect(start({})).resolves.toContain('iniciá sesión')

    setWebMcpDeps({ getUser: () => ({}) })
    services.webmcpSetupBrand.mockResolvedValue({ brand_id: 'b1' })
    expect(JSON.parse(await setup({ url: 'x', use_suggest: 1 }))).toEqual({ brand_id: 'b1' })
    services.webmcpSetupBrand.mockRejectedValue(new Error('invalid URL'))
    await expect(setup({ url: 'x' })).resolves.toBe('Error: invalid URL')

    services.webmcpStartScan.mockResolvedValue({ scan_id: 's1' })
    expect(JSON.parse(await start(null))).toEqual({ scan_id: 's1' })
    services.webmcpStartScan.mockRejectedValue(
      Object.assign(new Error('trial'), { code: 'TRIAL_ONE_SCAN_LIMIT' }),
    )
    await expect(start({})).resolves.toContain('límite de prueba')
    services.webmcpStartScan.mockRejectedValue(new Error('queue failed'))
    await expect(start({})).resolves.toBe('Error: queue failed')
  })
})

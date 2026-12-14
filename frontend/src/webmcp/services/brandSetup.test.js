import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  createBrand: vi.fn(),
  createBrandProject: vi.fn(),
  getBrand: vi.fn(),
  getScanRunning: vi.fn(),
  getScanStatus: vi.fn(),
  runScan: vi.fn(),
  setActiveBrand: vi.fn(),
  suggest: vi.fn(),
  updatePrompts: vi.fn(),
  updateVariations: vi.fn(),
}))

vi.mock('../../api.js', () => api)

import {
  webmcpCreateBrandProject,
  webmcpSetupBrand,
  webmcpStartScan,
} from './brandSetup.js'

describe('WebMCP brand setup service', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('creates and configures a missing active brand', async () => {
    api.getBrand
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce({ brand_id: 'brand-1', max_prompt_slots: 20 })
      .mockResolvedValueOnce({
        url: 'https://acme.test',
        country_iso: 'UY',
        variations: ['Acme'],
        prompts: [{ text: '¿Cuál es la mejor marca?' }],
      })
    api.createBrand.mockResolvedValue({ brand_id: 'brand-1' })

    const result = await webmcpSetupBrand({
      url: ' https://acme.test ',
      country_iso: 'UY',
      keywords: ['geo'],
      variations: ['Acme', ' acme ', '', 'ACME Inc'],
      prompts: [{ text: '  ¿Cuál es la mejor marca?  ' }],
    })

    expect(api.createBrand).toHaveBeenCalledWith({
      url: 'https://acme.test',
      country_iso: 'UY',
      keywords: ['geo'],
    })
    expect(api.updateVariations).toHaveBeenCalledWith('brand-1', ['Acme', 'ACME Inc'])
    expect(api.updatePrompts).toHaveBeenCalledWith('brand-1', [
      { text: '¿Cuál es la mejor marca?', included_in_scan: true },
    ])
    expect(result).toMatchObject({
      brand_id: 'brand-1',
      variations_count: 1,
      prompts_count: 1,
      ready_for_scan: true,
    })
  })

  it('replaces a mismatched active brand and safely defaults invalid keywords', async () => {
    api.getBrand
      .mockResolvedValueOnce({ brand_id: 'old', url: 'https://old.test', country_iso: 'AR' })
      .mockResolvedValueOnce({ brand_id: 'new', max_prompt_slots: 20 })
      .mockResolvedValueOnce({ brand_id: 'new' })
    api.createBrand.mockResolvedValue({ brand_id: 'new' })

    const result = await webmcpSetupBrand({
      url: 'https://new.test',
      country_iso: 'CL',
      keywords: 'not-an-array',
    })

    expect(api.createBrand).toHaveBeenCalledWith({
      url: 'https://new.test',
      country_iso: 'CL',
      keywords: [],
    })
    expect(result.ready_for_scan).toBe(false)
  })

  it('uses server suggestions when setup inputs and saved prompts are empty', async () => {
    api.getBrand
      .mockResolvedValueOnce({ brand_id: 'brand-1', url: 'https://acme.test', country_iso: 'AR' })
      .mockResolvedValueOnce({
        brand_id: 'brand-1',
        variations: ['Acme'],
        prompts: [{ text: 'Describe la reputación de Acme' }],
      })
    api.suggest.mockResolvedValue({
      variations: ['Acme', 'ACME'],
      prompts: ['Describe la reputación de Acme'],
    })

    const result = await webmcpSetupBrand({
      url: 'https://acme.test',
      use_suggest: true,
    })

    expect(api.suggest).toHaveBeenCalledOnce()
    expect(api.updateVariations).toHaveBeenCalledWith('brand-1', ['Acme'])
    expect(api.updatePrompts).toHaveBeenCalled()
    expect(result.ready_for_scan).toBe(true)
  })

  it.each([
    [{ url: '' }, 'url es obligatoria'],
    [
      { url: 'https://acme.test', prompts: [{ text: 'short' }] },
      'Cada prompt debe tener entre',
    ],
    [
      {
        url: 'https://acme.test',
        prompts: [{ text: 'Prompt suficientemente largo', included_in_scan: false }],
      },
      'Al menos un prompt',
    ],
  ])('rejects invalid setup input %#', async (input, message) => {
    api.getBrand.mockResolvedValue({
      brand_id: 'brand-1',
      url: 'https://acme.test',
      country_iso: 'AR',
    })
    await expect(webmcpSetupBrand(input)).rejects.toThrow(message)
  })

  it('fails when brand creation does not establish an active brand', async () => {
    api.getBrand.mockResolvedValue(null)
    api.createBrand.mockResolvedValue({})
    await expect(webmcpSetupBrand({ url: 'https://acme.test' })).rejects.toThrow(
      'No se pudo obtener la marca activa',
    )
  })

  it('creates and activates a second brand project', async () => {
    api.createBrandProject.mockResolvedValue({ brand_id: 'brand-2' })

    await expect(
      webmcpCreateBrandProject({ url: ' https://two.test ', country_iso: 'ES' }),
    ).resolves.toMatchObject({ brand_id: 'brand-2', url: 'https://two.test', country_iso: 'ES' })
    expect(api.setActiveBrand).toHaveBeenCalledWith('brand-2')
    await expect(webmcpCreateBrandProject({ url: ' ' })).rejects.toThrow('url es obligatoria')
  })

  it('starts a scan after persisting optional inputs and reads its status', async () => {
    api.getBrand.mockResolvedValue({
      brand_id: 'brand-1',
      max_prompt_slots: 2,
      can_run_scans: true,
    })
    api.getScanRunning.mockResolvedValue({ scan_running: false })
    api.runScan.mockResolvedValue({ scan_id: 'scan-1' })
    api.getScanStatus.mockResolvedValue({ status: 'running' })

    const result = await webmcpStartScan({
      variations: ['Acme'],
      prompts: [
        'Primer prompt suficientemente largo',
        { text: 'Segundo prompt suficientemente largo', included_in_scan: false },
        'Este tercer prompt se descarta',
      ],
    })

    expect(api.updateVariations).toHaveBeenCalledWith('brand-1', ['Acme'])
    expect(api.updatePrompts.mock.calls[0][1]).toHaveLength(2)
    expect(api.runScan).toHaveBeenCalledWith('brand-1', { fastScan: true })
    expect(result).toMatchObject({ started: true, scan_id: 'scan-1', status: 'running' })
  })

  it('reports an already-running scan without starting another', async () => {
    api.getBrand.mockResolvedValue({ brand_id: 'brand-1' })
    api.getScanRunning.mockResolvedValue({ scan_running: true, scan_running_id: 'scan-live' })

    await expect(webmcpStartScan()).resolves.toMatchObject({
      started: false,
      scan_running: true,
      scan_id: 'scan-live',
    })
    expect(api.runScan).not.toHaveBeenCalled()
  })

  it('enforces scan authorization and required server responses', async () => {
    api.getBrand.mockResolvedValueOnce(null)
    await expect(webmcpStartScan()).rejects.toThrow('No hay marca activa')

    api.getBrand.mockResolvedValueOnce({ brand_id: 'shared', can_run_scans: false })
    await expect(webmcpStartScan()).rejects.toThrow('Solo el dueño')

    api.getBrand.mockResolvedValueOnce({ brand_id: 'brand-1' })
    api.getScanRunning.mockResolvedValue({ scan_running: false })
    api.runScan.mockResolvedValue({})
    await expect(webmcpStartScan()).rejects.toThrow('scan_id')
  })

  it('keeps queued status when optional status polling fails', async () => {
    api.getBrand.mockResolvedValue({ brand_id: 'active' })
    api.getScanRunning.mockResolvedValue({ scan_running: false })
    api.runScan.mockResolvedValue({ scan_id: 'scan-queued' })
    api.getScanStatus.mockRejectedValue(new Error('temporarily unavailable'))

    await expect(webmcpStartScan({ brand_id: 'explicit' })).resolves.toMatchObject({
      brand_id: 'explicit',
      status: 'queued',
    })
  })
})

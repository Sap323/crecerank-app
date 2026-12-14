// @vitest-environment jsdom

import assert from 'node:assert/strict'
import { act, render, waitFor } from '@testing-library/react'
import { useEffect } from 'react'
import { beforeEach, describe, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  listBrands: vi.fn(),
  t: vi.fn((key) => (key === 'prompts.providerLabels.chatgpt' ? 'ChatGPT traducido' : key)),
}))

vi.mock('../api', () => ({
  listBrands: mocks.listBrands,
  providerLabels: { claude: 'Claude API' },
}))
vi.mock('../i18n/I18nContext.jsx', () => ({
  useI18n: () => ({ t: mocks.t }),
}))

import {
  AnalysisProviderProvider,
  useAnalysisProvider,
} from './AnalysisProviderContext.jsx'

let latestContext

function captureContext(value) {
  latestContext = value
}

function Consumer({ onValue }) {
  const value = useAnalysisProvider()
  useEffect(() => {
    onValue(value)
  }, [onValue, value])
  return <output data-testid="provider">{value.activeProviderLabel}</output>
}

function renderProvider(user = { id: 'admin-1', plan: 'admin' }) {
  return render(
    <AnalysisProviderProvider user={user}>
      <Consumer onValue={captureContext} />
    </AnalysisProviderProvider>,
  )
}

describe('AnalysisProviderContext', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    latestContext = undefined
  })

  it('returns a safe disabled value outside its provider', () => {
    render(<Consumer onValue={captureContext} />)

    assert.equal(latestContext.enabled, false)
    assert.deepEqual(latestContext.activeProviders, [])
    assert.equal(latestContext.activeBrandId, null)
    assert.doesNotThrow(() => latestContext.setViewProviders(['chatgpt']))
    assert.doesNotThrow(() => latestContext.reload())
  })

  it('does not load brands for non-admin users', async () => {
    renderProvider({ id: 'member-1', plan: 'profesional' })

    await waitFor(() => assert.equal(latestContext.enabled, false))
    assert.equal(mocks.listBrands.mock.calls.length, 0)
    assert.deepEqual(latestContext.availableProviders, [])
  })

  it('enables LLM view filters for internal team users', async () => {
    mocks.listBrands.mockResolvedValue({ active_brand_id: null, brands: [] })
    renderProvider({ id: 'team-1', plan: 'equipo' })

    await waitFor(() => assert.equal(latestContext.enabled, true))
    assert.equal(mocks.listBrands.mock.calls.length, 1)
  })

  it('derives active brand providers, translated labels, and view filters', async () => {
    mocks.listBrands.mockResolvedValue({
      active_brand_id: 'brand-1',
      brands: [
        {
          id: 'brand-1',
          analysis_providers: ['chatgpt', 'claude'],
          available_analysis_providers: ['chatgpt', 'claude', 'gemini'],
        },
      ],
    })
    renderProvider()

    await waitFor(() => assert.equal(latestContext.activeBrandId, 'brand-1'))
    assert.deepEqual(latestContext.activeProviders, ['chatgpt', 'claude'])
    assert.deepEqual(latestContext.activeProviderLabels, ['ChatGPT traducido', 'Claude API'])
    assert.equal(latestContext.activeProviderLabel, 'ChatGPT traducido · Claude API')
    assert.equal(latestContext.activeProvider, null)

    act(() => {
      latestContext.setScanViewProviders(['chatgpt', 'claude'])
      latestContext.setViewProviders(['claude'])
    })

    assert.equal(latestContext.activeProvider, 'claude')
    assert.equal(latestContext.isFiltered, true)
    assert.equal(latestContext.showSidebarChip, true)
    assert.deepEqual(latestContext.availableProviders, ['chatgpt', 'claude', 'gemini'])
  })

  it('applies provider-change events optimistically and then reloads server state', async () => {
    let resolveReload
    mocks.listBrands
      .mockResolvedValueOnce({
        active_brand_id: 'brand-1',
        brands: [{ id: 'brand-1', analysis_provider: 'chatgpt' }],
      })
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveReload = resolve
      }))
    renderProvider()
    await waitFor(() => assert.deepEqual(latestContext.activeProviders, ['chatgpt']))

    act(() => {
      window.dispatchEvent(
        new CustomEvent('crece-analysis-provider-changed', {
          detail: { providers: ['claude'] },
        }),
      )
    })
    assert.deepEqual(latestContext.activeProviders, ['claude'])

    await act(async () => {
      resolveReload({
        active_brand_id: 'brand-1',
        brands: [{ id: 'brand-1', analysis_provider: 'gemini' }],
      })
      await Promise.resolve()
    })
    assert.deepEqual(latestContext.activeProviders, ['gemini'])
  })

  it('clears brand data when a reload fails', async () => {
    mocks.listBrands.mockRejectedValue(new Error('network error'))
    renderProvider()

    await waitFor(() => assert.equal(mocks.listBrands.mock.calls.length, 1))
    assert.equal(latestContext.activeBrandId, null)
    assert.deepEqual(latestContext.activeProviders, [])
  })
})

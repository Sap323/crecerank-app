// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, applyDefaultApiMocks } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})
vi.mock('posthog-js/react', () => ({
  usePostHog: () => ({ capture: vi.fn(), identify: vi.fn() }),
}))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import Perfil from './Perfil.jsx'

const user = {
  id: 'guest-1',
  email: 'guest@example.com',
  plan: 'inicial',
  plan_name: 'Inicial',
}

function renderPerfil() {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={['/perfil']}>
        <Perfil user={user} onLogout={vi.fn()} />
      </MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  window.confirm = vi.fn(() => true)
  api.listBrands.mockResolvedValue({
    active_brand_id: 'shared-1',
    brands: [
      {
        id: 'shared-1',
        url: 'https://ellos.example',
        country_iso: 'ES',
        is_active: true,
        is_shared: true,
        access_role: 'viewer',
        variations: [],
      },
    ],
  })
  api.leaveSharedBrand.mockResolvedValue({ ok: true, active_brand_id: null })
})

afterEach(cleanup)

describe('perfil shared brand leave', () => {
  it('lets the guest remove a shared brand from their account', async () => {
    renderPerfil()
    const leave = await screen.findByRole('button', { name: 'Quitar ellos.example de mi cuenta' })
    fireEvent.click(leave)
    expect(window.confirm).toHaveBeenCalled()
    await waitFor(() => expect(api.leaveSharedBrand).toHaveBeenCalledWith('shared-1'))
    expect(api.deleteBrand).not.toHaveBeenCalled()
  })

  it('does not call the API when the guest cancels', async () => {
    window.confirm = vi.fn(() => false)
    renderPerfil()
    const leave = await screen.findByRole('button', { name: 'Quitar ellos.example de mi cuenta' })
    fireEvent.click(leave)
    expect(api.leaveSharedBrand).not.toHaveBeenCalled()
  })
})

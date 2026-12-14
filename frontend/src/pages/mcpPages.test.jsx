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
import McpLanding from './McpLanding.jsx'
import McpAgents from './McpAgents.jsx'
import McpOAuthConsent from './McpOAuthConsent.jsx'
import Perfil from './Perfil.jsx'

function wrap(ui, path = '/integrations/mcp') {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

const user = {
  id: 'user-1',
  email: 'owner@example.com',
  is_platform_admin: true,
  plan: 'admin',
  has_any_completed_scan: true,
}

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue() } })
})

afterEach(cleanup)

describe('MCP public pages', () => {
  it('renders the marketing landing with trial CTA', () => {
    wrap(<McpLanding />)
    expect(screen.getByRole('heading', { name: /MCP de visibilidad IA/i })).toBeTruthy()
    expect(screen.getByRole('link', { name: /Probar gratis/i })).toBeTruthy()
    expect(screen.getByRole('link', { name: /Instalar en mi agente/i })).toBeTruthy()
  })

  it('loads discovery and copies the MCP URL', async () => {
    wrap(<McpAgents />, '/integrations/mcp/agents')
    expect(await screen.findByDisplayValue('https://app.crecerank.com/mcp')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Copiar URL/i }))
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalled())
  })

  it('shows login controls on the OAuth consent page', async () => {
    wrap(<McpOAuthConsent onLogin={vi.fn()} />, '/integrations/mcp/oauth/consent?rid=rid-1')
    expect(await screen.findByRole('heading', { name: /Autorizar acceso MCP/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Entrar con Gmail/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /^Entrar$/i })).toBeTruthy()
  })

  it('opens the profile MCP tab', async () => {
    wrap(<Perfil user={user} onLogout={vi.fn()} />, '/perfil?tab=mcp')
    expect(await screen.findByRole('heading', { name: /MCP y agentes/i })).toBeTruthy()
    expect(screen.getByText('https://app.crecerank.com/mcp')).toBeTruthy()
  })

  it('shows the MCP tab for non-admin users', async () => {
    wrap(
      <Perfil
        user={{ ...user, is_platform_admin: false, actor_is_platform_admin: false, plan: 'pro' }}
        onLogout={vi.fn()}
      />,
      '/perfil',
    )
    fireEvent.click(await screen.findByRole('tab', { name: 'MCP' }))
    expect(await screen.findByRole('heading', { name: /MCP y agentes/i })).toBeTruthy()
  })
})

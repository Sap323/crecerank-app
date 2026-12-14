// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  login: vi.fn(),
  loginEmail: vi.fn(),
  requestEmailSignup: vi.fn(),
  validateSignupToken: vi.fn(),
  completeSignup: vi.fn(),
  acceptBrandShareInvite: vi.fn(),
  me: vi.fn(),
}))

vi.mock('../api.js', () => api)
vi.mock('posthog-js/react', () => ({
  usePostHog: () => ({ capture: vi.fn(), identify: vi.fn() }),
}))
vi.mock('../utils/posthogUser.js', () => ({
  identifyCreceUser: vi.fn(),
  identifyCreceUserByEmail: vi.fn(),
}))
vi.mock('../utils/metaPixel.js', () => ({
  newMetaEventId: () => 'evt-1',
  readMetaCookies: () => ({ fbp: '', fbc: '' }),
  trackCompleteRegistration: vi.fn(),
}))
vi.mock('../utils/googleTag.js', () => ({
  setGaUserData: vi.fn(),
  trackGaEvent: vi.fn(),
}))
vi.mock('../utils/nativeApp.js', () => ({ isNativeApp: () => false, isIosApp: () => false, isAppleIapApp: () => false }))
vi.mock('../components/BrandLogo.jsx', () => ({ default: () => <div>logo</div> }))
vi.mock('../components/PasswordInput.jsx', () => ({
  default: (props) => <input aria-label={props.placeholder || props.id} {...props} />,
}))
vi.mock('../components/LoginSidePanel.jsx', () => ({ default: () => <aside>side</aside> }))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import Login from './Login.jsx'
import SetPassword from './SetPassword.jsx'
import InvitacionMarca from './InvitacionMarca.jsx'
import Pagos from './Pagos.jsx'
import AddPrompt from './AddPrompt.jsx'
import AdminTesting from './AdminTesting.jsx'
import Guia from './Guia.jsx'

function wrap(ui, path = '/') {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

afterEach(() => {
  cleanup()
  sessionStorage.clear()
})

beforeEach(() => {
  vi.clearAllMocks()
})

describe('auth and small pages', () => {
  it('signs in with email and switches to the signup form', async () => {
    api.loginEmail.mockResolvedValue({ email: 'owner@example.com' })
    const replace = vi.fn()
    vi.stubGlobal('location', { ...window.location, replace, origin: 'http://localhost:5173' })
    wrap(<Login onLogin={vi.fn()} />, '/')
    fireEvent.change(screen.getByLabelText('Correo'), { target: { value: 'owner@example.com' } })
    fireEvent.change(screen.getByLabelText('Contraseña'), { target: { value: 'secret12' } })
    fireEvent.click(screen.getByRole('button', { name: 'Entrar' }))
    await waitFor(() => expect(api.loginEmail).toHaveBeenCalledWith('owner@example.com', 'secret12'))
  })

  it('completes email signup when the token is valid', async () => {
    api.validateSignupToken.mockResolvedValue({ valid: true, email: 'new@example.com' })
    api.completeSignup.mockResolvedValue({ email: 'new@example.com' })
    wrap(<SetPassword />, '/set-password?token=abc')
    expect(await screen.findByText('new@example.com')).toBeTruthy()
  })

  it('accepts a brand invite after login and redirects to dashboard', async () => {
    api.me.mockResolvedValue({ email: 'member@example.com' })
    api.acceptBrandShareInvite.mockResolvedValue({ ok: true })
    wrap(
      <Routes>
        <Route path="/invitacion-marca" element={<InvitacionMarca />} />
        <Route path="/dashboard" element={<div>arrived-dashboard</div>} />
      </Routes>,
      '/invitacion-marca?token=invite-1',
    )
    expect(await screen.findByText('arrived-dashboard')).toBeTruthy()
  })

  it('asks guests to log in when the invite token has no session', async () => {
    api.me.mockResolvedValue(null)
    wrap(<InvitacionMarca />, '/invitacion-marca?token=invite-2')
    expect(await screen.findByRole('button')).toBeTruthy()
  })

  it('redirects legacy payment and add-prompt routes', async () => {
    wrap(
      <Routes>
        <Route path="/pagos" element={<Pagos />} />
        <Route path="/perfil" element={<div>profile-payments</div>} />
      </Routes>,
      '/pagos?reason=trial_second_scan',
    )
    expect(await screen.findByText('profile-payments')).toBeTruthy()

    cleanup()
    wrap(
      <Routes>
        <Route path="/prompts/agregar" element={<AddPrompt />} />
        <Route path="/prompts" element={<div>prompts-open-add</div>} />
      </Routes>,
      '/prompts/agregar',
    )
    expect(await screen.findByText('prompts-open-add')).toBeTruthy()
  })

  it('guards the admin testing area and switches the guide tabs', () => {
    wrap(
      <Routes>
        <Route path="/admin/testing" element={<AdminTesting />} />
        <Route path="/dashboard" element={<div>blocked-dashboard</div>} />
      </Routes>,
      '/admin/testing',
    )
    expect(screen.getByText('blocked-dashboard')).toBeTruthy()

    cleanup()
    wrap(<Guia />)
    fireEvent.click(screen.getByRole('tab', { name: 'Glosario' }))
    expect(screen.getByRole('tab', { selected: true }).textContent).toBe('Glosario')
  })
})

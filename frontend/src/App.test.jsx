// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter, Outlet } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  me: vi.fn(),
  login: vi.fn(),
  logout: vi.fn().mockResolvedValue(undefined),
  adminStopImpersonating: vi.fn().mockResolvedValue({}),
  setAccessToken: vi.fn(),
}))

vi.mock('./api.js', () => api)
vi.mock('posthog-js/react', () => ({ usePostHog: () => ({ capture: vi.fn(), identify: vi.fn() }) }))
vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))
vi.mock('./components/LoadingQuipRotator.jsx', () => ({ default: () => <span>loading-quips</span> }))
vi.mock('./utils/posthogUser.js', () => ({ identifyCreceUser: vi.fn(), capturePosthogOnce: vi.fn() }))
vi.mock('./utils/metaPixel.js', () => ({ trackCompleteRegistration: vi.fn() }))
vi.mock('./utils/googleTag.js', () => ({
  setGaUserData: vi.fn(),
  trackGaEvent: vi.fn(),
}))
vi.mock('./utils/nativeApp.js', () => ({
  isNativeApp: () => false,
  isIosApp: () => false,
  isAppleIapApp: () => false,
  NATIVE_APP_STORAGE_KEY: 'cr_native_app_v1',
  MACOS_APP_STORAGE_KEY: 'cr_macos_app_v1',
}))
vi.mock('./webmcp/depsStore.js', () => ({ setWebMcpDeps: vi.fn() }))
vi.mock('./ScanRunningContext.jsx', () => ({
  ScanRunningProvider: ({ children }) => children,
}))
vi.mock('./components/WhatsAppFloatButton.jsx', () => ({ default: () => <div data-testid="wa" /> }))
vi.mock('./components/TrialPaywallModal.jsx', () => ({
  default: ({ onLogout }) => (
    <button type="button" onClick={onLogout}>paywall-logout</button>
  ),
}))
vi.mock('./components/LogoutConfirmModal.jsx', () => ({
  default: ({ open, onConfirm }) => open ? <button type="button" onClick={onConfirm}>confirm-logout</button> : null,
}))
vi.mock('./components/NativePagosGuard.jsx', () => ({ default: ({ children }) => children }))
vi.mock('./Layout.jsx', () => ({
  default: ({ onLogout, user }) => (
    <div>
      <span>layout:{user.email}</span>
      <button type="button" onClick={onLogout}>logout</button>
      <Outlet />
    </div>
  ),
}))
vi.mock('./Layout', () => ({
  default: ({ onLogout, user }) => (
    <div>
      <span>layout:{user.email}</span>
      <button type="button" onClick={onLogout}>logout</button>
      <Outlet />
    </div>
  ),
}))
vi.mock('./SetupOnlyLayout.jsx', () => ({
  default: ({ user }) => (
    <div>
      setup-layout:{user.email}
      <Outlet />
    </div>
  ),
}))
vi.mock('./SetupOnlyLayout', () => ({
  default: ({ user }) => (
    <div>
      setup-layout:{user.email}
      <Outlet />
    </div>
  ),
}))
vi.mock('./pages/Login.jsx', () => ({ default: ({ onLogin }) => <button type="button" onClick={onLogin}>login-cta</button> }))
vi.mock('./pages/Login', () => ({ default: ({ onLogin }) => <button type="button" onClick={onLogin}>login-cta</button> }))
vi.mock('./pages/SetPassword.jsx', () => ({ default: () => <div>set-password</div> }))
vi.mock('./pages/SetPassword', () => ({ default: () => <div>set-password</div> }))
vi.mock('./pages/Setup.jsx', () => ({ default: () => <div>setup-page</div> }))
vi.mock('./pages/Setup', () => ({ default: () => <div>setup-page</div> }))
vi.mock('./pages/Dashboard.jsx', () => ({ default: () => <div>dashboard-page</div> }))
vi.mock('./pages/Dashboard', () => ({ default: () => <div>dashboard-page</div> }))
vi.mock('./pages/Prompts.jsx', () => ({ default: () => <div>prompts-page</div> }))
vi.mock('./pages/Prompts', () => ({ default: () => <div>prompts-page</div> }))
vi.mock('./pages/AddPrompt.jsx', () => ({ default: () => <div>add-prompt</div> }))
vi.mock('./pages/AddPrompt', () => ({ default: () => <div>add-prompt</div> }))
vi.mock('./pages/PromptAnalysis.jsx', () => ({ default: () => <div>prompt-analysis</div> }))
vi.mock('./pages/PromptAnalysis', () => ({ default: () => <div>prompt-analysis</div> }))
vi.mock('./pages/Fuentes.jsx', () => ({ default: () => <div>fuentes-page</div> }))
vi.mock('./pages/Fuentes', () => ({ default: () => <div>fuentes-page</div> }))
vi.mock('./pages/Competidores.jsx', () => ({ default: () => <div>competidores-page</div> }))
vi.mock('./pages/Competidores', () => ({ default: () => <div>competidores-page</div> }))
vi.mock('./pages/Perfil.jsx', () => ({ default: () => <div>perfil-page</div> }))
vi.mock('./pages/Perfil', () => ({ default: () => <div>perfil-page</div> }))
vi.mock('./pages/Pagos.jsx', () => ({ default: () => <div>pagos-page</div> }))
vi.mock('./pages/Pagos', () => ({ default: () => <div>pagos-page</div> }))
vi.mock('./pages/MarcaNueva.jsx', () => ({ default: () => <div>marca-nueva</div> }))
vi.mock('./pages/MarcaNueva', () => ({ default: () => <div>marca-nueva</div> }))
vi.mock('./pages/AdminAuditLog.jsx', () => ({ default: () => <div>admin-audit</div> }))
vi.mock('./pages/AdminAuditLog', () => ({ default: () => <div>admin-audit</div> }))
vi.mock('./pages/AdminActivity.jsx', () => ({ default: () => <div>admin-activity</div> }))
vi.mock('./pages/AdminActivity', () => ({ default: () => <div>admin-activity</div> }))
vi.mock('./pages/AdminUsers.jsx', () => ({ default: () => <div>admin-users</div> }))
vi.mock('./pages/AdminUsers', () => ({ default: () => <div>admin-users</div> }))
vi.mock('./pages/AdminTesting.jsx', async () => {
  const { Outlet } = await import('react-router-dom')
  return { default: () => (<div>admin-testing<Outlet /></div>) }
})
vi.mock('./pages/AdminTesting', async () => {
  const { Outlet } = await import('react-router-dom')
  return { default: () => (<div>admin-testing<Outlet /></div>) }
})
vi.mock('./pages/GeoAccionables.jsx', () => ({ default: () => <div>geo-page</div> }))
vi.mock('./pages/GeoAccionables', () => ({ default: () => <div>geo-page</div> }))
vi.mock('./pages/Guia.jsx', () => ({ default: () => <div>guia-page</div> }))
vi.mock('./pages/Guia', () => ({ default: () => <div>guia-page</div> }))
vi.mock('./pages/InvitacionMarca.jsx', () => ({ default: () => <div>invite-page</div> }))
vi.mock('./pages/AdminTestingOverview.jsx', () => ({ default: () => <div>admin-testing-overview</div> }))
vi.mock('./pages/AdminActiveBrandVisibility.jsx', () => ({ default: () => <div>admin-visibility</div> }))
vi.mock('./pages/AdminContentGap.jsx', () => ({ default: () => <div>content-gap</div> }))
vi.mock('./pages/AdminUgcMentions.jsx', () => ({ default: () => <div>ugc-mentions</div> }))
vi.mock('./pages/AdminGeoDigest.jsx', () => ({ default: () => <div>geo-digest</div> }))
vi.mock('./pages/AdminGmbProfile.jsx', () => ({ default: () => <div>google-maps</div> }))
vi.mock('./pages/AdminCompetitorIntel.jsx', () => ({ default: () => <div>competitor-intel</div> }))
vi.mock('./components/adLibrary/AdminChatgptAdLibraryPage.jsx', () => ({
  default: () => <div>ad-library</div>,
}))

import App from './App.jsx'

function renderApp(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
})

beforeEach(() => {
  vi.clearAllMocks()
})

describe('App routing', () => {
  it('shows the signed-out login shell and can start Google login', async () => {
    api.me.mockResolvedValueOnce(null)
    renderApp('/')
    expect(screen.getByText('loading-quips')).toBeTruthy()
    fireEvent.click(await screen.findByRole('button', { name: 'login-cta' }))
    expect(api.login).toHaveBeenCalledOnce()
  })

  it('keeps users without a completed scan in the setup-only shell', async () => {
    api.me.mockResolvedValue({
      email: 'new@example.com',
      has_any_completed_scan: false,
      is_platform_admin: false,
    })
    renderApp('/setup')
    expect(await screen.findByText('setup-layout:new@example.com')).toBeTruthy()
    expect(await screen.findByText('setup-page')).toBeTruthy()
  })

  it('opens the analysis shell after a completed scan and confirms logout', async () => {
    api.me.mockResolvedValue({
      email: 'owner@example.com',
      has_any_completed_scan: true,
      is_platform_admin: true,
    })
    renderApp('/dashboard')
    expect(await screen.findByText('dashboard-page')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'logout' }))
    fireEvent.click(await screen.findByRole('button', { name: 'confirm-logout' }))
    await waitFor(() => expect(api.logout).toHaveBeenCalledOnce())
  })

  it('forces the trial paywall when the subscription is blocked', async () => {
    api.me.mockResolvedValue({
      email: 'trial@example.com',
      has_any_completed_scan: true,
      subscription_blocked: true,
    })
    renderApp('/dashboard')
    expect(await screen.findByRole('button', { name: 'paywall-logout' })).toBeTruthy()
  })

  it('logs out from the trial paywall without opening the confirm dialog', async () => {
    api.me.mockResolvedValue({
      email: 'trial@example.com',
      has_any_completed_scan: true,
      subscription_blocked: true,
    })
    renderApp('/dashboard')
    fireEvent.click(await screen.findByRole('button', { name: 'paywall-logout' }))
    await waitFor(() => expect(api.logout).toHaveBeenCalledOnce())
    expect(screen.queryByRole('button', { name: 'confirm-logout' })).toBeNull()
  })

  it('opens authenticated product routes and admin ad library', async () => {
    api.me.mockResolvedValue({
      email: 'owner@example.com',
      has_any_completed_scan: true,
      is_platform_admin: true,
      impersonating: true,
      real_user_email: 'real@example.com',
      native_client: 'macos-app',
    })
    renderApp('/prompts')
    expect(await screen.findByText('prompts-page')).toBeTruthy()
    cleanup()
    renderApp('/fuentes')
    expect(await screen.findByText('fuentes-page')).toBeTruthy()
    cleanup()
    renderApp('/accionables-geo')
    expect(await screen.findByText('geo-page')).toBeTruthy()
    cleanup()
    renderApp('/admin/testing/ad-library')
    expect(await screen.findByText(/ad-library|Cargando biblioteca/i)).toBeTruthy()
  })

  it('lets a platform admin without scans stay in the full layout setup routes', async () => {
    api.me.mockResolvedValue({
      email: 'admin@example.com',
      has_any_completed_scan: false,
      is_platform_admin: true,
    })
    renderApp('/admin/usuarios')
    expect(await screen.findByText('admin-users')).toBeTruthy()
  })

  it('reads the oauth hash token on boot', async () => {
    api.me.mockResolvedValue(null)
    window.history.replaceState = vi.fn()
    window.location.hash = '#cr_token=tok-1'
    renderApp('/')
    expect(await screen.findByRole('button', { name: 'login-cta' })).toBeTruthy()
    expect(api.setAccessToken).toHaveBeenCalled()
  })
})

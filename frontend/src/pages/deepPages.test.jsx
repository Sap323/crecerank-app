// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter, Outlet, Route, Routes } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, applyDefaultApiMocks, panelFixture } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})
vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))
vi.mock('posthog-js/react', () => ({
  usePostHog: () => ({ capture: vi.fn(), identify: vi.fn() }),
}))
vi.mock('../ScanRunningContext.jsx', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useScanRunning: () => ({
      scanRunning: false,
      promptRecalcBusy: false,
      showPeripheralScanUi: true,
      refreshScanRunning: vi.fn(),
      notifyScanStarted: vi.fn(),
    }),
  }
})
vi.mock('../hooks/useAnalysisProviderCacheKey.js', () => ({
  useAnalysisProviderCacheKey: () => '__all__',
  useEffectiveViewProviders: () => ['chatgpt'],
}))
vi.mock('../context/AnalysisProviderContext.jsx', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useAnalysisProvider: () => ({
      enabled: true,
      isFiltered: true,
      activeBrandId: 'brand-1',
      viewProviders: ['chatgpt'],
      setViewProviders: vi.fn(),
      setScanViewProviders: vi.fn(),
    }),
  }
})
vi.mock('../components/PageLoadingSplash.jsx', () => ({
  default: ({ title }) => <div>{title || 'loading-splash'}</div>,
}))
vi.mock('../components/OnboardingTour.jsx', () => ({ default: () => null }))
vi.mock('../utils/macosApp.js', () => ({
  isMacosApp: () => false,
  isNativeApp: () => false,
}))
vi.mock('../utils/nativeApp.js', () => ({
  isNativeApp: () => false,
  isIosApp: () => false,
  isAppleIapApp: () => false,
  getWebBillingUrl: () => 'https://crecerank.com/pagos',
  openWebBilling: vi.fn(),
}))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import Dashboard from './Dashboard.jsx'
import Perfil from './Perfil.jsx'
import Prompts from './Prompts.jsx'
import AdminUsers from './AdminUsers.jsx'
import Layout from '../Layout.jsx'
import Login from './Login.jsx'
import SetPassword from './SetPassword.jsx'
import MarcaNueva from './MarcaNueva.jsx'

const adminUser = {
  id: 'user-1',
  email: 'owner@example.com',
  is_platform_admin: true,
  plan: 'admin',
  plan_name: 'Admin',
  has_any_completed_scan: true,
  max_brands: 5,
}

function wrap(ui, path = '/dashboard', context = { user: adminUser }) {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route element={<Outlet context={context} />}>
            <Route path="*" element={ui} />
          </Route>
        </Routes>
      </MemoryRouter>
    </I18nProvider>,
  )
}

function clickFirst(name) {
  const el = screen.queryAllByRole('button', { name })[0]
  if (el && !el.disabled) fireEvent.click(el)
  return el
}

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  window.confirm = vi.fn(() => true)
  window.prompt = vi.fn(() => 'owner@example.com')
  window.alert = vi.fn()
  Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue() } })
})

afterEach(cleanup)

describe('deep page coverage', () => {
  it('opens dashboard summaries, switches scans and handles GA4', async () => {
    api.getGa4Summary.mockResolvedValue({
      connected: true,
      ga4_property_id: 'prop-1',
      ga4_account_id: 'acc-1',
      sessions: 80,
      timeseries: [
        { date: '2026-01-01', sessions: 10, ai_sessions: 2 },
        { date: '2026-01-02', sessions: 20, ai_sessions: 4 },
      ],
    })
    wrap(<Dashboard />, '/dashboard?scan_id=scan-1&ga4=connected')
    const simple = await screen.findByRole('button', { name: /Recibir resumen sencillo|Get simple summary/i })
    expect(screen.queryByText(/Google Analytics conectado|Metrics below cover the last 3 days/i)).toBeNull()
    fireEvent.click(simple)
    fireEvent.click(screen.getByRole('button', { name: /Qué cambió|What changed/i }))
    fireEvent.click(screen.getByRole('button', { name: /Resumen de prompts|Prompt summary/i }))
    fireEvent.click(screen.getByRole('button', { name: /Descargar en CSV|Download CSV/i }))
    clickFirst(/Desconectar GA4|Desconectar Google|Disconnect/i)
    const account = screen.queryByLabelText(/Cuenta|Account/)
    if (account) fireEvent.change(account, { target: { value: 'acc-1' } })
    const prop = screen.queryByLabelText(/Propiedad|Property/)
    if (prop) fireEvent.change(prop, { target: { value: 'prop-2' } })
    clickFirst(/^OK$/)
    const scanSelect = screen.queryAllByLabelText(/Análisis \(fecha\)|Scan \(date\)/i)[0]
    if (scanSelect) fireEvent.change(scanSelect, { target: { value: 'scan-0' } })
  }, 20000)

  it('shows the zero-visibility tutorial and dismisses it', async () => {
    api.getPanel.mockResolvedValue({
      ...panelFixture,
      summary: { prompts_with_mention: 0, total_prompts: 1, zero_visibility_tutorial: true },
      visibility_pct: 0,
    })
    localStorage.removeItem('crece_zero_vis_dismissed_once_v1')
    wrap(<Dashboard />, '/dashboard')
    const close = await screen.findByRole('button', { name: 'Cerrar' })
    fireEvent.click(close)
  })

  it('covers perfil extras, history delete, language and account actions', async () => {
    const onLogout = vi.fn()
    wrap(<Perfil user={adminUser} onLogout={onLogout} />, '/perfil')
    expect(await screen.findAllByText(/crecerank.com/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('switch'))
    clickFirst(/Mostrar la guía otra vez|Show guide again/i)
    const locale = screen.getByLabelText(/idioma|language/i)
    fireEvent.change(locale, { target: { value: 'en' } })
    fireEvent.click(screen.getByRole('tab', { name: /Histórico|History/i }))
    clickFirst(/eliminar|borrar|delete/i)
    fireEvent.click(screen.getByRole('tab', { name: /Cuenta y marcas|Account/i }))
    clickFirst(/Cerrar sesión|log out|logout/i)
    expect(onLogout).toHaveBeenCalled()
    clickFirst(/Eliminar cuenta|Delete account/i)
  })

  it('switches prompts to the deleted tab and opens add modal', async () => {
    wrap(<Prompts />, '/prompts')
    expect(await screen.findAllByText(/prompt/i)).toBeTruthy()
    await waitFor(() => expect(api.getPanel).toHaveBeenCalledWith(null, ['chatgpt']))
    const deleted = await screen.findByRole('tab', { name: /Borrados|Deleted/i })
    fireEvent.click(deleted)
    expect(await screen.findByText(/Prompt borrado/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: /Activos|Active/i }))
    const rowCb = screen.queryAllByLabelText(/Seleccionar prompt para eliminar|Select prompt/i)[0]
    if (rowCb) {
      fireEvent.click(rowCb)
      const del = screen.queryByRole('button', { name: /Eliminar 1 prompt|Delete 1/i })
      if (del) {
        fireEvent.click(del)
        await waitFor(() => expect(api.updatePrompts).toHaveBeenCalled())
      }
    }
    fireEvent.click(screen.getByRole('button', { name: /Resumen de prompts|Prompt summary/i }))
    expect(await screen.findByRole('dialog', { name: /Resumen de prompts|Prompt summary/i })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Cerrar resumen de prompts|Close prompt summary/i }))
    fireEvent.click(screen.getByRole('button', { name: /Descargar en CSV|Download CSV/i }))
    const add = screen.queryByRole('link', { name: /Agregar prompt|Add prompt/i })
      || screen.queryByRole('button', { name: /Agregar prompt|Add prompt/i })
    if (add) fireEvent.click(add)
    const area = screen.queryByPlaceholderText(/Cuál es la mejor|What is the best/i)
    if (area) {
      fireEvent.change(area, { target: { value: 'Mejores herramientas GEO para pymes uruguayas' } })
      clickFirst(/Agregar y analizar|Add and analyze/i)
      await waitFor(() => expect(api.appendPromptsToScan).toHaveBeenCalled())
    }
  })

  it('changes an admin user plan and deletes a Polar coupon', async () => {
    wrap(<AdminUsers />, '/admin/usuarios')
    expect(await screen.findByText('owner@example.com')).toBeTruthy()
    const planSelect = screen.getAllByRole('combobox')[0]
    fireEvent.change(planSelect, { target: { value: 'inicial' } })
    clickFirst(/guardar|save/i)
    const delDisc = screen.getAllByRole('button', { name: 'Eliminar' })[0]
    fireEvent.click(delDisc)
    await waitFor(() => expect(api.adminDeletePolarDiscount).toHaveBeenCalled())
  })

  it('opens mobile navigation on the authenticated layout', () => {
    render(
      <I18nProvider>
        <MemoryRouter initialEntries={['/dashboard']}>
          <Layout user={adminUser} onLogout={vi.fn()} />
        </MemoryRouter>
      </I18nProvider>,
    )
    const trigger = screen.getByRole('button', { name: 'Abrir menú' })
    fireEvent.click(trigger)
    expect(screen.getAllByText(/Dashboard/i).length).toBeGreaterThan(0)
    fireEvent.click(screen.getAllByRole('link', { name: /Prompts/i })[0])
  })

  it('covers login signup, oauth error and google click', async () => {
    api.requestEmailSignup.mockResolvedValue({})
    wrap(<Login onLogin={vi.fn()} />, '/?error=access_denied')
    fireEvent.click(screen.getByRole('button', { name: /Regístrate gratis/ }))
    fireEvent.change(screen.getByLabelText(/Correo/i), { target: { value: 'new@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Enviar enlace a mi correo' }))
    await waitFor(() => expect(api.requestEmailSignup).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('button', { name: /Gmail|Google/i }))
  })

  it('completes the set-password form', async () => {
    api.validateSignupToken.mockResolvedValue({ valid: true, email: 'new@example.com' })
    api.completeSignup.mockResolvedValue({ email: 'new@example.com' })
    wrap(<SetPassword />, '/set-password?token=abc')
    expect(await screen.findByText('new@example.com')).toBeTruthy()
    const pwInputs = document.querySelectorAll('input[type="password"]')
    fireEvent.change(pwInputs[0], { target: { value: 'secret12' } })
    fireEvent.change(pwInputs[1], { target: { value: 'secret12' } })
    fireEvent.click(screen.getByRole('button', { name: 'Crear cuenta' }))
    await waitFor(() => expect(api.completeSignup).toHaveBeenCalled())
  })

  it('loads brand edit mode on marca nueva', async () => {
    wrap(<MarcaNueva user={adminUser} />, '/marcas/nueva?edit=1')
    expect(await screen.findByDisplayValue(/crecerank.com/i)).toBeTruthy()
  })

  it('shows the trial sticky bar on layout', () => {
    const trialUser = {
      email: 'trial@example.com',
      plan: 'prueba',
      plan_stored: 'prueba',
      trial_ends_at: '2099-01-01T00:00:00Z',
      is_platform_admin: false,
      has_any_completed_scan: true,
    }
    render(
      <I18nProvider>
        <MemoryRouter initialEntries={['/dashboard']}>
          <Layout user={trialUser} onLogout={vi.fn()} />
        </MemoryRouter>
      </I18nProvider>,
    )
    expect(screen.getByLabelText('Recordatorio de período de prueba')).toBeTruthy()
  })
})

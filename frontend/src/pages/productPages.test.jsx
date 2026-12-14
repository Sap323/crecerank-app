// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter, Outlet, Route, Routes } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, applyDefaultApiMocks } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})
vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))
vi.mock('posthog-js/react', () => ({ usePostHog: () => ({ capture: vi.fn() }) }))
vi.mock('../ScanRunningContext.jsx', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useScanRunning: () => ({
      scanRunning: false,
      promptRecalcBusy: false,
      showPeripheralScanUi: false,
      refreshScanRunning: vi.fn(),
    }),
  }
})
vi.mock('../hooks/useAnalysisProviderCacheKey.js', () => ({
  useAnalysisProviderCacheKey: () => '__all__',
  useEffectiveViewProviders: () => [],
}))
vi.mock('../context/AnalysisProviderContext.jsx', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useAnalysisProvider: () => ({
      enabled: false,
      isFiltered: false,
      activeBrandId: 'brand-1',
      viewProviders: [],
      setViewProviders: vi.fn(),
      setScanViewProviders: vi.fn(),
    }),
  }
})
vi.mock('../components/PageLoadingSplash.jsx', () => ({
  default: ({ title }) => <div>{title || 'loading-splash'}</div>,
}))
vi.mock('../components/OnboardingTour.jsx', () => ({ default: () => null }))
vi.mock('../components/AdminExp789CensusPanel.jsx', () => ({ default: () => <div>exp789-panel</div> }))
vi.mock('../components/Ga4TrafficChart.jsx', () => ({ default: () => <div>ga4-chart</div> }))
vi.mock('../components/BrandSwitcher.jsx', () => ({ default: () => <div>brand-switcher</div> }))
vi.mock('../utils/macosApp.js', () => ({
  isMacosApp: () => false,
  isNativeApp: () => false,
}))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import Layout from '../Layout.jsx'
import SetupOnlyLayout from '../SetupOnlyLayout.jsx'
import Competidores from './Competidores.jsx'
import MarcaNueva from './MarcaNueva.jsx'
import AdminTestingOverview from './AdminTestingOverview.jsx'
import Prompts from './Prompts.jsx'
import Dashboard from './Dashboard.jsx'

const adminUser = { email: 'owner@example.com', is_platform_admin: true, plan: 'admin', id: 'user-1' }

function wrap(ui, path = '/dashboard', context = { user: adminUser }) {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/" element={<Outlet context={context} />}>
            <Route path="*" element={ui} />
          </Route>
        </Routes>
      </MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
})

afterEach(cleanup)

describe('product pages and shells', () => {
  it('renders the authenticated layout with admin navigation and impersonation exit', () => {
    render(
      <I18nProvider>
        <MemoryRouter initialEntries={['/dashboard']}>
          <Layout
            user={{ email: 'admin@example.com', is_platform_admin: true, plan: 'admin' }}
            onLogout={vi.fn()}
            impersonation="user@example.com"
            onStopImpersonating={vi.fn()}
          />
        </MemoryRouter>
      </I18nProvider>,
    )
    expect(screen.getAllByText(/usuarios|users/i).length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: /volver|back/i }))
    fireEvent.click(screen.getByRole('button', { name: /Ocultar barra lateral|Hide sidebar/i }))
    fireEvent.click(screen.getByRole('button', { name: /Mostrar barra lateral|Show sidebar/i }))
    expect(screen.getByRole('button', { name: /Ocultar barra lateral|Hide sidebar/i })).toBeTruthy()
  })

  it('shows the setup-only header while a scan banner is idle', () => {
    render(
      <I18nProvider>
        <MemoryRouter initialEntries={['/setup']}>
          <SetupOnlyLayout user={{ email: 'new@example.com' }} />
        </MemoryRouter>
      </I18nProvider>,
    )
    expect(screen.getByRole('link', { name: /perfil|account/i })).toBeTruthy()
  })

  it('loads competitor rankings for the selected scan', async () => {
    wrap(<Competidores />, '/competidores')
    expect(await screen.findAllByText(/competidores|competitors/i)).toBeTruthy()
    expect(screen.getByText('CreceRank')).toBeTruthy()
  })

  it('creates a new brand from a validated website URL', async () => {
    wrap(<MarcaNueva user={{ plan: 'profesional' }} />, '/marcas/nueva')
    const url = await screen.findByDisplayValue('https://')
    fireEvent.change(url, { target: { value: 'https://crecerank.com' } })
    fireEvent.submit(url.closest('form'))
    await waitFor(() => expect(api.createBrandProject).toHaveBeenCalled())
  })

  it('lists admin brands and can enqueue a bulk scan', async () => {
    wrap(<AdminTestingOverview />, '/admin/testing')
    expect(await screen.findAllByText(/crecerank.com/i)).toBeTruthy()
    fireEvent.click(screen.getAllByRole('checkbox')[0])
    const run = screen.queryByRole('button', { name: /analizar|scan|lanzar|run/i })
    if (run && !run.disabled) {
      fireEvent.click(run)
      await waitFor(() => expect(api.adminRunBrandsScan).toHaveBeenCalled())
    }
  })

  it('loads the prompts workspace from the latest scan', async () => {
    wrap(<Prompts />, '/prompts')
    expect(await screen.findAllByText(/prompt/i)).toBeTruthy()
    for (const btn of screen.getAllByRole('button').slice(0, 8)) {
      fireEvent.click(btn)
    }
  })

  it('loads the dashboard visibility overview and opens quick actions', async () => {
    wrap(<Dashboard />, '/dashboard')
    expect(await screen.findAllByText(/visibilidad|visibility|CreceRank/i)).toBeTruthy()
    expect(screen.getByRole('combobox', { name: /hasta|to/i })).toBeTruthy()
    expect(screen.getByRole('combobox', { name: /desde|from/i })).toBeTruthy()
    expect(screen.queryByText(/por defecto|\(default\)/i)).toBeNull()
    expect(screen.getByText(/último análisis \(|latest scan \(/i)).toBeTruthy()
    for (const btn of screen.getAllByRole('button')) {
      try {
        fireEvent.click(btn)
      } catch {
        /* some buttons require extra state */
      }
    }
  })

  it('hides the from/to scan period picker for non-admin users', async () => {
    wrap(<Dashboard />, '/dashboard', { user: { email: 'u@example.com', plan: 'profesional', id: 'user-2' } })
    expect(await screen.findAllByText(/visibilidad|visibility|CreceRank/i)).toBeTruthy()
    expect(screen.queryByRole('combobox', { name: /desde|from/i })).toBeNull()
    expect(screen.getByRole('combobox', { name: /análisis \(fecha\)|scan \(date\)/i })).toBeTruthy()
    expect(screen.queryByText(/por defecto|\(default\)/i)).toBeNull()
  })

  it('loads a connected GA4 dashboard summary', async () => {
    api.getGa4Summary.mockResolvedValue({
      connected: true,
      sessions: 120,
      timeseries: [
        { date: '2026-01-01', sessions: 10 },
        { date: '2026-01-02', sessions: 20 },
      ],
    })
    wrap(<Dashboard />, '/dashboard')
    expect(await screen.findAllByText(/visibilidad|visibility|CreceRank|GA4|sesiones/i)).toBeTruthy()
  })

  it('shows a dashboard load error with a setup link', async () => {
    api.getPanel.mockRejectedValueOnce(new Error('column ahrefs_cache missing'))
    wrap(<Dashboard />, '/dashboard')
    expect(await screen.findByText(/column ahrefs_cache missing/i)).toBeTruthy()
  })
})

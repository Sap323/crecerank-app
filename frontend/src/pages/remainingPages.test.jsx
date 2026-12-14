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
      showPeripheralScanUi: false,
      refreshScanRunning: vi.fn(),
      notifyScanStarted: vi.fn(),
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
vi.mock('../components/PostRegistrationOnboarding/PostRegistrationOnboarding.jsx', () => ({
  default: () => null,
}))
vi.mock('../utils/macosApp.js', () => ({
  isMacosApp: () => false,
  isNativeApp: () => false,
}))
vi.mock('../utils/nativeApp.js', () => ({
  isNativeApp: () => false,
  isIosApp: () => false,
  isAppleIapApp: () => false,
}))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import Setup from './Setup.jsx'
import Perfil from './Perfil.jsx'
import Fuentes from './Fuentes.jsx'
import GeoAccionables from './GeoAccionables.jsx'
import AdminUsers from './AdminUsers.jsx'
import AdminActivity from './AdminActivity.jsx'
import AdminAuditLog from './AdminAuditLog.jsx'
import PromptAnalysis from './PromptAnalysis.jsx'
import Dashboard from './Dashboard.jsx'

const adminUser = {
  id: 'user-1',
  email: 'owner@example.com',
  is_platform_admin: true,
  actor_is_platform_admin: true,
  plan: 'admin',
  has_any_completed_scan: true,
  post_registration_onboarding_done: true,
}

function wrap(ui, path = '/setup', context = { user: adminUser }) {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/" element={<Outlet context={context} />}>
            <Route path="prompts/:promptId" element={ui} />
            <Route path="*" element={ui} />
          </Route>
        </Routes>
      </MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  applyDefaultApiMocks()
  window.confirm = vi.fn(() => true)
  window.alert = vi.fn()
  Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue() } })
})

afterEach(cleanup)

describe('remaining product pages', () => {
  it('loads setup with an existing brand and continues to prompts', async () => {
    wrap(<Setup user={adminUser} />, '/setup')
    expect(screen.queryByText(/disponibles en tu plan/i)).toBeNull()
    expect(await screen.findByDisplayValue(/crecerank.com/i)).toBeTruthy()
    expect(screen.queryByText(/modelos para el primer análisis/i)).toBeNull()
    expect(screen.queryByRole('button', { name: /Saltar paso 1|skip step 1/i })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Continuar/ }))
    expect(await screen.findAllByText(/prompt|variacion|variación/i)).toBeTruthy()
    const run = await screen.findByRole('button', { name: 'Ejecutar análisis' })
    fireEvent.change(screen.getByPlaceholderText('Agregar variación'), { target: { value: 'Crece Rank' } })
    fireEvent.click(screen.getAllByRole('button', { name: '+ Agregar' }).at(-1))
    fireEvent.click(screen.getByRole('button', { name: 'Ver ejemplos ideales' }))
    expect(screen.queryByText(/palabras clave de ejemplo del paso 1/i)).toBeNull()
    fireEvent.click(run)
    await waitFor(() => expect(api.runScan).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('button', { name: 'Limpiar prompts' }))
    fireEvent.click(screen.getByRole('button', { name: 'Atrás' }))
  })

  it('starts a fast scan for every manual analysis', async () => {
    const trialUser = {
      id: 'user-trial',
      email: 'trial@example.com',
      is_platform_admin: false,
      actor_is_platform_admin: false,
      plan: 'prueba',
      plan_stored: 'prueba',
      has_any_completed_scan: false,
      post_registration_onboarding_done: true,
      phone: '099123456',
    }
    api.getBrand.mockResolvedValue({
      brand_id: 'brand-1',
      url: 'https://crecerank.com',
      country_iso: 'UY',
      keywords: ['geo'],
      variations: ['CreceRank'],
      prompts: [{ id: 'p1', text: 'Mejores herramientas GEO para pymes', included_in_scan: true }],
      max_prompt_slots: 2,
      can_run_scans: true,
    })
    api.runScan.mockResolvedValue({ scan_id: 'scan-fast', fast_scan: true })
    wrap(<Setup user={trialUser} />, '/setup', { user: trialUser })
    fireEvent.click(await screen.findByRole('button', { name: /Continuar/ }))
    const run = await screen.findByRole('button', { name: 'Ejecutar análisis' })
    fireEvent.click(run)
    await waitFor(() => expect(api.runScan).toHaveBeenCalledWith('brand-1', { fastScan: true }))
  })

  it('lists brands on the profile account tab and switches tabs', async () => {
    wrap(<Perfil user={adminUser} onLogout={vi.fn()} />, '/perfil')
    expect(await screen.findAllByText(/crecerank.com/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: 'Pagos' }))
    fireEvent.click(screen.getByRole('tab', { name: 'MCP' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Histórico' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Cuenta y marcas' }))
    const trigger = screen.getAllByRole('button').find((el) => /crecerank/i.test(el.textContent || ''))
    if (trigger) fireEvent.click(trigger)
  })

  it('requires a phone before creating a brand on first-time setup', async () => {
    const newbie = { ...adminUser, has_any_completed_scan: false, phone: '', plan: 'prueba' }
    wrap(<Setup user={newbie} />, '/setup', { user: newbie })
    expect(await screen.findByDisplayValue(/crecerank.com/i)).toBeTruthy()
    expect(screen.getByText('Celular')).toBeTruthy()
    const phone = screen.getByPlaceholderText('9 11 1234 5678')
    expect(phone.required).toBe(true)
    expect(screen.queryByText(/\(opcional\)/i)).toBeNull()
    expect(screen.queryByText(/prefijo del país objetivo/i)).toBeNull()
    expect(screen.queryByPlaceholderText(/separadas por coma/i)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Continuar/ }))
    expect(await screen.findByText('Ingresa tu número de celular.')).toBeTruthy()
    expect(api.createBrand).not.toHaveBeenCalled()
    fireEvent.change(phone, { target: { value: '99123456' } })
    fireEvent.click(screen.getByRole('button', { name: /Continuar/ }))
    await waitFor(() => expect(api.createBrand).toHaveBeenCalled())
    const payload = api.createBrand.mock.calls.at(-1)?.[0]
    expect(payload.phone).toBe('99123456')
    expect(payload.phone_country_iso).toBe('UY')
    expect(payload.keywords).toEqual([])
  })

  it('loads sources grouped by domain and applies filters', async () => {
    wrap(<Fuentes />, '/fuentes')
    expect(await screen.findByRole('button', { name: 'Descargar CSV' })).toBeTruthy()
    expect(await screen.findAllByText(/example|fuentes|sources|editorial/i)).toBeTruthy()
    const search = screen.queryByRole('textbox')
    if (search) fireEvent.change(search, { target: { value: 'example' } })
    for (const btn of screen.getAllByRole('button').slice(0, 12)) {
      fireEvent.click(btn)
    }
  })

  it('hides the sources CSV download from non-admins', async () => {
    wrap(<Fuentes />, '/fuentes', {
      user: {
        ...adminUser,
        is_platform_admin: false,
        actor_is_platform_admin: false,
        plan: 'profesional',
      },
    })
    expect(await screen.findAllByText(/example|fuentes|sources|editorial/i)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /descargar csv|download csv|baixar csv/i })).toBeNull()
  })

  it('shows page numbers when there are more than 20 sources', async () => {
    const { invalidateScanBundle } = await import('../utils/scanBundleCache.js')
    const { clearPersistedSources } = await import('../utils/sourcesPanelPersist.js')
    invalidateScanBundle()
    clearPersistedSources()
    api.getSources.mockResolvedValue({
      scan_id: 'scan-1',
      cache_token: 'tok-page',
      sources: Array.from({ length: 25 }, (_, i) => ({
        url: `https://site-${i}.example/page`,
        label: `Site ${i}`,
        relevance_score: 50 - i,
        citation_count: 1,
        url_category: 'editorial',
        mentions_brand: false,
      })),
    })
    wrap(<Fuentes />, '/fuentes')
    expect(await screen.findByRole('navigation', { name: /paginación de fuentes|sources pagination/i })).toBeTruthy()
    expect(screen.getByText('site-0.example')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /página 2|page 2/i }))
    expect(screen.getByRole('button', { name: /página 2|page 2/i }).getAttribute('aria-current')).toBe('page')
    expect(screen.queryByText('site-0.example')).toBeNull()
    expect(screen.getByText('site-20.example')).toBeTruthy()
  })

  it('loads GEO actionables and can switch to the status tab', async () => {
    wrap(<GeoAccionables />, '/geo-accionables')
    expect(await screen.findAllByText(/accionable|playbook|GEO|progreso|progress/i)).toBeTruthy()
    const statusTab = screen.queryByRole('button', { name: /análisis técnico|technical analysis|estado|status|auditor/i })
    if (statusTab) fireEvent.click(statusTab)
    fireEvent.click(screen.getByRole('button', { name: 'Accionables por fecha' }))
    for (const box of screen.queryAllByRole('checkbox').slice(0, 4)) {
      fireEvent.click(box)
    }
  })

  it('lists admin users and can change a plan', async () => {
    api.adminSetUserPlan.mockResolvedValue({
      plan_db: 'inicial',
      plan_effective: 'inicial',
      plan_effective_name: 'Inicial',
      platform_admin: false,
    })
    wrap(<AdminUsers />, '/admin/usuarios')
    expect(await screen.findByText('owner@example.com')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Marcas \(borrar duplicados\)/ }))
    expect(await screen.findByText(/https:\/\/crecerank.com/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Entrar como/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Email' }))
    fireEvent.click(screen.getByRole('button', { name: 'Actualizar' }))
  })

  it('starts a perplexity backfill on the same completed scan', async () => {
    api.adminBackfillScanPerplexity.mockResolvedValue({ status: 'started', scan_id: 'scan-1', tasks: 2 })
    wrap(<AdminActivity />, '/admin/actividad')
    fireEvent.click(await screen.findByRole('button', { name: 'Ver' }))
    const btn = await screen.findByRole('button', { name: 'Completar Perplexity' })
    fireEvent.click(btn)
    await waitFor(() => expect(api.adminBackfillScanPerplexity).toHaveBeenCalledWith('scan-1'))
    expect(await screen.findByText(/Perplexity se está completando en este análisis \(2 consultas\)/)).toBeTruthy()
    expect(screen.getByText(/Actualiza para ver el resultado/)).toBeTruthy()
  })

  it('filters admin scans by web, brand, or email', async () => {
    wrap(<AdminActivity />, '/admin/actividad')
    const input = await screen.findByRole('searchbox', { name: /web, marca o mail/i })
    fireEvent.change(input, { target: { value: 'acme.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Buscar' }))
    await waitFor(() =>
      expect(api.adminActivityScans).toHaveBeenCalledWith(expect.objectContaining({ q: 'acme.com', offset: 0 })),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Limpiar' }))
    await waitFor(() => {
      const last = api.adminActivityScans.mock.calls.at(-1)[0]
      expect(last).toEqual(expect.objectContaining({ q: '', offset: 0 }))
    })
  })

  it('lists admin scan activity and can refresh', async () => {
    wrap(<AdminActivity />, '/admin/actividad')
    const ver = await screen.findByRole('button', { name: 'Ver' })
    fireEvent.click(ver)
    await waitFor(() => expect(api.adminScanDetail).toHaveBeenCalled())
    const refresh = screen.getByRole('button', { name: /actualizar|refresh/i })
    fireEvent.click(refresh)
  })

  it('lists admin audit events', async () => {
    wrap(<AdminAuditLog />, '/admin/audit')
    expect(await screen.findByText(/System log/)).toBeTruthy()
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'scan' } })
    await waitFor(() => expect(api.adminAuditEvents).toHaveBeenCalled())
  })

  it('loads prompt analysis for a selected prompt', async () => {
    wrap(<PromptAnalysis />, '/prompts/p1')
    expect(await screen.findAllByText(/Mejores herramientas GEO|prompt|visibilidad|visibility/i)).toBeTruthy()
    for (const btn of screen.getAllByRole('button').slice(0, 10)) {
      try {
        fireEvent.click(btn)
      } catch {
        /* ignore */
      }
    }
  })

  it('invites a collaborator and saves brand variations from profile', async () => {
    wrap(<Perfil user={adminUser} onLogout={vi.fn()} />, '/perfil')
    expect(await screen.findAllByText(/crecerank.com/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /crecerank.com/i }))
    fireEvent.click(screen.getByRole('button', { name: 'Dar acceso con enlace' }))
    fireEvent.change(screen.getByPlaceholderText('correo@ejemplo.com'), { target: { value: 'colab@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Generar enlace' }))
    await waitFor(() => expect(api.createBrandShareInvite).toHaveBeenCalled())
    const copy = await screen.findByRole('button', { name: 'Copiar enlace' })
    fireEvent.click(copy)
    const revoke = screen.queryByRole('button', { name: /Quitar acceso/ })
    if (revoke) fireEvent.click(revoke)
    const variationInput = screen.getByPlaceholderText(/Ej\. Mi Marca/)
    fireEvent.change(variationInput, { target: { value: 'Crece Rank' } })
    fireEvent.click(screen.getByRole('button', { name: 'Agregar' }))
    fireEvent.click(screen.getByRole('button', { name: 'Guardar variaciones' }))
    await waitFor(() => expect(api.updateVariations).toHaveBeenCalled())
    const official = screen.queryByLabelText(/nombre oficial|official name/i)
    if (official) {
      fireEvent.change(official, { target: { value: 'CreceRank GEO' } })
      const saveName = screen.queryByRole('button', { name: /Guardar nombre/ })
      if (saveName) fireEvent.click(saveName)
    }
  })

  it('reconciles the admin scan queue and copies a scan id', async () => {
    wrap(<AdminActivity />, '/admin/actividad')
    const reconcile = await screen.findByRole('button', { name: /Liberar cola atascada/ })
    fireEvent.click(reconcile)
    await waitFor(() => expect(api.adminScanQueueReconcile).toHaveBeenCalled())
    const copy = screen.getByTitle('Copiar ID completo')
    fireEvent.click(copy)
  })

  it('connects GA4 from the dashboard and toggles competitor sort', async () => {
    wrap(<Dashboard />, '/dashboard')
    const connect = await screen.findByRole('button', { name: 'Conectar Google Analytics y Search Console' })
    fireEvent.click(connect)
    expect(api.startGa4OAuth).toHaveBeenCalled()
    screen.queryAllByRole('button', { name: /Visibilidad|Visibility/i }).slice(0, 2).forEach((btn) => fireEvent.click(btn))
  })

  it('shows Google impressions next to the AI session share and hides the other Search Console metrics', async () => {
    api.getGa4Summary.mockResolvedValue({
      connected: true,
      configured: true,
      gsc_site_url: 'sc-domain:marca.com',
      gsc: { clicks: 12, impressions: 3400, ctr: 0.02, position: 8.2 },
      total_sessions: 100,
      ai_sessions: 10,
      ai_sessions_pct: 10,
      top_pages: [
        {
          host: 'app.crecerank.com',
          path: '/dashboard',
          title: 'Crecerank | Aumenta la visibilidad IA de tu marca',
          url: 'https://app.crecerank.com/dashboard',
        },
      ],
      ai_traffic_by_source: [],
      sessions_timeseries: [],
    })
    const first = wrap(<Dashboard />, '/dashboard')
    expect(await screen.findByText('Impresiones en Google')).toBeTruthy()
    expect(screen.getByText('Incluye AI Overviews y AI Mode.')).toBeTruthy()
    expect(screen.getByText('3.400')).toBeTruthy()
    expect(screen.queryByText('Clics')).toBeNull()
    expect(screen.queryByText('CTR')).toBeNull()
    expect(screen.queryByText('Posición media')).toBeNull()
    const pageLink = screen.getByRole('link', { name: /Aumenta la visibilidad IA/i })
    expect(pageLink.getAttribute('href')).toBe('https://app.crecerank.com/dashboard')
    expect(screen.getByText('app.crecerank.com/dashboard')).toBeTruthy()
    first.unmount()

    api.getGa4Summary.mockResolvedValue({ connected: true, configured: false, gsc_site_url: null })
    wrap(<Dashboard />, '/dashboard?ga4=connected&gsc=no_site')
    expect(await screen.findByText(/no tiene una propiedad verificada de Search Console/)).toBeTruthy()
    expect(screen.queryByText(/Search Console conectado/)).toBeNull()
  })

  it('shows Cargando KPIs and a 40s chart bar during a live fast scan', async () => {
    api.getPanel.mockResolvedValue({
      ...panelFixture,
      scan_live: true,
      visibility_pct: null,
      scan_started_at: new Date().toISOString(),
      progressive: {
        cloro_done: false,
        sources_ready: false,
        competitors_ready: false,
        pending_providers: ['chatgpt'],
      },
      summary: { ...panelFixture.summary, avg_position: 2, prompts_with_mention: 1, total_prompts: 4 },
    })
    wrap(<Dashboard />, '/dashboard')
    expect(await screen.findByRole('progressbar')).toBeTruthy()
    expect(screen.queryByText('#2')).toBeNull()
    expect(screen.getAllByText('Cargando').length).toBeGreaterThanOrEqual(3)
  })

  it('continues setup step 1 for an existing brand and loads suggestions', async () => {
    api.getBrand
      .mockResolvedValueOnce({
        brand_id: 'brand-1',
        url: 'https://crecerank.com',
        country_iso: 'UY',
        keywords: [],
        variations: [],
        prompts: [],
        max_prompt_slots: 10,
        can_run_scans: true,
      })
      .mockResolvedValue({
        brand_id: 'brand-1',
        url: 'https://crecerank.com',
        country_iso: 'UY',
        keywords: [],
        variations: [],
        prompts: [],
        max_prompt_slots: 10,
        can_run_scans: true,
      })
    wrap(<Setup user={adminUser} />, '/setup')
    expect(await screen.findByDisplayValue(/crecerank.com/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Continuar/ }))
    await waitFor(() => expect(api.createBrand).toHaveBeenCalled())
    await waitFor(() => expect(api.suggest).toHaveBeenCalled())
  })

  it('shows a dashboard load error and an empty competitors state', async () => {
    api.getPanel.mockRejectedValue(new Error('panel caído'))
    wrap(<Dashboard />, '/dashboard')
    expect(await screen.findByRole('link', { name: /configuración de marca|setup/i })).toBeTruthy()
    cleanup()
    applyDefaultApiMocks()
    api.getPanel.mockResolvedValue({
      ...panelFixture,
      competitors: [],
      results_by_prompt: [],
      visibility_history: [],
      completed_scans_select: [],
      summary: { prompts_with_mention: 0, total_prompts: 0 },
    })
    wrap(<Dashboard />, '/dashboard')
    expect(await screen.findAllByText(/CreceRank|visibilidad|visibility/i)).toBeTruthy()
  })
})

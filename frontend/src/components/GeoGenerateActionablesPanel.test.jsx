// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { I18nProvider, useI18n } from '../i18n/I18nContext.jsx'
import { api, applyDefaultApiMocks, playbookFixture } from '../test/mockApi.js'
import GeoGenerateActionablesPanel, { GEO_PLAYBOOK_REFRESH_EVENT } from './GeoGenerateActionablesPanel.jsx'
import { TechnicalTable } from '../pages/AdminGeoDigest.jsx'
import GeoPlaybookAccionablesPanel from './GeoPlaybookAccionablesPanel.jsx'
import GeoAccionables from '../pages/GeoAccionables.jsx'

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
let outletUser = { id: 'u1', email: 'owner@acme.com' }

vi.mock('react-router-dom', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useOutletContext: () => ({ user: outletUser }),
  }
})

const doneRun = {
  id: 'digest-1',
  status: 'done',
  running: false,
  created_at: '2026-09-10T10:00:00Z',
  visibility_pct: 18,
  sections: {
    technical: { home_ok: true },
    ugc: {
      generated: true,
      items: [
        { ugc_item_id: 'u2', channel: 'youtube', url: 'https://youtube.com/watch?v=1', title: 'Video GEO' },
        { ugc_item_id: 'u1', channel: 'reddit', url: 'https://reddit.com/r/x/1', title: 'Hilo CRM' },
      ],
      total_pending: 4,
      total_commented: 1,
    },
    content: { meta: { sitemap_urls_count: 12 } },
    competitors: { brand: { name: 'Acme', metrics: {} }, meta: {} },
  },
  items: {
    technical: [
      {
        id: 'technical:sitemap',
        kind: 'technical',
        title: 'Mapa del sitio',
        payload: { check_id: 'sitemap', title: 'Mapa del sitio', status: 'fail', summary: 'Sin sitemap' },
      },
      {
        id: 'technical:ga4',
        kind: 'technical',
        title: 'Google Analytics 4 (GA4)',
        payload: { check_id: 'ga4', title: 'Google Analytics 4 (GA4)', status: 'fail', summary: 'No detectamos GA4' },
      },
      {
        id: 'technical:about',
        kind: 'technical',
        title: 'Página “Sobre nosotros”',
        ok: true,
        payload: { check_id: 'about_page', title: 'Página “Sobre nosotros”', status: 'pass', summary: 'Encontrada: /nosotros.' },
      },
    ],
    content_gap: [
      {
        id: 'content_gap:crm',
        kind: 'content_gap',
        payload: {
          keyword: 'crm para pymes',
          status: 'gap',
          headlines: ['Mejores CRM para pymes'],
          volume: 1200,
          volume_provider: 'ahrefs',
          difficulty: null,
          difficulty_provider: 'dataforseo',
          keyword_source: 'dfs_suggestion',
        },
      },
    ],
    directory: [
      { id: 'directory:g2.com', kind: 'directory', payload: { host: 'g2.com', name: 'G2', listed: false } },
      { id: 'directory:toolify.ai', kind: 'directory', payload: { host: 'toolify.ai', name: 'Toolify', listed: true } },
    ],
    competitor: [
      {
        id: 'competitor:rival.com',
        kind: 'competitor',
        payload: { name: 'Rival', domain: 'rival.com', visibility_pct: 40, reasons: [] },
      },
    ],
  },
  summary: {
    technical_ok: 0,
    technical_total: 1,
    content_gaps: 1,
    content_total: 1,
    directories_missing: 1,
    ugc_pending: 1,
    competitors_above: 1,
  },
}

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

function PlaybookPanel() {
  const { t, localeTag } = useI18n()
  return <GeoPlaybookAccionablesPanel brandId="brand-1" t={t} isEn={false} localeTag={localeTag} />
}

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  outletUser = { id: 'u1', email: 'owner@acme.com' }
  applyDefaultApiMocks()
  api.listBrands.mockResolvedValue({ brands: [{ id: 'brand-1', is_active: true }], active_brand_id: 'brand-1' })
  api.getGeoDigestLatest.mockResolvedValue({ run: null })
})

afterEach(cleanup)

describe('GeoGenerateActionablesPanel', () => {
  it('shows the generate button and empty state before a run', async () => {
    wrap(<GeoGenerateActionablesPanel brandId="brand-1" holdMs={20} />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Generar accionables GEO' })).toBeTruthy())
    expect(screen.getByText(/Todavía no generaste accionables GEO/)).toBeTruthy()
    expect(screen.queryByText('Mail')).toBeNull()
    expect(screen.queryByText('En el mail')).toBeNull()
  })

  it('renders collapsed sections with competitors first and directories last', async () => {
    api.getGeoDigestLatest.mockResolvedValue({ run: doneRun })
    wrap(<GeoGenerateActionablesPanel brandId="brand-1" holdMs={20} />)
    await waitFor(() => expect(screen.getByRole('button', { name: /Competidores/ })).toBeTruthy())
    const sectionTabs = screen.getAllByRole('button').filter((el) => /^[1-7]/.test((el.textContent || '').trim()))
    expect(sectionTabs.map((el) => el.textContent)).toEqual([
      '1CompetidoresCompetidores: 1',
      '2Base técnicaTécnico 0/1 OK',
      '3Mediciones0/1 OK',
      '4Credibilidad IA1/9 OK',
      '5Dónde comentarUGC: 1 para comentar',
      '6Content gapsGaps: 1/1',
      '7DirectoriosDirectorios faltantes: 1',
    ])
    expect(screen.queryByText('Google Analytics 4 (GA4)')).toBeNull()
    expect(screen.queryByText('En el mail')).toBeNull()
    expect(screen.queryByText('Ver preview')).toBeNull()
    expect(screen.queryByText('Enviarme test')).toBeNull()
    expect(screen.queryByText(/Re-verificado en vivo/)).toBeNull()
    expect(screen.queryByText(/Último análisis decía/)).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /Base técnica/ }))
    expect(screen.getByText('Mapa del sitio')).toBeTruthy()
    expect(screen.queryByText('Google Analytics 4 (GA4)')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /Mediciones/ }))
    expect(screen.getByText('Google Analytics 4 (GA4)')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /Credibilidad IA/ }))
    expect(screen.getByText('Página “Sobre nosotros”')).toBeTruthy()
    expect(screen.getByText('Encontrada: /nosotros.')).toBeTruthy()
    expect(screen.getByText('Autor visible en los artículos')).toBeTruthy()
    expect(screen.getAllByText('No data').length).toBeGreaterThan(0)
    expect(screen.queryByText('Último análisis decía')).toBeNull()
    expect(screen.queryByText('Igual que hoy')).toBeNull()
    expect(screen.queryByLabelText('Hecho')).toBeNull()
    expect(screen.queryByLabelText('En el mail')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /Content gaps/ }))
    expect(screen.getByText('crm para pymes')).toBeTruthy()
    expect(screen.getByText(/Volumen: 1/)).toBeTruthy()
    expect(screen.queryByText(/Dificultad/)).toBeNull()
    expect(screen.queryByText(/ahrefs/i)).toBeNull()
    expect(screen.queryByText(/dataforseo/i)).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /Dónde comentar/ }))
    const ugcHeadings = screen.getAllByRole('heading', { level: 3 }).map((el) => el.textContent)
    expect(ugcHeadings).toEqual(['Reddit', 'YouTube'])
    expect(screen.getByText('Hilo CRM')).toBeTruthy()
    expect(screen.getByText('Video GEO')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /Directorios/ }))
    expect(screen.getByText('G2')).toBeTruthy()
    expect(screen.getByText('Ya estás en:')).toBeTruthy()
    expect(screen.getByText('Toolify')).toBeTruthy()
    expect(screen.queryByText(/No pudimos leer el sitemap/)).toBeNull()
  })

  it('shows no data on every technical check when the site could not be fetched', async () => {
    api.getGeoDigestLatest.mockResolvedValue({
      run: {
        ...doneRun,
        sections: { ...doneRun.sections, technical: { home_ok: false, home_status: 0 } },
      },
    })
    wrap(<GeoGenerateActionablesPanel brandId="brand-1" holdMs={20} />)
    await waitFor(() => expect(screen.getByRole('button', { name: /Base técnica/ })).toBeTruthy())
    expect(screen.getByRole('button', { name: /Base técnica/ }).textContent).toMatch(/No data/)
    fireEvent.click(screen.getByRole('button', { name: /Base técnica/ }))
    expect(screen.getAllByText('No data').length).toBeGreaterThan(1)
    expect(screen.queryByText('Sin sitemap')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Mediciones/ }))
    expect(screen.queryByText('No detectamos GA4')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Credibilidad IA/ }))
    expect(screen.getByText('Encontrada: /nosotros.')).toBeTruthy()
    expect(screen.getByText('Autor visible en los artículos')).toBeTruthy()
    expect(screen.queryByText('Falta')).toBeNull()
  })

  it('blurs points 3 to 5 for trial users, like the GEO playbook', async () => {
    api.getGeoDigestLatest.mockResolvedValue({ run: doneRun })
    wrap(
      <GeoGenerateActionablesPanel
        brandId="brand-1"
        holdMs={20}
        user={{ id: 'u1', plan: 'prueba', plan_stored: 'prueba' }}
      />,
    )
    await waitFor(() => expect(screen.getByRole('button', { name: /Competidores/ })).toBeTruthy())
    expect(screen.getAllByText('Plan pago')).toHaveLength(3)
    fireEvent.click(screen.getByRole('button', { name: /Dónde comentar/ }))
    expect(screen.getByText('Los puntos siguientes van con un plan de pago')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Ver planes' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Competidores/ }))
    expect(screen.queryByText('Los puntos siguientes van con un plan de pago')).toBeNull()
  })

  it('shows a progress bar while generating and reveals sections after the hold', async () => {
    api.generateGeoDigest.mockResolvedValue({ id: 'digest-1', status: 'running', running: true, step_progress: { step: 'technical' } })
    api.getGeoDigestRun.mockResolvedValue(doneRun)
    const onPlaybook = vi.fn()
    window.addEventListener(GEO_PLAYBOOK_REFRESH_EVENT, onPlaybook)
    wrap(<GeoGenerateActionablesPanel brandId="brand-1" holdMs={40} />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Generar accionables GEO' })).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Generar accionables GEO' }))
    await waitFor(() => expect(screen.getByRole('progressbar')).toBeTruthy())
    expect(screen.queryByRole('button', { name: /Base técnica/ })).toBeNull()
    await waitFor(() => expect(screen.getByRole('button', { name: /Base técnica/ })).toBeTruthy(), { timeout: 2000 })
    expect(screen.queryByRole('progressbar')).toBeNull()
    expect(api.generateGeoDigest).toHaveBeenCalled()
    expect(onPlaybook).toHaveBeenCalled()
    window.removeEventListener(GEO_PLAYBOOK_REFRESH_EVENT, onPlaybook)
  })

  it('describes the current generation step in plain language', async () => {
    api.generateGeoDigest.mockResolvedValue({
      id: 'digest-1',
      status: 'running',
      running: true,
      step_progress: { step: 'content:serp' },
    })
    api.getGeoDigestRun.mockReturnValue(new Promise(() => {}))
    wrap(<GeoGenerateActionablesPanel brandId="brand-1" holdMs={60000} />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Generar accionables GEO' })).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Generar accionables GEO' }))
    await waitFor(() => expect(screen.getByText(/Mirando qué aparece hoy en Google/)).toBeTruthy())
    expect(screen.queryByText(/content:serp/)).toBeNull()
    expect(screen.queryByText(/Generando… \(/)).toBeNull()
  })

  it('keeps the unconfirmed status on one line', () => {
    wrap(
      <TechnicalTable
        items={[
          {
            id: 'technical:bing',
            payload: {
              check_id: 'bing_webmaster',
              title: 'Bing Webmaster Tools (verificación)',
              status: 'warn',
              summary: 'Sin confirmar desde afuera',
            },
          },
        ]}
        t={(k) =>
          ({
            status_unconfirmed: 'Sin confirmar',
            colCheck: 'Check',
            colStatus: 'Estado',
            colDetail: 'Detalle',
            empty: 'Sin checks.',
          }[k] || k)
        }
        showActions={false}
        showScanColumn={false}
      />,
    )
    const pill = screen.getByText('Sin confirmar')
    expect(pill.className).toMatch(/whitespace-nowrap/)
    expect(pill.className).toMatch(/w-max/)
  })

  it('shows a single generic error if generation fails', async () => {
    api.generateGeoDigest.mockRejectedValue(new Error('ECONNRESET socket hang up'))
    wrap(<GeoGenerateActionablesPanel brandId="brand-1" holdMs={20} />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Generar accionables GEO' })).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Generar accionables GEO' }))
    await waitFor(() => expect(screen.getByText('Algo falló al armar las recomendaciones. Volvé a generar si hace falta.')).toBeTruthy())
    expect(screen.queryByText(/ECONNRESET/)).toBeNull()
  })
})

describe('GeoAccionables tabs', () => {
  it('shows the generate button before the brand list returns', () => {
    api.listBrands.mockReturnValue(new Promise(() => {}))
    wrap(<GeoAccionables />)
    expect(screen.getByRole('button', { name: 'Generar accionables GEO' })).toBeTruthy()
  })

  it('puts generate first and shows the digest panel by default', async () => {
    wrap(<GeoAccionables />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Generar accionables' })).toBeTruthy())
    const tabs = screen.getAllByRole('button').filter((el) =>
      ['Generar accionables', 'Accionables por fecha', 'Contenido'].includes(el.textContent),
    )
    expect(tabs.map((el) => el.textContent)).toEqual([
      'Generar accionables',
      'Accionables por fecha',
      'Contenido',
    ])
    expect(screen.queryByRole('button', { name: 'Análisis técnico' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Generar accionables GEO' })).toBeTruthy()
  })

  it('asks trial users to upgrade before generating articles', async () => {
    outletUser = { id: 'u-trial', email: 'trial@acme.com', plan: 'prueba', plan_stored: 'prueba' }
    wrap(<GeoAccionables />)
    fireEvent.click(await screen.findByRole('button', { name: 'Contenido' }))
    expect(await screen.findByText(/Esta función es de plan pago/i)).toBeTruthy()
    expect(screen.getByRole('link', { name: /Ir a Pagos/i })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /generar contenido/i })).toBeNull()
  })
})

describe('GeoPlaybookAccionablesPanel generate', () => {
  it('shows a disabled generate button until there is a digest', async () => {
    api.fetchGeoPlaybook.mockResolvedValue({ months: [], needs_generate: true, has_digest: false })
    wrap(<PlaybookPanel />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Generar accionables por fecha' })).toBeTruthy())
    expect(screen.getByRole('button', { name: 'Generar accionables por fecha' }).disabled).toBe(true)
    expect(screen.getByText(/Primero generá las oportunidades GEO/)).toBeTruthy()
    expect(api.generateGeoPlaybook).not.toHaveBeenCalled()
  })

  it('generates the dated plan from digest opportunities on click', async () => {
    api.fetchGeoPlaybook.mockResolvedValue({ months: [], needs_generate: true, has_digest: true, digest_run_id: 'digest-1' })
    api.generateGeoPlaybook.mockResolvedValue(playbookFixture)
    wrap(<PlaybookPanel />)
    const btn = await screen.findByRole('button', { name: 'Generar accionables por fecha' })
    expect(btn.disabled).toBe(false)
    fireEvent.click(btn)
    await waitFor(() => expect(api.generateGeoPlaybook).toHaveBeenCalledWith({ brandId: 'brand-1' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Volver a generar el plan por fechas' })).toBeTruthy())
    expect(screen.getByText(/Mes 1/)).toBeTruthy()
  })
})

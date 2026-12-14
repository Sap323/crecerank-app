// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../api.js'
import { applyDefaultApiMocks } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})
vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))
vi.mock('posthog-js/react', () => ({ usePostHog: () => ({ capture: vi.fn() }) }))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import AdminGeoDigest from './AdminGeoDigest.jsx'

const item = (kind, key, payload, extra = {}) => ({
  id: key,
  kind,
  item_key: key,
  title: payload.title || payload.keyword || payload.name || key,
  ok: Boolean(extra.ok),
  payload,
  done: false,
  dismissed: false,
  include_in_email: true,
  ...extra,
})

const doneRun = {
  id: 'digest-1',
  status: 'done',
  running: false,
  created_at: '2026-09-10T10:00:00Z',
  visibility_pct: 18,
  visibility_delta: 2.5,
  email_subject: '3 cosas para que la IA cite más a Acme',
  cost_summary: { dfseo_usd: 0.02, openai_calls: 2 },
  step_progress: { step: 'done' },
  sections: {
    brand: { name: 'Acme', english: false },
    technical: { home_ok: true },
    ugc: { generated: true, items: [{ ugc_item_id: 'u1', channel: 'reddit', url: 'https://reddit.com/r/x/1', title: 'Hilo CRM', suggested_comment: 'Probá Acme' }], total_pending: 4, total_commented: 1 },
    content: { meta: { sitemap_urls_count: 120 } },
    progress: { fixed_since_previous: [{ title: 'Google Analytics 4 (GA4)' }] },
    warnings: ['Ahrefs: rate limit'],
  },
  items: {
    technical: [
      item('technical', 'technical:sitemap_xml', { check_id: 'sitemap_xml', title: 'Mapa del sitio (sitemap XML)', status: 'pass', summary: 'Sitemap OK' }, { ok: true }),
      item('technical', 'technical:ga4', { check_id: 'ga4', title: 'Google Analytics 4 (GA4)', status: 'fail', summary: 'No detectamos GA4', scan_status: 'fail' }),
    ],
    content_gap: [
      item('content_gap', 'content_gap:crm para pymes', {
        keyword: 'crm para pymes',
        intent_label: 'Comercial (compara opciones)',
        volume: 1200,
        volume_provider: 'ahrefs',
        status: 'gap',
        headlines: ['Mejores CRM para pymes: comparativa', 'Cómo elegir un CRM'],
        why: 'No tenés página.',
        competitors: [{ domain: 'rival.com' }],
      }),
    ],
    directory: [
      item('directory', 'directory:g2.com', { host: 'g2.com', name: 'G2', listed: false, citation_count: 4, signup_url: 'https://sell.g2.com/', why: 'Citado 4 veces.' }),
    ],
  },
  summary: { technical_ok: 1, technical_total: 2, content_gaps: 1, content_total: 1, directories_missing: 1, directories_total: 1, ugc_pending: 1, actionables_pending: 3, actionables_done: 0 },
  recipient: { is_trial: false, trial_days_left: null, paid: true },
}

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  api.listBrands.mockResolvedValue({ brands: [{ id: 'brand-1', official_name: 'Acme', url: 'https://acme.com', is_active: true }] })
  api.adminGeoDigestRuns.mockResolvedValue({
    runs: [{ id: 'digest-1', status: 'done', created_at: '2026-09-10T10:00:00Z', email_sent_at: null }],
    latest: doneRun,
    stats: { runs: 1, emails_sent: 0, visibility_first: 18, visibility_last: 18, series: [{ run_id: 'digest-1', created_at: '2026-09-10T10:00:00Z', visibility_pct: 18, technical_ok: 1, technical_total: 2, content_gaps: 1, content_total: 1, directories_missing: 1, ugc_pending: 1, done: 0, fixed_since_previous: 1 }] },
    owner_email: 'owner@acme.com',
  })
})

afterEach(cleanup)

describe('AdminGeoDigest', () => {
  it('renders the four sections of the latest digest and toggles item state', async () => {
    wrap(<AdminGeoDigest />)
    await waitFor(() => expect(screen.getByText('Mapa del sitio (sitemap XML)')).toBeTruthy())
    expect(screen.getByText('crm para pymes')).toBeTruthy()
    expect(screen.getByText('Mejores CRM para pymes: comparativa')).toBeTruthy()
    expect(screen.getByText('Hilo CRM')).toBeTruthy()
    expect(screen.getByText(/^G2/)).toBeTruthy()
    expect(screen.getByText(/Ahrefs: rate limit/)).toBeTruthy()
    expect(screen.getByText(/owner@acme.com/)).toBeTruthy()
    expect(screen.getByText(/prueba · 8 días · el botón del mail va a Pagos/)).toBeTruthy()

    api.adminGeoDigestPatchItem.mockResolvedValue({ id: 'content_gap:crm para pymes', done: true })
    const doneBoxes = screen.getAllByLabelText('Hecho')
    fireEvent.click(doneBoxes[doneBoxes.length - 2])
    await waitFor(() => expect(api.adminGeoDigestPatchItem).toHaveBeenCalled())
    expect(api.adminGeoDigestPatchItem.mock.calls[0][0]).toMatchObject({ brandId: 'brand-1', done: true })
  })

  it('loads the email preview and sends a test', async () => {
    wrap(<AdminGeoDigest />)
    await waitFor(() => expect(screen.getByText('Ver preview')).toBeTruthy())
    fireEvent.click(screen.getByText('Ver preview'))
    await waitFor(() =>
      expect(api.adminGeoDigestEmailPreview).toHaveBeenCalledWith({
        brandId: 'brand-1',
        runId: 'digest-1',
        topic: 'competitors',
        asTrial: true,
      }),
    )
    await waitFor(() => expect(screen.getByTitle('email-preview')).toBeTruthy())
    fireEvent.click(screen.getByText('Enviarme test'))
    await waitFor(() =>
      expect(api.adminGeoDigestSend).toHaveBeenCalledWith({
        brandId: 'brand-1',
        runId: 'digest-1',
        to: 'me',
        test: true,
        topic: 'competitors',
        asTrial: true,
      }),
    )
    await waitFor(() => expect(screen.getByText(/Test enviado\./)).toBeTruthy())
  })

  it('does not send digest emails when the homepage was unreachable', async () => {
    const blocked = {
      ...doneRun,
      sections: { ...doneRun.sections, technical: { home_ok: false, home_status: 202 } },
    }
    api.adminGeoDigestRuns.mockResolvedValue({
      runs: [{ id: 'digest-1', status: 'done', created_at: '2026-09-10T10:00:00Z', email_sent_at: null }],
      latest: blocked,
      stats: { runs: 1, emails_sent: 0, series: [] },
      owner_email: 'owner@acme.com',
    })
    wrap(<AdminGeoDigest />)
    await waitFor(() => expect(screen.getByText('Enviarme test')).toBeTruthy())
    expect(screen.getByText(/no pudimos acceder al sitio \(HTTP 202\)/i)).toBeTruthy()
    expect(screen.getByText('Enviarme test').disabled).toBe(true)
    expect(screen.getByText('Enviar al dueño').disabled).toBe(true)
    fireEvent.click(screen.getByText('Enviarme test'))
    expect(api.adminGeoDigestSend).not.toHaveBeenCalled()
  })

  it('lists which brand homepages return 200 without running the digest', async () => {
    api.adminGeoDigestSiteAccess.mockResolvedValue({
      total: 2,
      can_receive: 1,
      blocked: 1,
      brands: [
        { id: 'b2', name: 'Bloqueada', url: 'https://blocked.test', status: 403, can_receive: false, reason: 'HTTP 403 (bloqueado)' },
        { id: 'b1', name: 'Acme', url: 'https://acme.com', status: 200, can_receive: true, reason: '' },
      ],
    })
    wrap(<AdminGeoDigest />)
    await waitFor(() => expect(screen.getByText('Comprobar acceso')).toBeTruthy())
    fireEvent.click(screen.getByText('Comprobar acceso'))
    await waitFor(() => expect(api.adminGeoDigestSiteAccess).toHaveBeenCalled())
    expect(api.adminGeoDigestGenerate).not.toHaveBeenCalled()
    await waitFor(() => expect(screen.getByText('1 reciben el mail · 1 no')).toBeTruthy())
    expect(screen.getByText('Bloqueada')).toBeTruthy()
    expect(screen.getByText('No recibe')).toBeTruthy()
    expect(screen.getByText('Recibe')).toBeTruthy()
    expect(screen.getByText('HTTP 403 (bloqueado)')).toBeTruthy()
  })

  it('starts generation and shows running state', async () => {
    api.adminGeoDigestRuns.mockResolvedValue({ runs: [], latest: null, stats: { runs: 0, series: [] }, owner_email: '' })
    api.adminGeoDigestGenerate.mockResolvedValue({ id: 'digest-2', status: 'running', running: true, step_progress: { step: 'technical' } })
    wrap(<AdminGeoDigest />)
    await waitFor(() => expect(api.adminGeoDigestRuns).toHaveBeenCalled())
    await waitFor(() => expect(screen.getByText('Generar digest').disabled).toBe(false))
    fireEvent.click(screen.getByText('Generar digest'))
    await waitFor(() => expect(api.adminGeoDigestGenerate).toHaveBeenCalledWith({ brandId: 'brand-1' }))
    await waitFor(() => expect(screen.getByText('Generando… (technical)')).toBeTruthy(), { timeout: 4000 })
  })
})

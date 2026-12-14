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

import { I18nProvider } from '../i18n/I18nContext.jsx'
import AdminActivity from './AdminActivity.jsx'

const adminUser = { id: 'user-1', email: 'owner@example.com', is_platform_admin: true }

const metricsFixture = {
  range: '30d',
  start: '2026-09-06',
  end: '2026-10-05',
  available: true,
  kpis: {
    new_users: 12,
    total_users: 80,
    active_users: 9,
    new_brands: 7,
    total_brands: 40,
    new_scans: 15,
    new_scans_auto: 4,
    total_scans: 100,
  },
  series: [{ date: '2026-10-05', new_users: 2, cum_users: 80, active_users: 1, new_brands: 1, cum_brands: 40, new_scans: 3, new_scans_auto: 1, cum_scans: 100 }],
  country: [{ country: 'UY', count: 4 }],
  new_users: Array.from({ length: 21 }, (_, index) => ({
    email: index === 0 ? 'ana@example.com' : `user${index}@example.com`,
    name: index === 0 ? 'Ana' : `User ${index}`,
    brand_url: index === 0 ? 'https://ana.example' : null,
    brand_name: index === 0 ? 'Ana Studio' : null,
    visibility_pct: index === 0 ? 42 : null,
    has_phone: index === 0,
    created_at: '2026-10-01T12:00:00Z',
    utm_source: index === 0 ? 'crecerank' : '',
    utm_medium: index === 0 ? 'web' : '',
    utm_campaign: '',
    referrer: '',
  })),
  ga4_sources: [{ source: 'facebook', medium: 'paid', sessions: 80, leads: 4 }],
  ga4_channels: [
    { channel: 'Paid Social', sessions: 80, leads: 4 },
    { channel: 'Paid Search', sessions: 40, leads: 0 },
  ],
  product: {
    registros: 12,
    scan_users: 5,
    retention: {
      week1_returned: 2,
      week1_eligible: 4,
      week2_returned: 1,
      week2_eligible: 3,
      rows: [{ week_start: '2026-09-28', week_end: '2026-10-04', size: 4, week1_returned: 2, week1_eligible: 4, week1_complete: false, week2_returned: 0, week2_eligible: 0, week2_complete: false }],
    },
  },
  polar: { revenue_cents: 7900, active_subscriptions: 3, paid_orders: 2, series: [{ date: '2026-10-05', revenue_cents: 7900 }] },
  ga4: { sessions: 100, leads: 10, cr: 0.1 },
  resend: { sent: 20, delivered: 18, opened: 9, clicked: 2, bounced: 1, open_rate: 0.5, templates: [{ template: 'Informe listo', sent: 20, opened: 9, open_rate: 0.5 }] },
  ahrefs: { target: 'crecerank.com', domain_rating: 21, org_keywords: 40, org_traffic: 80, updated_at: '2026-10-05T12:00:00Z', series: [{ date: '2026-10-05', domain_rating: 21, org_keywords: 40 }] },
  mailerlite: { name: 'Bienvenida', emails: [], subscribers: [] },
  posthog_events: [{ event: 'signup_completed', count: 11 }],
  sync: [{ source: 'ga4', status: 'ok', rows: 30, error: null, ran_at: '2026-10-05T12:00:00Z' }],
}

function wrap(path = '/admin/actividad') {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/" element={<Outlet context={{ user: adminUser }} />}>
            <Route path="*" element={<AdminActivity />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  api.adminBusinessMetrics.mockResolvedValue(metricsFixture)
  api.adminBusinessMetricsLive.mockResolvedValue({ configured: false })
})

afterEach(cleanup)

describe('admin business metrics tab', () => {
  it('shows business metrics for admins and can switch the range', async () => {
    wrap()
    fireEvent.click(screen.getByRole('tab', { name: 'Métricas' }))
    expect(await screen.findByText('Usuarios nuevos')).toBeTruthy()
    expect(screen.getAllByText('12').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Ana').length).toBeGreaterThan(0)
    expect(screen.queryByText('User 20')).toBeNull()
    expect(screen.getByText('Origen de cada registro')).toBeTruthy()
    expect(screen.getByText('Sitio web')).toBeTruthy()
    expect(screen.getByText('Meta Ads')).toBeTruthy()
    expect(screen.getByText('Google Ads')).toBeTruthy()
    expect(screen.queryByText('Cada registro')).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Resend' })).toBeNull()
    expect(screen.queryByRole('heading', { name: 'MailerLite' })).toBeNull()
    expect(screen.queryByText('Marketing')).toBeNull()
    expect(screen.queryByText('Sesiones')).toBeNull()
    expect(screen.queryByText('Suscripciones activas')).toBeNull()
    const zeroStep = screen.getByText('Abren checkout Polar').closest('li')
    expect(zeroStep.querySelector('.bg-crece-mint')).toBeNull()
    const paidStep = screen.getByText('Pago exitoso').closest('li')
    expect(paidStep.querySelector('.bg-crece-mint')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Siguiente' }))
    expect(screen.getByText('User 20')).toBeTruthy()
    expect(screen.queryByText('Ana')).toBeNull()
    expect(screen.getByText('UY')).toBeTruthy()
    const dayBar = screen.getAllByRole('button', { name: '5 oct: 2' })[0]
    fireEvent.mouseEnter(dayBar)
    expect(screen.getByRole('tooltip').textContent).toContain('5 oct')
    expect(screen.getByRole('tooltip').textContent).toContain('2')
    fireEvent.mouseLeave(dayBar)
    expect(screen.queryByRole('tooltip')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '7 días' }))
    await waitFor(() => expect(api.adminBusinessMetrics).toHaveBeenCalledWith({ range: '7d' }))
  })

  it('hides the tab content from non-admins by leaving the page', () => {
    render(
      <I18nProvider>
        <MemoryRouter initialEntries={['/admin/actividad']}>
          <Routes>
            <Route path="/" element={<Outlet context={{ user: { is_platform_admin: false } }} />}>
              <Route path="admin/actividad" element={<AdminActivity />} />
              <Route path="dashboard" element={<div>dashboard-home</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </I18nProvider>,
    )
    expect(screen.getByText('dashboard-home')).toBeTruthy()
    expect(screen.queryByRole('tab', { name: 'Métricas' })).toBeNull()
  })
})
// @vitest-environment jsdom
import React from 'react'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../api.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})

import AdminEmailStats from './AdminEmailStats.jsx'

const statsFixture = {
  days: 30,
  webhook_configured: false,
  totals: { sent: 10, delivered: 9, opened: 6, clicked: 3, bounced: 1, complained: 0, open_rate: 66.7, click_rate: 33.3, ctor: 50.0, bounce_rate: 10.0 },
  by_template: [
    { template: 'geo_digest', sent: 8, delivered: 8, opened: 6, clicked: 3, bounced: 0, complained: 0, open_rate: 75.0, click_rate: 37.5, ctor: 50.0, bounce_rate: 0 },
    { template: 'scan_ready_success', sent: 2, delivered: 1, opened: 0, clicked: 0, bounced: 1, complained: 0, open_rate: 0, click_rate: 0, ctor: null, bounce_rate: 50.0 },
    { template: 'no_brand_nudge_never_started', sent: 1, delivered: 1, opened: 1, clicked: 0, bounced: 0, complained: 0, open_rate: 100.0, click_rate: 0, ctor: 0, bounce_rate: 0 },
    { template: 'trial_winback_expired_d2', sent: 1, delivered: 1, opened: 0, clicked: 0, bounced: 0, complained: 0, open_rate: 0, click_rate: 0, ctor: null, bounce_rate: 0 },
  ],
  by_topic: [{ topic: 'technical', sent: 4, delivered: 4, opened: 4, clicked: 2, bounced: 0, complained: 0, open_rate: 100.0, click_rate: 50.0, ctor: 50.0, bounce_rate: 0 }],
  series: [],
  top_links: [{ link: 'https://app.crecerank.com/accionables-geo', label: 'Accionables GEO', clicks: 2 }],
  recent: [
    {
      id: 'd1',
      provider_id: 're_1',
      template: 'geo_digest',
      topic: 'technical',
      to_email: 'ana@acme.com',
      subject: 'Base técnica de Acme',
      is_test: false,
      last_event: 'clicked',
      sent_at: '2026-09-14T10:00:00Z',
      open_count: 2,
      click_count: 1,
      links: ['https://app.crecerank.com/accionables-geo'],
    },
  ],
  recent_total: 1,
  recent_offset: 0,
  recent_limit: 20,
  upcoming: [
    {
      send_on: '2026-09-22',
      send_at: '11:00',
      campaign: 'no_brand_nudge',
      template: 'no_brand_nudge_never_started',
      to_email: 'nueva@acme.com',
      name: 'Nueva',
      user_id: 'u-nueva',
      kind: 'never_started',
      subject: 'Falta pegar la URL de tu sitio web',
    },
  ],
  templates_available: ['geo_digest', 'no_brand_nudge_never_started', 'scan_ready_success', 'trial_winback_expired_d2'],
  last_event_counts: {},
}

const defaultStatsCall = {
  days: 30,
  template: '',
  includeTests: false,
  recentOffset: 0,
  recentLimit: 20,
}

describe('AdminEmailStats', () => {
  beforeEach(() => {
    api.adminEmailStats.mockResolvedValue(statsFixture)
    api.adminEmailStatsSync.mockResolvedValue({ checked: 3, updated: 1, errors: [] })
    api.adminUpcomingEmailPreview.mockResolvedValue({
      to_email: 'nueva@acme.com',
      name: 'Nueva',
      subject: 'Falta pegar la URL de tu sitio web',
      html: '<p>Hola, Nueva</p>',
      text: 'Hola, Nueva',
      template: 'no_brand_nudge_never_started',
    })
  })
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('shows KPIs, per-template and per-topic rates, and recent sends', async () => {
    render(<AdminEmailStats />)
    await waitFor(() => expect(screen.getByText('66.7%')).toBeTruthy())
    expect(api.adminEmailStats).toHaveBeenCalledWith(defaultStatsCall)
    expect(screen.getAllByText('Digest GEO').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Sin marca: nunca arrancó').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Prueba: 2 días vencida').length).toBeGreaterThan(0)
    expect(screen.queryByText('no_brand_nudge_never_started')).toBeNull()
    expect(screen.queryByText('trial_winback_expired_d2')).toBeNull()
    expect(screen.getAllByText('Base técnica').length).toBeGreaterThan(0)
    expect(screen.getAllByText('100.0%').length).toBeGreaterThan(0)
    expect(screen.getByText('ana@acme.com')).toBeTruthy()
    expect(screen.getByText('Clic')).toBeTruthy()
    expect(screen.getByText(/Webhook sin configurar/)).toBeTruthy()
    expect(screen.getByText('Accionables GEO')).toBeTruthy()
    expect(screen.getByText('https://app.crecerank.com/accionables-geo')).toBeTruthy()
    expect(screen.getByText('Próximos mails a enviar')).toBeTruthy()
    expect(screen.getByText('nueva@acme.com')).toBeTruthy()
    expect(screen.queryByText('Página 1 de')).toBeNull()
  })

  it('changes the period and syncs with Resend', async () => {
    render(<AdminEmailStats />)
    await waitFor(() => expect(api.adminEmailStats).toHaveBeenCalled())
    fireEvent.click(screen.getByText('7 días'))
    await waitFor(() =>
      expect(api.adminEmailStats).toHaveBeenLastCalledWith({ ...defaultStatsCall, days: 7 }),
    )
    fireEvent.click(screen.getByText('Sincronizar con Resend'))
    await waitFor(() => expect(api.adminEmailStatsSync).toHaveBeenCalledWith({ days: 7 }))
    await waitFor(() => expect(screen.getByText(/Consultados 3 mails en Resend; 1 actualizados/)).toBeTruthy())
  })

  it('paginates recent sends when there are more than 20', async () => {
    const page1 = {
      ...statsFixture,
      recent: Array.from({ length: 20 }, (_, i) => ({
        ...statsFixture.recent[0],
        id: `d${i}`,
        to_email: `u${i}@acme.com`,
      })),
      recent_total: 21,
      recent_offset: 0,
      recent_limit: 20,
    }
    const page2 = {
      ...page1,
      recent: [{ ...statsFixture.recent[0], id: 'd20', to_email: 'last@acme.com' }],
      recent_offset: 20,
    }
    api.adminEmailStats.mockImplementation(async ({ recentOffset = 0 } = {}) => (recentOffset >= 20 ? page2 : page1))
    render(<AdminEmailStats />)
    await waitFor(() => expect(screen.getByText('u0@acme.com')).toBeTruthy())
    expect(screen.getByText(/Página 1 de 2/)).toBeTruthy()
    expect(screen.queryByText('last@acme.com')).toBeNull()
    fireEvent.click(screen.getByText('Siguiente'))
    await waitFor(() => expect(screen.getByText('last@acme.com')).toBeTruthy())
    expect(api.adminEmailStats).toHaveBeenLastCalledWith({ ...defaultStatsCall, recentOffset: 20 })
    expect(screen.getByText(/Página 2 de 2/)).toBeTruthy()
  })

  it('opens a digest preview with the brand and topic', async () => {
    api.adminEmailStats.mockResolvedValue({
      ...statsFixture,
      upcoming: [
        {
          send_on: '2026-10-09',
          send_at: '10:00',
          campaign: 'geo_digest',
          template: 'geo_digest',
          topic: 'technical',
          to_email: 'ana@acme.com',
          name: 'Ana',
          brand_name: 'Acme',
          brand_id: 'b1',
          user_id: 'u1',
          subject: 'Base técnica de Acme',
        },
      ],
    })
    render(<AdminEmailStats />)
    const openDigest = await screen.findByRole('button', { name: 'Base técnica de Acme' })
    expect(screen.getByText('10:00')).toBeTruthy()
    expect(screen.getAllByText('Digest GEO').length).toBeGreaterThan(0)
    fireEvent.click(openDigest)
    await waitFor(() =>
      expect(api.adminUpcomingEmailPreview).toHaveBeenCalledWith({
        toEmail: 'ana@acme.com',
        template: 'geo_digest',
        sendOn: '2026-10-09',
        userId: 'u1',
        brandId: 'b1',
        topic: 'technical',
      }),
    )
  })

  it('opens an upcoming email preview without sending', async () => {
    render(<AdminEmailStats />)
    await waitFor(() => expect(screen.getByText('nueva@acme.com')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: /Falta pegar la URL/ }))
    await waitFor(() => expect(api.adminUpcomingEmailPreview).toHaveBeenCalled())
    expect(api.adminUpcomingEmailPreview).toHaveBeenCalledWith({
      toEmail: 'nueva@acme.com',
      template: 'no_brand_nudge_never_started',
      sendOn: '2026-09-22',
      userId: 'u-nueva',
    })
    expect(screen.getByRole('dialog', { name: /Preview del mail/ })).toBeTruthy()
    expect(screen.getByTitle('email-preview')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Cerrar' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('shows whether the founder email already has a Cal.com booking', async () => {
    api.adminEmailStats.mockResolvedValue({
      ...statsFixture,
      recent: [
        {
          ...statsFixture.recent[0],
          id: 'f1',
          template: 'founder_intro',
          topic: null,
          to_email: 'con@acme.com',
          subject: 'Agenda con Seba',
          cal_booked: true,
        },
        {
          ...statsFixture.recent[0],
          id: 'f2',
          template: 'founder_intro',
          topic: null,
          to_email: 'sin@acme.com',
          subject: 'Agenda sin cita',
          cal_booked: false,
        },
      ],
      recent_total: 2,
      upcoming: [
        {
          send_on: '2026-10-10',
          send_at: '15:00',
          campaign: 'founder_intro',
          template: 'founder_intro',
          to_email: 'proxima@acme.com',
          subject: 'Tengo mi agenda abierta',
          cal_booked: false,
        },
      ],
    })
    render(<AdminEmailStats />)
    expect(await screen.findByText('Con agenda en Cal.com')).toBeTruthy()
    expect(screen.getAllByText('Sin agenda en Cal.com').length).toBe(2)
  })
})

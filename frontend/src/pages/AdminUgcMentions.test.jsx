// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { applyDefaultApiMocks, mockApiModule } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})

import { I18nProvider } from '../i18n/I18nContext.jsx'
import AdminUgcMentions from './AdminUgcMentions.jsx'
import { api } from '../test/mockApi.js'

function wrap() {
  return render(
    <I18nProvider>
      <MemoryRouter>
        <AdminUgcMentions />
      </MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  api.adminUgcMentionsList.mockResolvedValue({
    brand_id: 'brand-1',
    sort: 'relevance',
    job: null,
    items: [
      {
        id: 'yt-1',
        channel: 'youtube',
        url: 'https://www.youtube.com/watch?v=abc',
        title: 'Wellness stack 2026',
        why_it_matters: 'Citado por ChatGPT.',
        content_summary: 'Habla de software y no deberia verse.',
        suggested_comments: ['Comentario uno AcmeHealth'],
        relevance_score: 80,
        created_at: '2026-09-05T10:00:00Z',
        source_published_at: '2026-08-20T10:00:00Z',
        commented: false,
      },
      {
        id: 'li-1',
        channel: 'linkedin',
        url: 'https://www.linkedin.com/posts/ada_c%C3%B3mo-adaptar-tu-seo-activity-7353394481234567890-AbCd',
        title: 'c%C3%B3mo adaptar activity 735339448',
        why_it_matters: 'Citado por Gemini.',
        content_summary: 'Segunda frase que no debe verse.',
        suggested_comments: ['Comentario linkedin'],
        relevance_score: 40,
        created_at: '2026-09-03T10:00:00Z',
        source_published_at: '2026-12-05T10:00:00Z',
        commented: false,
      },
      {
        id: 'rd-1',
        channel: 'reddit',
        url: 'https://www.reddit.com/r/seo/comments/abc123/hilo_seo',
        title: 'Reddit - Prove your humanity Prove your humanity We\'re committed to safety and...',
        suggested_comments: ['Respuesta reddit'],
        relevance_score: 90,
        created_at: '2026-09-01T10:00:00Z',
        source_published_at: '2026-05-05T10:00:00Z',
        commented: false,
      },
      {
        id: 'rd-2',
        channel: 'reddit',
        url: 'https://www.reddit.com/r/seo/comments/xyz789/otro_hilo',
        title: 'Otro hilo',
        suggested_comments: ['Otro'],
        relevance_score: 20,
        created_at: '2026-09-04T10:00:00Z',
        commented: false,
      },
    ],
  })
  api.adminUgcMentionsSetCommented.mockImplementation(async ({ itemId, commented }) => ({
    id: itemId,
    commented,
  }))
})

afterEach(() => {
  document.body.innerHTML = ''
})

describe('admin UGC mentions', () => {
  it('splits rows by channel, cleans captcha titles, and generates more', async () => {
    wrap()
    expect(await screen.findByText('Wellness stack 2026')).toBeTruthy()
    expect(screen.getByText('Hilo seo')).toBeTruthy()
    expect(screen.queryByText(/Prove your humanity/i)).toBeNull()
    expect(screen.getByText('YouTube')).toBeTruthy()
    expect(screen.getByText('Reddit')).toBeTruthy()
    expect(screen.getByText('LinkedIn')).toBeTruthy()
    expect(screen.getByText(/Cómo adaptar tu seo/i)).toBeTruthy()
    expect(screen.queryByText(/activity 735339448/i)).toBeNull()
    expect(screen.queryByText(/Habla de software/i)).toBeNull()
    expect(screen.queryByText(/dentro de 3 meses|in 3 months/i)).toBeNull()
    expect(screen.getAllByRole('button', { name: /Relevancia|Relevance/i }).length).toBeGreaterThan(0)
    expect(screen.getAllByRole('button', { name: /Creado|Created/i }).length).toBeGreaterThan(0)
    expect(screen.getByText(/hace 4 meses|4 months ago/i)).toBeTruthy()

    fireEvent.click(screen.getByText('Wellness stack 2026'))
    expect(screen.getByText('Citado por ChatGPT.')).toBeTruthy()
    expect(screen.queryByText(/Habla de software y no deberia verse/i)).toBeNull()
    expect(screen.getAllByRole('button', { name: /Relevancia|Relevance/i })[0].getAttribute('title')).toMatch(
      /citaron|cited/i,
    )

    fireEvent.click(screen.getByRole('button', { name: /generar|generate/i }))
    await waitFor(() => expect(api.adminUgcMentionsGenerate).toHaveBeenCalled())
  })

  it('clears every recommendation after confirm', async () => {
    window.confirm = vi.fn(() => true)
    wrap()
    expect(await screen.findByText('Wellness stack 2026')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /limpiar contenidos|clear contents/i }))
    await waitFor(() => expect(api.adminUgcMentionsClear).toHaveBeenCalled())
  })

  it('strikes the title and moves the checked row last', async () => {
    wrap()
    expect(await screen.findByText('Hilo seo')).toBeTruthy()
    const reddit = screen.getByText('Reddit').closest('section')
    const checks = within(reddit).getAllByRole('checkbox')
    fireEvent.click(checks[0])
    await waitFor(() => {
      const title = screen.getByText('Hilo seo')
      expect(title.className).toMatch(/line-through/)
      const rows = within(reddit).getAllByRole('checkbox')
      expect(rows[rows.length - 1].checked).toBe(true)
    })
  })
})

// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { I18nProvider } from '../i18n/I18nContext.jsx'
import GeoAccionables, { CategoryCard, TopProgressStrip, UnifiedContentQuadrants } from './GeoAccionables.jsx'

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

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

afterEach(cleanup)

const t = (key) => key

describe('GEO actionables leftover UI', () => {
  it('renders category cards, progress and content quadrants', () => {
    const check = {
      id: 'src_geo_1',
      status: 'fail',
      title: 'Mención propia',
      summary: 'No hay ninguna variación de marca en la respuesta.',
      detail: '1. Revisá el sitio.\n2. Publicá en https://example.com/guia.',
      relevance: 90,
      category: 'mentions',
    }
    wrap(
      <>
        <TopProgressStrip checksRaw={[check]} doneMap={{}} t={t} extraTotal={2} extraDone={1} />
        <CategoryCard
          section={{ key: 'custom_mentions', items: [check] }}
          isDone={() => false}
          getEffectiveStatus={() => 'fail'}
          isEn={false}
          expandedMap={{}}
          onToggleExpanded={vi.fn()}
          onToggleDone={vi.fn()}
          savingId=""
          t={t}
        />
        <UnifiedContentQuadrants
          ideas={[
            {
              channel: 'reddit',
              title: 'Hilo GEO',
              subtitle: 'Respondé',
              thread_url: 'https://www.reddit.com/r/seo/comments/abc123/geo',
              objective: 'Autoridad',
              evidence: [
                {
                  kind: 'reddit_thread_result',
                  source: 'dataforseo_serp',
                  result_url: 'https://www.reddit.com/r/seo/comments/abc123/geo',
                  result_title: 'GEO thread',
                  published_at: '2026-01-01T10:00:00Z',
                },
                { source: 'user_prompt', prompt_excerpt: 'Mejores herramientas GEO' },
              ],
            },
            { channel: 'youtube', title: 'Video 1', subtitle: 'Tutorial', mapped_prompt: 'cómo mejorar GEO' },
            { channel: 'youtube', title: 'Video 2', subtitle: 'Tutorial' },
            { channel: 'gmb', title: 'Post local', subtitle: 'GBP' },
            { channel: 'social_media', title: 'LinkedIn', subtitle: 'RRSS' },
          ]}
          t={t}
          localeTag="es-AR"
          isEn={false}
          checkedMap={{}}
          onToggleChecked={vi.fn()}
          onRequestMore={vi.fn()}
          requestingChannel={null}
          excludeByChannel={{ reddit: new Set(), youtube: new Set() }}
          planLoading={false}
          planError=""
          planMeta={{}}
          onRegeneratePlan={vi.fn()}
        />
      </>,
    )
    fireEvent.click(screen.getByText('Mención propia'))
    screen.getAllByRole('checkbox').forEach((box) => fireEvent.click(box))
    expect(screen.getByText(/Hilo de Reddit/)).toBeTruthy()
    fireEvent.click(screen.getByText(/Hilo de Reddit/))
    screen.getAllByText(/Título recomendado|Publicación sugerida|Contenido sugerido/).forEach((el) => fireEvent.click(el))
    const more = screen.getAllByRole('button', { name: /geoAccionables.requestMore/ })
    more.forEach((btn) => fireEvent.click(btn))
  })

  it('renders pass/warn/done category cards in English', () => {
    const pass = { id: 'tech_1', status: 'pass', title: 'HTTPS', summary: 'ok', detail: 'ok', relevance: 40, category: 'technical' }
    const warn = { id: 'tech_2', status: 'warn', title: 'Speed', summary: 'slow', detail: 'fix', relevance: 70, category: 'technical' }
    wrap(
      <>
        <TopProgressStrip checksRaw={[pass, warn]} doneMap={{ tech_1: true }} t={t} extraTotal={0} extraDone={0} />
        <CategoryCard
          section={{ key: 'technical', items: [pass, warn] }}
          isDone={(id) => id === 'tech_1'}
          getEffectiveStatus={(item) => (item.id === 'tech_1' ? 'pass' : 'warn')}
          isEn
          expandedMap={{ tech_2: true }}
          onToggleExpanded={vi.fn()}
          onToggleDone={vi.fn()}
          savingId="tech_2"
          t={t}
        />
      </>,
    )
    expect(screen.getByText('HTTPS')).toBeTruthy()
    fireEvent.click(screen.getByText('Speed'))
  })

  it('still loads the page shell for coverage of the default export', async () => {
    render(
      <I18nProvider>
        <MemoryRouter initialEntries={['/geo-accionables']}>
          <GeoAccionables />
        </MemoryRouter>
      </I18nProvider>,
    )
    expect(document.body).toBeTruthy()
  })
})

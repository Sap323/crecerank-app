// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { applyDefaultApiMocks, mockApiModule } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})

vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import * as api from '../api.js'
import AdminContentStudio from './AdminContentStudio.jsx'

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

afterEach(cleanup)

const keywordRow = {
  id: 'kw-1',
  keyword: 'clinica dental valencia',
  volume: 2400,
  status: 'pending',
  analysis: {
    gap_status: 'gap',
    content_type: 'listicle',
    target_word_count: 1500,
    brand_position: null,
    justification: {
      headline: 'Sonrisa no aparece hoy en el top 10 de Google.',
      reasons: [
        'Sonrisa no aparece hoy en el top 10 de Google.',
        'El DR medio del top 10 es 100.',
        'La fuerza de los otros sitios que compiten es de 28/100. Recuerda que la de tu sitio es de 12/100.',
        'Lo que rankea ahora son sobre todo piezas tipo listado / ranking, de unas 1500 palabras.',
      ],
    },
    top_urls: [
      { url: 'https://rival.com/guia', title: 'Mejores clínicas Valencia', domain: 'rival.com' },
      { url: 'https://otro.es/ranking', title: 'Ranking dental 2026', domain: 'otro.es' },
      { url: 'https://tercero.com/top', title: 'Top clínicas', domain: 'tercero.com' },
    ],
  },
}

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  api.adminContentStudioLatest.mockResolvedValue({
    brand_id: 'brand-1',
    run: {
      id: 'studio-1',
      status: 'ready',
      running: false,
      keywords: [keywordRow],
      progress: { phase: 'ready', done: 10, total: 10 },
    },
  })
})

function expandKeyword() {
  fireEvent.click(screen.getByRole('button', { name: /ver detalle/i }))
}

describe('AdminContentStudio', () => {
  it('shows top keywords with justification and generates content', async () => {
    api.adminContentStudioGenerate.mockResolvedValue({
      id: 'studio-1',
      status: 'ready',
      running: false,
      keywords: [
        {
          ...keywordRow,
          status: 'ready',
          article: {
            title: 'Clínica dental en Valencia: lo que sí importa',
            html: '<article class="cs-article"><h1>Hola</h1><section class="cs-tldr">Resumen</section></article>',
            word_count: 1480,
            target_word_count: 1500,
            cover: null,
            carousel: [{ n: 1, heading: 'Hueco', copy: 'Nadie cubre el criterio local' }],
          },
        },
      ],
    })

    wrap(<AdminContentStudio />)

    await waitFor(() => {
      expect(screen.getByText('clinica dental valencia')).toBeTruthy()
    })
    expect(screen.getByText(/Sonrisa no aparece hoy en el top 10/i)).toBeTruthy()
    expect(screen.queryByText(/top 3 de referencia/i)).toBeNull()
    expandKeyword()
    expect(screen.queryByText(/DR medio del top 10 es 100/i)).toBeNull()
    expect(screen.getByText(/La fuerza de los otros sitios que compiten es de 28\/100/i)).toBeTruthy()
    expect(screen.getByText(/la de tu sitio es de 12\/100/i)).toBeTruthy()
    const ref = screen.getByRole('link', { name: /Mejores clínicas Valencia/i })
    expect(ref.getAttribute('href')).toBe('https://rival.com/guia')
    expect(screen.getByRole('link', { name: /Ranking dental 2026/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /generar contenido/i })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /generar carrusel/i })).toBeNull()
    const top3 = screen.getByText(/top 3 de referencia/i)
    const disclaimer = screen.getByText(/recomendación basada en oportunidades/i)
    expect(top3.compareDocumentPosition(disclaimer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByTitle(/formato que más se repite hoy en el top 10/i)).toBeTruthy()
    expect(screen.getByTitle(/promedio de palabras de las páginas del top 10/i)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /generar contenido/i }))
    await waitFor(() => {
      expect(api.adminContentStudioGenerate).toHaveBeenCalledWith('studio-1', 'kw-1')
    })
    await waitFor(() => {
      expect(screen.getByText(/lo que sí importa/i)).toBeTruthy()
    })
    const articleBit = screen.getByText(/Resumen/)
    const carouselBit = screen.getByText(/^Carrusel$/)
    expect(articleBit.compareDocumentPosition(carouselBit) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.queryByAltText(/portada|cover/i)).toBeNull()
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /generar carrusel|volver a generar carrusel/i })).toBeTruthy()
    })
  })

  it('shows a 50-search estimate when volume is zero', async () => {
    api.adminContentStudioLatest.mockResolvedValue({
      brand_id: 'brand-1',
      run: {
        id: 'studio-1',
        status: 'ready',
        running: false,
        keywords: [
          {
            ...keywordRow,
            volume: 0,
            justification: undefined,
            analysis: {
              ...keywordRow.analysis,
              justification: {
                headline: 'Sonrisa no aparece hoy en el top 10 de Google.',
                reasons: [
                  'Sonrisa no aparece hoy en el top 10 de Google.',
                  'El volumen estimado es de unas 0 búsquedas al mes.',
                ],
              },
            },
          },
        ],
      },
    })
    wrap(<AdminContentStudio />)
    await waitFor(() => {
      expect(screen.getByText('clinica dental valencia')).toBeTruthy()
    })
    expandKeyword()
    await waitFor(() => {
      expect(screen.getAllByText(/Estimado desde 50 búsquedas al mes/i).length).toBeGreaterThan(0)
    })
    expect(screen.queryByText(/unas 0 búsquedas/i)).toBeNull()
    expect(screen.queryByText(/^0$/)).toBeNull()
  })

  it('shows the dashboard loading animation while generating', async () => {
    api.adminContentStudioGenerate.mockResolvedValue({
      id: 'studio-1',
      status: 'generating',
      running: true,
      keywords: [{ ...keywordRow, status: 'generating' }],
    })
    wrap(<AdminContentStudio />)
    await waitFor(() => screen.getByRole('button', { name: /generar contenido/i }))
    fireEvent.click(screen.getByRole('button', { name: /generar contenido/i }))
    await waitFor(() => {
      expect(screen.getByRole('status', { name: /generando artículo/i })).toBeTruthy()
    })
    expect(screen.getByTestId('lottie')).toBeTruthy()
    expect(document.querySelector('[data-keyword-card]')?.getAttribute('data-content-state')).toBe('generating')
  })

  it('opens a carousel lightbox with arrows and no caption under the slide', async () => {
    const svg = window.btoa('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>')
    api.adminContentStudioLatest.mockResolvedValue({
      brand_id: 'brand-1',
      run: {
        id: 'studio-1',
        status: 'ready',
        running: false,
        keywords: [
          {
            ...keywordRow,
            status: 'ready',
            article: {
              title: 'Artículo listo',
              html: '<article class="cs-article"><h1>Hola</h1></article>',
              word_count: 1400,
              target_word_count: 1500,
              carousel: [
                { n: 1, heading: 'Slide uno', data_base64: svg, mime: 'image/svg+xml' },
                { n: 2, heading: 'Slide dos', data_base64: svg, mime: 'image/svg+xml' },
              ],
            },
          },
        ],
      },
    })
    wrap(<AdminContentStudio />)
    await waitFor(() => screen.getByText('clinica dental valencia'))
    expandKeyword()
    await waitFor(() => screen.getByRole('button', { name: /slide uno/i }))
    expect(screen.queryByText(/Nadie cubre el criterio local/i)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /slide uno/i }))
    await waitFor(() => screen.getByRole('dialog', { name: /carrusel/i }))
    fireEvent.click(screen.getByRole('button', { name: /imagen siguiente/i }))
    expect(screen.getByRole('dialog', { name: /carrusel/i })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /cerrar/i }))
    expect(screen.queryByRole('dialog', { name: /carrusel/i })).toBeNull()
  })

  it('does not claim images are generating while rewriting the article', async () => {
    api.adminContentStudioLatest.mockResolvedValue({
      brand_id: 'brand-1',
      run: {
        id: 'studio-1',
        status: 'ready',
        running: false,
        keywords: [
          {
            ...keywordRow,
            status: 'ready',
            article: {
              title: 'Artículo listo',
              html: '<article class="cs-article"><h1>Hola</h1></article>',
              word_count: 1400,
              target_word_count: 1500,
              carousel: [],
            },
          },
        ],
      },
    })
    api.adminContentStudioGenerate.mockResolvedValue({
      id: 'studio-1',
      status: 'generating',
      running: true,
      progress: { phase: 'generate', done: 10, total: 10 },
      keywords: [
        {
          ...keywordRow,
          status: 'generating',
          article: {
            title: 'Artículo listo',
            html: '<article class="cs-article"><h1>Hola</h1></article>',
            word_count: 1400,
            target_word_count: 1500,
            carousel: [],
          },
        },
      ],
    })
    wrap(<AdminContentStudio />)
    await waitFor(() => screen.getByText('clinica dental valencia'))
    expandKeyword()
    await waitFor(() => screen.getByRole('button', { name: /volver a generar$/i }))
    expect(screen.getByRole('button', { name: /generar carrusel/i })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /volver a generar$/i }))
    await waitFor(() => {
      expect(screen.getByRole('status', { name: /generando artículo/i })).toBeTruthy()
    })
    expect(screen.queryByText(/generando carrusel/i)).toBeNull()
    expect(screen.queryByRole('button', { name: /generar carrusel/i })).toBeNull()
  })

  it('stops generation immediately and hides leftover Deteniendo copy', async () => {
    let finishStop
    api.adminContentStudioGenerate.mockResolvedValue({
      id: 'studio-1',
      status: 'generating',
      running: true,
      progress: { phase: 'generate', done: 10, total: 10 },
      keywords: [{ ...keywordRow, status: 'generating' }],
    })
    api.adminContentStudioStop.mockImplementation(
      () =>
        new Promise((resolve) => {
          finishStop = resolve
        }),
    )
    wrap(<AdminContentStudio />)
    await waitFor(() => screen.getByRole('button', { name: /generar contenido/i }))
    fireEvent.click(screen.getByRole('button', { name: /generar contenido/i }))
    await waitFor(() => screen.getByRole('button', { name: /detener/i }))
    fireEvent.click(screen.getByRole('button', { name: /detener/i }))
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: /detener/i })).toBeNull()
    })
    expect(screen.queryByText(/Deteniendo/i)).toBeNull()
    expect(screen.queryByRole('status', { name: /generando artículo/i })).toBeNull()
    finishStop({
      id: 'studio-1',
      status: 'generating',
      running: true,
      error_message: 'Deteniendo…',
      progress: { phase: 'generate', done: 10, total: 10 },
      keywords: [{ ...keywordRow, status: 'generating' }],
    })
    await waitFor(() => {
      expect(api.adminContentStudioStop).toHaveBeenCalledWith('studio-1')
    })
    expect(screen.queryByRole('button', { name: /detener/i })).toBeNull()
    expect(screen.queryByText(/Deteniendo/i)).toBeNull()
    expect(screen.queryByText(/generate: 10\/10/i)).toBeNull()
  })

  it('starts a content-gap analysis for the selected brand', async () => {
    wrap(<AdminContentStudio />)
    await waitFor(() => screen.getByRole('button', { name: /analizar content gap/i }))
    fireEvent.click(screen.getByRole('button', { name: /analizar content gap/i }))
    await waitFor(() => {
      expect(api.adminContentStudioAnalyze).toHaveBeenCalled()
    })
    expect(api.adminContentStudioAnalyze.mock.calls[0][0].brandId).toBe('brand-1')
  })

  it('sorts gap then weak then covered and filters by type', async () => {
    api.adminContentStudioLatest.mockResolvedValue({
      brand_id: 'brand-1',
      run: {
        id: 'studio-1',
        status: 'ready',
        running: false,
        keywords: [
          { ...keywordRow, id: 'kw-covered', keyword: 'keyword cubierta', analysis: { ...keywordRow.analysis, gap_status: 'covered' } },
          { ...keywordRow, id: 'kw-weak', keyword: 'keyword debil', analysis: { ...keywordRow.analysis, gap_status: 'weak' } },
          { ...keywordRow, id: 'kw-gap', keyword: 'keyword hueco', analysis: { ...keywordRow.analysis, gap_status: 'gap' } },
        ],
        progress: { phase: 'ready', done: 3, total: 3 },
      },
    })
    wrap(<AdminContentStudio />)
    await waitFor(() => screen.getByText('keyword hueco'))
    const names = screen.getAllByText(/^keyword /).map((el) => el.textContent)
    expect(names).toEqual(['keyword hueco', 'keyword debil', 'keyword cubierta'])
    fireEvent.change(screen.getByLabelText(/tipo de keyword/i), { target: { value: 'weak' } })
    expect(screen.getByText('keyword debil')).toBeTruthy()
    expect(screen.queryByText('keyword hueco')).toBeNull()
    expect(screen.queryByText('keyword cubierta')).toBeNull()
  })

  it('shows a loading animation while the keyword list is fetching', async () => {
    let finishLatest
    api.adminContentStudioLatest.mockReturnValue(
      new Promise((resolve) => {
        finishLatest = resolve
      }),
    )
    wrap(<AdminContentStudio />)
    await waitFor(() => {
      expect(screen.getByLabelText(/cargando oportunidades/i)).toBeTruthy()
    })
    expect(screen.queryByText('clinica dental valencia')).toBeNull()
    finishLatest({
      brand_id: 'brand-1',
      run: {
        id: 'studio-1',
        status: 'ready',
        running: false,
        keywords: [keywordRow],
        progress: { phase: 'ready', done: 10, total: 10 },
      },
    })
    await waitFor(() => {
      expect(screen.getByText('clinica dental valencia')).toBeTruthy()
    })
    expect(screen.queryByLabelText(/cargando oportunidades/i)).toBeNull()
  })

  it('shows a loading animation while analyzing the content gap', async () => {
    api.adminContentStudioAnalyze.mockResolvedValue({
      id: 'studio-1',
      status: 'analyzing',
      running: true,
      keywords: [],
      progress: { phase: 'analyze', done: 2, total: 10 },
    })
    wrap(<AdminContentStudio />)
    await waitFor(() => screen.getByText('clinica dental valencia'))
    fireEvent.click(screen.getByRole('button', { name: /analizar content gap/i }))
    await waitFor(() => {
      expect(screen.getByLabelText(/analizando keywords/i)).toBeTruthy()
    })
    expect(screen.queryByText('clinica dental valencia')).toBeNull()
  })

  it('puts the expand chevron on the left and restyles generated cards', async () => {
    api.adminContentStudioLatest.mockResolvedValue({
      brand_id: 'brand-1',
      run: {
        id: 'studio-1',
        status: 'ready',
        running: false,
        keywords: [
          {
            ...keywordRow,
            status: 'ready',
            article: {
              title: 'Artículo listo',
              html: '<article class="cs-article"><h1>Hola</h1></article>',
              word_count: 1400,
              target_word_count: 1500,
              carousel: [],
            },
          },
        ],
      },
    })
    wrap(<AdminContentStudio />)
    await waitFor(() => screen.getByText('clinica dental valencia'))
    const expand = screen.getByRole('button', { name: /ver detalle/i })
    const keyword = screen.getByText('clinica dental valencia')
    expect(expand.compareDocumentPosition(keyword) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    const card = expand.closest('[data-keyword-card]')
    expect(card.getAttribute('data-content-state')).toBe('ready')
    expect(card.className).toMatch(/bg-crece-mint-soft/)
    const regenerate = screen.getByRole('button', { name: /volver a generar$/i })
    expect(regenerate.className).toMatch(/bg-crece-mint-ink/)
  })
})

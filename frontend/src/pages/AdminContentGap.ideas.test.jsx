// @vitest-environment jsdom
import React from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})

import { I18nProvider } from '../i18n/I18nContext.jsx'
import { IdeasList } from './AdminContentGap.jsx'

describe('content-gap ideas cards', () => {
  it('prefixes the keyword, hides meta, flattens object outlines, and starts collapsed', () => {
    render(
      <I18nProvider>
        <IdeasList
          t={(k, vars) => {
            const map = {
              keywordLabel: `Keyword: ${vars?.kw || ''}`,
              clickToShow: 'Clic para ver',
              blog: 'Blog / artículo',
              video: 'Video',
              carousel: 'Carrusel',
              intent: 'Intención',
              hook: 'Hook',
              cta: 'CTA en pantalla',
              visual: 'Concepto visual',
              empty: 'empty',
            }
            return map[k] || k
          }}
          rows={[
            {
              id: 'kw-1',
              keyword: 'corporate wellness software',
              combined_volume: 1600,
              idea: {
                blog: {
                  intent: 'informational',
                  h1: 'Exploring Corporate Wellness Software 2023',
                  meta_description: 'Discover how corporate wellness software...',
                  h2_h3: [
                    {
                      h2: 'What is Corporate Wellness Software?',
                      h3: [{ title: 'Definition' }, { heading: 'Who it is for' }],
                    },
                  ],
                },
                video: { hook: 'Watch this first', timestamps: [{ t: '0:00', topic: 'Intro' }], on_screen_cta: 'Follow' },
                carousel: { slides: [{ copy: 'Slide 1' }], visual_concept: 'Simple diagram' },
              },
            },
          ]}
        />
      </I18nProvider>,
    )

    expect(screen.getByText('Keyword: corporate wellness software')).toBeTruthy()
    expect(screen.queryByText(/Meta description/i)).toBeNull()
    expect(screen.queryByText(/Discover how corporate wellness/i)).toBeNull()
    expect(screen.queryByText(/\[object Object\]/i)).toBeNull()
    expect(screen.getAllByText('Clic para ver').length).toBe(3)
    expect(document.querySelectorAll('details').length).toBe(3)

    fireEvent.click(screen.getByText('Blog / artículo'))
    const year = String(new Date().getFullYear())
    expect(screen.getByText(`Exploring Corporate Wellness Software ${year}`)).toBeTruthy()
    expect(screen.queryByText(/2023/)).toBeNull()
    expect(screen.getByText('What is Corporate Wellness Software? — Definition, Who it is for')).toBeTruthy()
  })
})

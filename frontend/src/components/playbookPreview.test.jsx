// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { applyDefaultApiMocks, mockApiModule, playbookFixture } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})

import { I18nProvider } from '../i18n/I18nContext.jsx'
import {
  PlaybookPreviewContentIntegrated,
  PlaybookPreviewGeoSections,
  PlaybookTestingFortnightTasks,
} from './GeoPlaybookPreviewSections.jsx'

const t = (key) => key
const fortnight = playbookFixture.months[0].fortnights[0]
const sections = fortnight.geo_sections

beforeEach(() => {
  applyDefaultApiMocks()
})

afterEach(cleanup)

describe('playbook preview sections', () => {
  it('renders geo checks, content ideas and fortnight tasks with toggles', () => {
    render(
      <I18nProvider>
        <MemoryRouter>
          <PlaybookTestingFortnightTasks
            fortnight={fortnight}
            doneMap={{}}
            t={t}
            isEn={false}
            readOnly={false}
            onToggleDone={vi.fn()}
          />
          <PlaybookPreviewGeoSections
            sections={sections}
            doneMap={{}}
            t={t}
            readOnly={false}
            onToggleDone={vi.fn()}
          />
          <PlaybookPreviewContentIntegrated
            content={{
              reddit: [
                {
                  playbook_task_id: 'reddit-1',
                  title: 'Responder en Reddit',
                  url: 'https://www.reddit.com/r/seo/comments/abc123/geo',
                  summary: 'Comentá con valor',
                },
              ],
              youtube: [{ playbook_task_id: 'yt-1', title: 'Video YouTube', summary: 'Publicá un video' }],
              extras: [{ id: 'extra-1', title: 'Nota extra' }],
            }}
            t={t}
            readOnly={false}
            onToggleDone={vi.fn()}
          />
        </MemoryRouter>
      </I18nProvider>,
    )
    expect(screen.getAllByRole('checkbox').length).toBeGreaterThan(0)
    fireEvent.click(screen.getAllByRole('checkbox')[0])
    for (const btn of screen.getAllByRole('button').slice(0, 8)) fireEvent.click(btn)
  })
})

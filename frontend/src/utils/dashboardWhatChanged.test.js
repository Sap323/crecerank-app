import assert from 'node:assert/strict'
import { beforeEach, describe, test, vi } from 'vitest'

vi.mock('../api', () => ({
  getPanel: vi.fn(),
  getSources: vi.fn(),
}))

vi.mock('../hooks/useSourcesPanel.js', () => ({
  sourcesListFromPayload: (payload) => payload?.sources || payload?.items || [],
}))

import { getPanel, getSources } from '../api'
import { buildWhatChangedReport, getPreviousScanPoint } from './dashboardWhatChanged.js'

const t = (key, vars = {}) => `${key}:${JSON.stringify(vars)}`

beforeEach(() => {
  vi.clearAllMocks()
})

describe('getPreviousScanPoint', () => {
  test('selects the latest valid completed scan before the current one', () => {
    const point = getPreviousScanPoint({
      currentScanId: 'current',
      scanStartedIso: '2026-08-10T12:00:00Z',
      visibilityHistory: [
        { scan_id: 'old', started_at: '2026-08-01T12:00:00Z', visibility_pct: 30 },
        { scan_id: 'previous', started_at: '2026-08-09T12:00:00Z', visibility_pct: 40 },
        { scan_id: 'future', started_at: '2026-08-11T12:00:00Z', visibility_pct: 60 },
        { scan_id: 'current', started_at: '2026-08-10T12:00:00Z', visibility_pct: 50 },
        { scan_id: 'invalid', started_at: 'not-a-date', visibility_pct: 70 },
        { scan_id: 'missing-score', started_at: '2026-08-09T18:00:00Z' },
      ],
    })
    assert.equal(point.scan_id, 'previous')
  })

  test('returns null for missing, invalid, or absent history', () => {
    assert.equal(getPreviousScanPoint({}), null)
    assert.equal(getPreviousScanPoint({ scanStartedIso: 'invalid' }), null)
    assert.equal(
      getPreviousScanPoint({ scanStartedIso: '2026-08-10T12:00:00Z', visibilityHistory: [] }),
      null,
    )
  })
})

describe('buildWhatChangedReport', () => {
  test('returns a clear first-analysis message without loading comparisons', async () => {
    const report = await buildWhatChangedReport({
      currentPanel: {
        scan_id: 'first',
        scan_started_at: '2026-08-10T12:00:00Z',
        visibility_history: [],
      },
      currentSourcesPayload: null,
      localeTag: 'es-ES',
      t,
    })

    assert.deepEqual(report, {
      hasPrevious: false,
      prevDateLabel: null,
      items: ['dashboard.whatChanged.noPrevious:{}'],
    })
    assert.equal(getPanel.mock.calls.length, 0)
  })

  test('reports all meaningful changes against the previous analysis', async () => {
    const previousPrompts = [
      { prompt_id: 'p1', prompt_text: 'Prompt estable' },
      { prompt_id: 'removed', prompt_text: 'Prompt retirado' },
    ]
    getPanel.mockResolvedValue({
      competitors: [{ is_own_brand: true, domain_rating: 40 }],
      results_by_prompt: previousPrompts,
      summary: { prompts_with_mention: 1, total_prompts: 2, avg_position: 8.4 },
    })
    getSources.mockResolvedValue({
      sources: [
        { url: 'https://old.example/a', mentions_brand: false },
        { url: 'https://old.example/a', mentions_brand: true },
      ],
    })

    const longPrompt = 'Cómo puede CreceRank mejorar la visibilidad de una marca en respuestas de inteligencia artificial'
    const currentPanel = {
      scan_id: 'current',
      scan_started_at: '2026-08-10T12:00:00Z',
      visibility_pct: 55.5,
      visibility_history: [
        { scan_id: 'previous', started_at: '2026-08-01T12:00:00Z', visibility_pct: 40 },
        { scan_id: 'current', started_at: '2026-08-10T12:00:00Z', visibility_pct: 55.5 },
      ],
      competitors: [{ is_own_brand: true, domain_rating: 45.5 }],
      results_by_prompt: [
        { prompt_id: 'p1', prompt_text: longPrompt, visibility_change_label: '+12.5' },
        { prompt_id: 'added', prompt_text: 'Nuevo prompt', visibility_change_label: '—' },
      ],
      summary: { prompts_with_mention: 2, total_prompts: 2, avg_position: 4.2 },
    }
    const currentSources = {
      sources: [
        { url: 'https://new.example/a', mentions_brand: true },
        { url: 'https://new.example/b', mentions_brand: true },
        { url: 'https://new.example/b', mentions_brand: false },
      ],
    }

    const report = await buildWhatChangedReport({
      currentPanel,
      currentSourcesPayload: currentSources,
      localeTag: 'en-US',
      t,
    })

    assert.equal(report.hasPrevious, true)
    assert.ok(report.prevDateLabel)
    const joined = report.items.join('\n')
    for (const key of [
      'visibility',
      'dr',
      'sources',
      'sourcesMentionBrand',
      'promptsAdded',
      'promptsRemoved',
      'promptVisibilityIntro',
      'promptVisibility',
      'promptMentions',
      'avgPosition',
    ]) {
      assert.match(joined, new RegExp(`dashboard\\.whatChanged\\.${key}`))
    }
    assert.match(joined, /15\.5/)
    assert.match(joined, /Cómo puede CreceRank/)
    assert.match(joined, /…/)
    assert.deepEqual(getPanel.mock.calls[0], ['previous'])
    assert.deepEqual(getSources.mock.calls[0], ['previous'])
  })

  test('limits verbose prompt movements and includes an overflow summary', async () => {
    const previous = Array.from({ length: 8 }, (_, i) => ({ prompt_id: `p${i}` }))
    getPanel.mockResolvedValue({ results_by_prompt: previous })
    getSources.mockResolvedValue({ sources: [] })
    const current = previous.map((row, i) => ({
      ...row,
      prompt_text: `Prompt ${i}`,
      visibility_change_label: i === 7 ? '-4' : '+2',
    }))

    const report = await buildWhatChangedReport({
      currentPanel: {
        scan_id: 'current',
        scan_started_at: '2026-08-10T12:00:00Z',
        visibility_history: [
          { scan_id: 'previous', started_at: '2026-08-01T12:00:00Z', visibility_pct: 20 },
        ],
        results_by_prompt: current,
      },
      currentSourcesPayload: { sources: [] },
      localeTag: 'es-ES',
      t,
    })

    assert.equal(report.items.filter((item) => item.startsWith('dashboard.whatChanged.promptVisibility:')).length, 6)
    assert.match(report.items.at(-1), /promptVisibilityMore.*"n":2/)
  })

  test('returns no-difference and load-error states', async () => {
    getPanel.mockResolvedValue({ results_by_prompt: [] })
    getSources.mockResolvedValue({ sources: [] })
    const currentPanel = {
      scan_id: 'current',
      scan_started_at: '2026-08-10T12:00:00Z',
      visibility_history: [
        { scan_id: 'previous', started_at: '2026-08-01T12:00:00Z', visibility_pct: null },
      ],
      results_by_prompt: [],
    }
    // A null score is excluded, so use a numeric history score and omit the current score.
    currentPanel.visibility_history[0].visibility_pct = 20
    const noDiff = await buildWhatChangedReport({
      currentPanel,
      currentSourcesPayload: { sources: [] },
      localeTag: 'es-ES',
      t,
    })
    assert.deepEqual(noDiff.items, ['dashboard.whatChanged.noDiff:{}'])

    getPanel.mockRejectedValueOnce(new Error('network'))
    const failed = await buildWhatChangedReport({
      currentPanel,
      currentSourcesPayload: { sources: [] },
      localeTag: 'es-ES',
      t,
    })
    assert.equal(failed.hasPrevious, true)
    assert.deepEqual(failed.items, ['dashboard.whatChanged.loadError:{}'])
  })
})

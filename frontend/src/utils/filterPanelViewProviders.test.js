import assert from 'node:assert/strict'
import { describe, test } from 'vitest'

import {
  byProviderFromVisiblePromptRows,
  filterPanelForViewProviders,
  panelMatchesViewCacheKey,
} from './filterPanelViewProviders.js'

const panel = {
  scan_id: 'scan-42',
  providers: ['chatgpt', 'gemini', 'claude'],
  visibility_pct: 50,
  visibility_pct_scan: 50,
  summary: {
    total_prompts: 4,
    prompts_with_mention: 2,
    avg_position: 7,
    by_provider: {
      chatgpt: { mentioned: 3, total: 4 },
      gemini: { mentioned: 1, total: 4 },
      claude: { mentioned: 0, total: 4 },
    },
  },
  results_by_prompt: [
    {
      prompt_id: 'p1',
      cells: {
        chatgpt: { mentioned_count: 1, total: 1, position: '#2' },
        gemini: { mentioned_count: 0, total: 1, position: '-' },
        claude: { mentioned_count: 0, total: 1, position: null },
      },
    },
    {
      prompt_id: 'p2',
      cells: {
        chatgpt: { mentioned_count: 2, total: 3, position: 4 },
        gemini: { mentioned_count: 1, total: 3, position: '8' },
        claude: { mentioned_count: 0, total: 0, position: 'bad' },
      },
    },
    null,
  ],
}

describe('filterPanelForViewProviders', () => {
  test('recomputes summary, prompt cells, visibility, and average position', () => {
    const filtered = filterPanelForViewProviders(panel, ['chatgpt', 'gemini'], panel.providers)

    assert.notEqual(filtered, panel)
    assert.deepEqual(filtered.providers, ['chatgpt', 'gemini'])
    assert.deepEqual(filtered.analysis_providers_active, ['chatgpt', 'gemini'])
    assert.equal(filtered.analysis_provider_active, null)
    assert.equal(filtered.visibility_pct, 50)
    assert.deepEqual(Object.keys(filtered.summary.by_provider), ['chatgpt', 'gemini'])
    assert.equal(filtered.summary.mentions_count, 4)
    assert.equal(filtered.summary.total_queries, 8)
    assert.equal(filtered.summary.prompts_with_mention, 2)
    assert.deepEqual(Object.keys(filtered.results_by_prompt[0].cells), ['chatgpt', 'gemini'])
    assert.equal(filtered.results_by_prompt[0].visibility_pct, 50)
    assert.equal(filtered.results_by_prompt[0].avg_position, 2)
    assert.equal(filtered.results_by_prompt[1].visibility_pct, 50)
    assert.equal(filtered.results_by_prompt[1].avg_position, 6)
    assert.equal(filtered.summary.avg_position, 4)
    assert.equal(filtered.results_by_prompt[2], null)
  })

  test('supports a single provider and absent provider rows', () => {
    const filtered = filterPanelForViewProviders(panel, ['claude'], panel.providers)
    assert.equal(filtered.analysis_provider_active, 'claude')
    assert.equal(filtered.visibility_pct, 0)
    assert.equal(filtered.results_by_prompt[0].visibility_pct, 0)
    assert.equal(filtered.results_by_prompt[0].avg_position, null)
    assert.equal(filtered.summary.avg_position, 7)

    const missing = filterPanelForViewProviders(
      { ...panel, summary: { ...panel.summary, by_provider: {} } },
      ['chatgpt'],
      panel.providers,
    )
    assert.equal(missing.summary.total_queries, 4)
    assert.equal(missing.summary.mentions_count, 3)
  })

  test('returns original payload for invalid or full-view selections', () => {
    assert.equal(filterPanelForViewProviders(null, ['chatgpt'], panel.providers), null)
    assert.equal(filterPanelForViewProviders(panel, [], panel.providers), panel)
    assert.equal(filterPanelForViewProviders(panel, panel.providers, panel.providers), panel)
    assert.equal(filterPanelForViewProviders(panel, ['not-in-scan'], panel.providers), panel)
  })
})

describe('panelMatchesViewCacheKey', () => {
  test('compares normalized provider selections', () => {
    assert.equal(panelMatchesViewCacheKey(null, []), false)
    assert.equal(panelMatchesViewCacheKey({}, []), true)
    assert.equal(panelMatchesViewCacheKey({}, ['chatgpt']), false)
    assert.equal(
      panelMatchesViewCacheKey(
        { analysis_providers_active: ['gemini', 'chatgpt'] },
        ['chatgpt', 'gemini'],
      ),
      true,
    )
    assert.equal(
      panelMatchesViewCacheKey({ analysis_providers_active: ['chatgpt'] }, ['gemini']),
      false,
    )
  })
})

describe('byProviderFromVisiblePromptRows', () => {
  test('sums visible cells and ignores deleted prompts', () => {
    const rows = [
      {
        prompt_id: 'active',
        cells: {
          chatgpt: { mentioned_count: 0, total: 2 },
          perplexity: { mentioned_count: 0, total: 2 },
        },
      },
      {
        prompt_id: 'deleted',
        deleted: true,
        cells: {
          chatgpt: { mentioned_count: 2, total: 2 },
          perplexity: { mentioned_count: 1, total: 2 },
        },
      },
    ]
    const byProvider = byProviderFromVisiblePromptRows(rows, ['chatgpt', 'perplexity'])
    assert.deepEqual(byProvider, {
      chatgpt: { mentioned: 0, total: 2 },
      perplexity: { mentioned: 0, total: 2 },
    })
  })
})

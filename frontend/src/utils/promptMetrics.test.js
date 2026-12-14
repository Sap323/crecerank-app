import { describe, expect, it } from 'vitest'

import {
  computePromptAggregateStats,
  computeProviderRunStats,
  formatAvgPosDisplay,
  formatPctDisplay,
  sortedProviderEntries,
} from './promptMetrics.js'

describe('prompt metrics', () => {
  it('sorts known providers for the product UI and leaves unknown providers last', () => {
    const entries = sortedProviderEntries({
      custom: [],
      perplexity: [],
      chatgpt: [],
      gemini: [],
    })

    expect(entries.map(([provider]) => provider)).toEqual([
      'chatgpt',
      'gemini',
      'perplexity',
      'custom',
    ])
  })

  it('only counts mentions backed by an actual response', () => {
    const stats = computeProviderRunStats([
      { response_text: 'CreceRank is recommended', brand_mentioned: true, position: '2' },
      { response_text: '  ', brand_mentioned: true, position: 1 },
      { response_text: 'A competitor is recommended', brand_mentioned: false, position: 3 },
      { response_text: 'CreceRank appears', brand_mentioned: true, position: 'invalid' },
    ])

    expect(stats).toEqual({ mentioned: 2, total: 4, pct: 50, avgPos: 2 })
  })

  it('aggregates multiple providers and handles an empty scan', () => {
    expect(
      computePromptAggregateStats({
        chatgpt: [{ response_text: 'Mention', brand_mentioned: true, position: 1 }],
        gemini: [
          { response_text: 'No mention', brand_mentioned: false },
          { response_text: 'Mention', brand_mentioned: true, position: 3 },
        ],
        perplexity: null,
      }),
    ).toEqual({ totalRuns: 3, mentionedRuns: 2, pct: 67, avgPos: 2 })
    expect(computePromptAggregateStats()).toEqual({
      totalRuns: 0,
      mentionedRuns: 0,
      pct: null,
      avgPos: null,
    })
  })

  it('formats percentages and average positions for dashboard display', () => {
    expect(formatPctDisplay(62.6)).toBe('63%')
    expect(formatPctDisplay(null)).toBe('—')
    expect(formatPctDisplay(Number.NaN)).toBe('—')
    expect(formatAvgPosDisplay(2)).toBe('#2')
    expect(formatAvgPosDisplay(2.26)).toBe('#2.3')
    expect(formatAvgPosDisplay(null)).toBe('—')
  })
})

// @vitest-environment jsdom
import React from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'

vi.mock('../api', () => ({
  providerLabels: { chatgpt: 'ChatGPT', gemini: 'Gemini' },
}))
vi.mock('../i18n/I18nContext.jsx', () => ({
  useI18n: () => ({
    localeTag: 'en-US',
    t: (key, values) => values ? `${key}:${values.n ?? ''}:${values.total ?? ''}` : key,
  }),
}))
vi.mock('../utils/promptTable.js', () => ({ PREVIEW_LEN_TABLE: 120 }))
vi.mock('../utils/llmMarkdownParse.js', () => ({
  prepareLlmMarkdownForDisplay: (text) => text,
  llmResponsePreviewHtml: (text) => `<strong>${text}</strong>`,
}))
vi.mock('../utils/promptMetrics.js', () => ({
  sortedProviderEntries: (value) => Object.entries(value || {}),
}))
vi.mock('../utils/chatgptAds.js', () => ({
  chatgptAdsWereShown: (extracts) => extracts?.ads === true,
}))
vi.mock('./LlmProviderIcon.jsx', () => ({
  LlmProviderIcon: ({ provider }) => <span>{provider}-icon</span>,
}))
vi.mock('./FaviconWithFallbacks.jsx', () => ({
  default: ({ hostOrUrl }) => <span data-testid="brand-favicon">{hostOrUrl}</span>,
}))

import { PromptRunsTable } from './PromptRunsTable.jsx'

afterEach(cleanup)

const chatYes = {
  run_index: 1,
  response_text: 'Acme is recommended',
  brand_mentioned: true,
  position: 2,
  cloro_extracts: { ads: true },
}
const chatNo = {
  run_index: 2,
  response_text: 'Another answer',
  brand_mentioned: false,
  position: 8,
}
const gemini = {
  run_index: 1,
  response_text: 'Gemini answer',
  brand_mentioned: false,
  position: 4,
}

describe('PromptRunsTable', () => {
  it('renders the empty state when all responses are blank', () => {
    render(<PromptRunsTable byProvider={{ chatgpt: [{ response_text: ' ' }] }} />)
    expect(screen.getByText('prompts.detail.runsEmpty')).toBeTruthy()
  })

  it('filters providers and mentions, and opens rows by click and keyboard', () => {
    const onOpenRun = vi.fn()
    render(
      <PromptRunsTable
        byProvider={{ chatgpt: [chatYes, chatNo], gemini: [gemini] }}
        brandDomain="acme.test"
        scanStartedAt={new Date().toISOString()}
        onOpenRun={onOpenRun}
      />,
    )

    expect(screen.getByTestId('brand-favicon').textContent).toBe('acme.test')
    expect(screen.getByLabelText('prompts.detail.runsAdsYes')).toBeTruthy()
    const selects = screen.getAllByRole('combobox')
    fireEvent.change(selects[0], { target: { value: 'gemini' } })
    expect(screen.getAllByRole('button').filter((node) => node.tagName === 'TR')).toHaveLength(1)
    expect(screen.getByText('Gemini answer')).toBeTruthy()

    fireEvent.change(selects[0], { target: { value: 'all' } })
    fireEvent.change(selects[1], { target: { value: 'yes' } })
    const row = screen.getAllByRole('button').find((node) => node.tagName === 'TR')
    fireEvent.click(row)
    fireEvent.keyDown(row, { key: 'Enter' })
    fireEvent.keyDown(row, { key: ' ' })
    expect(onOpenRun).toHaveBeenCalledTimes(3)
    expect(onOpenRun).toHaveBeenLastCalledWith('chatgpt', chatYes)
  })

  it('sorts positions and reports an empty filtered result', () => {
    render(
      <PromptRunsTable
        byProvider={{ chatgpt: [chatYes, chatNo], gemini: [gemini] }}
        onOpenRun={() => {}}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: /prompts\.detail\.runsColPosition/ }))
    let rows = screen.getAllByRole('button').filter((node) => node.tagName === 'TR')
    expect(within(rows[0]).getByText('8')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /prompts\.detail\.runsColPosition/ }))
    rows = screen.getAllByRole('button').filter((node) => node.tagName === 'TR')
    expect(within(rows[0]).getByText('2')).toBeTruthy()

    fireEvent.change(screen.getAllByRole('combobox')[0], { target: { value: 'gemini' } })
    fireEvent.change(screen.getAllByRole('combobox')[1], { target: { value: 'yes' } })
    expect(screen.getByText('prompts.detail.runsFilterEmpty')).toBeTruthy()
  })
})

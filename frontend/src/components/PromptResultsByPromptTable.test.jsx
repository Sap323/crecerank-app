// @vitest-environment jsdom
import React from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api', () => ({
  providerLabels: { chatgpt: 'ChatGPT' },
}))
vi.mock('../i18n/I18nContext.jsx', () => ({
  useI18n: () => ({
    localeTag: 'en-US',
    t: (key, values) => values ? `${key}:${JSON.stringify(values)}` : key,
  }),
}))
vi.mock('./GeoTooltip.jsx', () => ({
  GeoTooltip: ({ label, children, triggerContent }) => (
    <span aria-label={label}>{triggerContent}{children}</span>
  ),
  GeoTooltipTitle: ({ children }) => <strong>{children}</strong>,
}))

import { PromptResultsByPromptTable } from './PromptResultsByPromptTable.jsx'

afterEach(cleanup)

const results = [
  {
    prompt_id: 'low id',
    prompt_text: 'Low visibility prompt',
    visibility_pct: 20,
    visibility_change_label: '-10%',
    visibility_change_pct: -10,
    cells: { chatgpt: { mentioned_count: 0, total: 2, position: 5 } },
  },
  {
    prompt_id: 'high',
    prompt_text: 'High visibility prompt',
    visibility_pct: 90,
    visibility_change_label: '+12%',
    visibility_change_pct: 12,
    cells: { chatgpt: { mentioned_count: 2, total: 2, position: 1 } },
  },
  {
    prompt_id: 'pending',
    prompt_text: 'Pending prompt',
    _appending: true,
    cells: {},
  },
]

function renderTable(props = {}) {
  return render(
    <MemoryRouter>
      <PromptResultsByPromptTable
        results_by_prompt={results}
        providers={['chatgpt']}
        scanId="scan/1"
        selectionEnabled
        selectedPromptIds={['high']}
        {...props}
      />
    </MemoryRouter>,
  )
}

describe('PromptResultsByPromptTable', () => {
  it('sorts visibility, preserves encoded detail links and exposes loading rows', () => {
    renderTable()

    const sort = screen.getByRole('button', { name: 'prompts.table.visibilitySortTitle' })
    expect(sort.closest('th').getAttribute('aria-sort')).toBe('none')
    fireEvent.click(sort)

    const rows = screen.getAllByRole('row').slice(1)
    expect(within(rows[0]).getByText('High visibility prompt')).toBeTruthy()
    expect(within(rows[1]).getByText('Low visibility prompt')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Low visibility prompt' }).getAttribute('href'))
      .toBe('/prompts/p/low%20id?scan_id=scan%2F1')
    expect(screen.getByLabelText('prompts.table.rowAppendingAria').getAttribute('aria-busy')).toBe('true')
  })

  it('handles row and select-all interactions while excluding appending rows', () => {
    const onTogglePromptSelected = vi.fn()
    const onToggleSelectAll = vi.fn()
    renderTable({ onTogglePromptSelected, onToggleSelectAll })

    const rowChecks = screen.getAllByLabelText('prompts.table.selectRowAria')
    expect(rowChecks).toHaveLength(2)
    expect(rowChecks[1].checked).toBe(true)
    fireEvent.click(rowChecks[0])
    expect(onTogglePromptSelected).toHaveBeenCalledWith('low id')

    fireEvent.click(screen.getByLabelText('prompts.table.selectAllAria'))
    expect(onToggleSelectAll).toHaveBeenCalledWith(['low id', 'high'], true)
  })

  it('renders visibility deltas and deleted-state restrictions', () => {
    renderTable({
      showVisibilityChange: true,
      results_by_prompt: [{ ...results[0], deleted: true }],
    })

    expect(screen.getByText('-10%').className).toContain('text-red')
    expect(screen.getByText('prompts.table.deletedBadge')).toBeTruthy()
    expect(screen.queryByLabelText('prompts.table.selectRowAria')).toBeNull()
  })
})

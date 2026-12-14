// @vitest-environment jsdom
import React from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'

vi.mock('../i18n/I18nContext.jsx', () => ({
  useI18n: () => ({
    t: (key, values) => values?.brand ? `${key}:${values.brand}` : key,
  }),
}))
vi.mock('./FaviconWithFallbacks.jsx', () => ({
  default: ({ hostOrUrl, fallback }) => (
    <span data-testid={`favicon-${hostOrUrl || 'none'}`}>{hostOrUrl ? 'icon' : fallback}</span>
  ),
}))
vi.mock('./GeoTooltip.jsx', () => ({
  GeoTooltip: ({ label, children }) => <span aria-label={label}>{children}</span>,
  GeoTooltipTitle: ({ children }) => <strong>{children}</strong>,
}))

import CompetitorsTable from './CompetitorsTable.jsx'

afterEach(cleanup)

const rows = [
  {
    key: 'own',
    rank: 1,
    name: 'Acme',
    domain: 'acme.test',
    is_own_brand: true,
    visibility_pct: 80,
    domain_rating: 72.25,
    avg_position: 1.4,
  },
  {
    key: 'other',
    rank: 2,
    name: 'Rival',
    domain: '',
    visibility_pct: null,
    domain_rating: 'bad',
    avg_position: null,
  },
]

describe('CompetitorsTable', () => {
  it('renders competitor metrics, fallbacks and toggles visibility sorting', () => {
    const onToggleSort = vi.fn()
    render(
      <CompetitorsTable
        rows={rows}
        sortBy="visibility"
        sortDesc
        onToggleSort={onToggleSort}
        brandDisplayName="Acme"
      />,
    )

    const bodyRows = screen.getAllByRole('row').slice(1)
    expect(within(bodyRows[0]).getByText('72.3')).toBeTruthy()
    expect(within(bodyRows[0]).getByText('80%')).toBeTruthy()
    expect(within(bodyRows[0]).getByText('#1.4')).toBeTruthy()
    expect(within(bodyRows[1]).getAllByText('—')).toHaveLength(3)
    expect(bodyRows[0].className).toContain('bg-crece-mint-soft')

    fireEvent.click(screen.getByRole('button', { name: /competidores\.table\.visibility/ }))
    expect(onToggleSort).toHaveBeenCalledWith('visibility')
  })

  it('limits compact previews and pads missing rows', () => {
    const { container } = render(
      <CompetitorsTable
        rows={rows}
        sortBy="visibility"
        sortDesc={false}
        onToggleSort={() => {}}
        compact
        previewRowCount={3}
      />,
    )

    expect(screen.getByText('Acme')).toBeTruthy()
    expect(screen.getByText('Rival')).toBeTruthy()
    expect(container.querySelectorAll('tbody tr')).toHaveLength(3)
    expect(container.querySelectorAll('tbody tr[aria-hidden="true"]')).toHaveLength(1)
  })
})

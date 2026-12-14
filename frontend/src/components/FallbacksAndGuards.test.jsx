// @vitest-environment jsdom
import React from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'

const native = vi.hoisted(() => ({ ios: false }))

vi.mock('../utils/nativeApp.js', () => ({
  isIosApp: () => native.ios,
  isAppleIapApp: () => false,
}))
vi.mock('./BrandLogo.jsx', () => ({
  default: () => <div data-testid="brand-logo" />,
}))
vi.mock('lottie-react', () => ({
  default: (props) => <div data-testid="lottie" data-loop={String(props.loop)} />,
}))
vi.mock('./LoadingQuipRotator.jsx', () => ({
  default: ({ intervalMs }) => <div data-testid="quips">{intervalMs}</div>,
}))
vi.mock('../i18n/I18nContext.jsx', () => ({
  useI18n: () => ({ t: (key) => key }),
}))

import ErrorFallback from './ErrorFallback.jsx'
import NativePagosGuard from './NativePagosGuard.jsx'
import PageLoadingSplash from './PageLoadingSplash.jsx'

afterEach(() => {
  cleanup()
  native.ios = false
})

function Location() {
  return <span data-testid="location">{useLocation().pathname}</span>
}

describe('fallbacks and payment guard', () => {
  it('shows an error and invokes reload', () => {
    const onReload = vi.fn()
    render(<ErrorFallback error={new Error('network exploded')} onReload={onReload} />)

    expect(screen.getByText('network exploded')).toBeTruthy()
    expect(screen.getByTestId('brand-logo')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'errorBoundary.reload' }))
    expect(onReload).toHaveBeenCalledOnce()
  })

  it('renders rotating and fixed loading variants accessibly', () => {
    const { rerender } = render(
      <PageLoadingSplash ariaLabel="Loading report" title="Building report" quipIntervalMs={900} />,
    )
    expect(screen.getByLabelText('Loading report').getAttribute('aria-busy')).toBe('true')
    expect(screen.getByTestId('quips').textContent).toBe('900')

    rerender(
      <PageLoadingSplash
        ariaLabel="Loading report"
        title="Building report"
        subtitle="Almost there"
        showRotatingQuips={false}
      />,
    )
    expect(screen.queryByTestId('quips')).toBeNull()
    expect(screen.getByText('Almost there')).toBeTruthy()
  })

  it('allows web children and redirects iOS users away from payments', () => {
    const view = render(
      <MemoryRouter initialEntries={['/pagos']}>
        <NativePagosGuard><span>Billing content</span></NativePagosGuard>
        <Location />
      </MemoryRouter>,
    )
    expect(screen.getByText('Billing content')).toBeTruthy()
    expect(screen.getByTestId('location').textContent).toBe('/pagos')

    native.ios = true
    view.rerender(
      <MemoryRouter initialEntries={['/pagos']}>
        <NativePagosGuard><span>Billing content</span></NativePagosGuard>
        <Location />
      </MemoryRouter>,
    )
    expect(screen.queryByText('Billing content')).toBeNull()
    expect(screen.getByTestId('location').textContent).toBe('/perfil')
  })
})

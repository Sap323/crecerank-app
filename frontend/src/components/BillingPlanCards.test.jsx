// @vitest-environment jsdom
import React from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { I18nProvider } from '../i18n/I18nContext.jsx'
import BillingPlanCards, {
  PLAN_SPECS,
  currencyForTimeZone,
  monthlyHeadlineAmount,
} from './BillingPlanCards.jsx'

function wrap(ui) {
  return render(<I18nProvider>{ui}</I18nProvider>)
}

function cardText(name) {
  return screen.getByText(name).closest('[class*="rounded-2xl"]').textContent
}

afterEach(cleanup)

describe('billing currency and annual monthly price', () => {
  it('uses euros only for Spain time zones', () => {
    expect(currencyForTimeZone('Europe/Madrid')).toBe('eur')
    expect(currencyForTimeZone('Atlantic/Canary')).toBe('eur')
    expect(currencyForTimeZone('Africa/Ceuta')).toBe('eur')
    expect(currencyForTimeZone('America/Montevideo')).toBe('usd')
    expect(currencyForTimeZone('America/Argentina/Buenos_Aires')).toBe('usd')
    expect(currencyForTimeZone('')).toBe('usd')
  })

  it('shows the annual plan as a rounded monthly equivalent', () => {
    expect(monthlyHeadlineAmount(PLAN_SPECS.profesional.prices, 'usd', 'year')).toBe(67)
    expect(monthlyHeadlineAmount(PLAN_SPECS.profesional.prices, 'usd', 'month')).toBe(89)
    expect(monthlyHeadlineAmount(PLAN_SPECS.inicial.prices, 'usd', 'year')).toBe(37)
    expect(monthlyHeadlineAmount(PLAN_SPECS.agencia.prices, 'usd', 'year')).toBe(224)
    expect(monthlyHeadlineAmount(PLAN_SPECS.profesional.prices, 'eur', 'year')).toBe(59)
    expect(monthlyHeadlineAmount(PLAN_SPECS.profesional.prices, 'eur', 'month')).toBe(78)
  })

  it('keeps the currency switch and shows the annual monthly price', () => {
    wrap(<BillingPlanCards currency="usd" onSelectPlan={() => {}} />)
    expect(screen.getByRole('button', { name: 'USD' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'EUR' })).toBeTruthy()
    expect(cardText('Profesional')).toMatch(/67/)
    expect(cardText('Profesional')).toMatch(/801/)
    expect(cardText('Profesional')).not.toMatch(/\b89\b/)

    fireEvent.click(screen.getByRole('button', { name: 'EUR' }))
    expect(cardText('Profesional')).toMatch(/59/)
    expect(cardText('Profesional')).toMatch(/702/)

    fireEvent.click(screen.getByRole('button', { name: 'USD' }))
    fireEvent.click(screen.getByRole('button', { name: 'Mensual' }))
    expect(cardText('Profesional')).toMatch(/89/)
    expect(cardText('Profesional')).not.toMatch(/801/)
  })

  it('shows the amount the App Store charges as the main price', () => {
    const offers = {
      'profesional:year': { displayPrice: '$799.99', price: '799.99', currency: 'USD' },
      'profesional:month': { displayPrice: '$89.99', price: '89.99', currency: 'USD' },
    }
    wrap(<BillingPlanCards appleMode appleOffers={offers} onSelectPlan={() => {}} />)

    const yearly = cardText('Profesional')
    expect(yearly).toContain('$799.99/año')
    expect(yearly).toContain('Suscripción anual. Se renueva cada año.')
    expect(yearly).toMatch(/Equivale a .*66[.,]67.* al mes/)
    expect(yearly).not.toMatch(/3 meses/)
    expect(screen.queryByRole('button', { name: 'USD' })).toBeNull()
    expect(screen.queryByText('3 meses gratis')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Mensual' }))
    const monthly = cardText('Profesional')
    expect(monthly).toContain('$89.99/mes')
    expect(monthly).toContain('Suscripción mensual. Se renueva cada mes.')
    expect(monthly).not.toMatch(/Equivale/)
  })

  it('blocks the purchase button while the App Store has no product for a plan', () => {
    wrap(
      <BillingPlanCards
        appleMode
        appleOffers={{ 'profesional:year': { displayPrice: '$799.99', price: '799.99', currency: 'USD' } }}
        onSelectPlan={() => {}}
      />,
    )
    const buttons = screen.getAllByRole('button', { name: 'Suscribirme' })
    expect(buttons.map((button) => button.disabled)).toEqual([true, false, true])
    expect(cardText('Inicial')).toContain('Precio en App Store')
    expect(cardText('Inicial')).not.toContain('/año')
  })

  it('renders euros when the viewer is in Spain', () => {
    wrap(<BillingPlanCards currency="eur" onSelectPlan={() => {}} />)
    expect(cardText('Profesional')).toMatch(/59/)
    expect(cardText('Profesional')).toMatch(/702/)
    expect(cardText('Profesional')).not.toMatch(/\b78\b/)
  })
})

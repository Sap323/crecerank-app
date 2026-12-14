// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter, useNavigate } from 'react-router-dom'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const ga = vi.hoisted(() => ({
  trackGaPageView: vi.fn(),
  trackGaEvent: vi.fn(),
  trackMetaCustom: vi.fn(),
}))

vi.mock('./utils/googleTag.js', () => ga)

import GoogleTagRouteCapture from './GoogleTagRouteCapture.jsx'

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <GoogleTagRouteCapture />
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
  delete window.fbq
})

beforeEach(() => {
  vi.clearAllMocks()
})

describe('GoogleTagRouteCapture', () => {
  it('sends a page_view for the current path and search', () => {
    renderAt('/dashboard?x=1')
    expect(ga.trackGaPageView).toHaveBeenCalledWith('/dashboard?x=1')
    expect(ga.trackGaEvent).not.toHaveBeenCalled()
  })

  it('fires ver_pagos and VerPagos once per visit to the payments tab', () => {
    window.fbq = vi.fn()
    function Nav() {
      const navigate = useNavigate()
      return (
        <button type="button" onClick={() => navigate('/perfil?tab=pagos&reason=trial')}>
          extra-qs
        </button>
      )
    }
    render(
      <MemoryRouter initialEntries={['/perfil?tab=pagos']}>
        <GoogleTagRouteCapture />
        <Nav />
      </MemoryRouter>,
    )
    expect(ga.trackGaEvent).toHaveBeenCalledWith('ver_pagos')
    expect(ga.trackMetaCustom).toHaveBeenCalledWith('VerPagos')
    expect(ga.trackGaEvent).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: 'extra-qs' }))
    expect(ga.trackGaPageView).toHaveBeenCalledWith('/perfil?tab=pagos&reason=trial')
    expect(ga.trackGaEvent).toHaveBeenCalledTimes(1)
  })

  it('fires ver_accionables and VerAccionables once per visit', () => {
    window.fbq = vi.fn()
    renderAt('/accionables-geo')
    expect(ga.trackGaEvent).toHaveBeenCalledWith('ver_accionables')
    expect(ga.trackMetaCustom).toHaveBeenCalledWith('VerAccionables')
    expect(ga.trackGaPageView).toHaveBeenCalledWith('/accionables-geo')
  })

  it('fires entra_setup and EntraSetup once per visit to /setup', () => {
    renderAt('/setup?from=nueva')
    expect(ga.trackGaEvent).toHaveBeenCalledWith('entra_setup')
    expect(ga.trackMetaCustom).toHaveBeenCalledWith('EntraSetup')
    expect(ga.trackGaPageView).toHaveBeenCalledWith('/setup?from=nueva')
  })

  it('does not throw if fbq is missing', () => {
    expect(() => renderAt('/perfil?tab=pagos')).not.toThrow()
    expect(ga.trackGaEvent).toHaveBeenCalledWith('ver_pagos')
    expect(ga.trackMetaCustom).toHaveBeenCalledWith('VerPagos')
  })
})

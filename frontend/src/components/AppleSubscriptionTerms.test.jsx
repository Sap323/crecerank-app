// @vitest-environment jsdom
import React from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'

import { I18nProvider } from '../i18n/I18nContext.jsx'
import AppleSubscriptionTerms from './AppleSubscriptionTerms.jsx'

afterEach(() => {
  cleanup()
  delete window.ReactNativeWebView
})

describe('AppleSubscriptionTerms', () => {
  it('states the auto-renewal and sends each legal link to the system browser', () => {
    const postMessage = vi.fn()
    window.ReactNativeWebView = { postMessage }
    render(
      <I18nProvider>
        <AppleSubscriptionTerms />
      </I18nProvider>,
    )

    expect(screen.getByText(/se renueva sola/)).toBeTruthy()
    expect(screen.getByText(/Ajustes → Apple ID → Suscripciones/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Términos de uso (EULA)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Términos del servicio' }))
    fireEvent.click(screen.getByRole('button', { name: 'Política de privacidad' }))

    expect(postMessage.mock.calls.map(([raw]) => JSON.parse(raw))).toEqual([
      { type: 'openExternal', url: 'https://www.apple.com/legal/internet-services/itunes/dev/stdeula/' },
      { type: 'openExternal', url: 'https://crecerank.com/terminos-de-servicio/' },
      { type: 'openExternal', url: 'https://crecerank.com/politicas-de-privacidad/' },
    ])
  })
})

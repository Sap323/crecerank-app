// @vitest-environment jsdom

import assert from 'node:assert/strict'
import { act, render, waitFor } from '@testing-library/react'
import { useEffect } from 'react'
import { afterEach, beforeEach, describe, it, vi } from 'vitest'

import { I18nProvider, useI18n } from './I18nContext.jsx'

let latestI18n
let storage

function installLocalStorage() {
  const values = new Map()
  storage = {
    clear: vi.fn(() => values.clear()),
    getItem: vi.fn((key) => values.get(key) ?? null),
    setItem: vi.fn((key, value) => values.set(key, String(value))),
    removeItem: vi.fn((key) => values.delete(key)),
  }
  Object.defineProperty(window, 'localStorage', { configurable: true, value: storage })
  vi.stubGlobal('localStorage', storage)
}

function captureI18n(value) {
  latestI18n = value
}

function Consumer({ onValue }) {
  const value = useI18n()
  useEffect(() => {
    onValue(value)
  }, [onValue, value])
  return <span>{value.t('common.loading')}</span>
}

describe('I18nProvider', () => {
  beforeEach(() => {
    latestI18n = undefined
    installLocalStorage()
    localStorage.clear()
    window.history.replaceState(null, '', '/dashboard')
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('uses a normalized URL locale, persists it, and removes locale parameters', async () => {
    window.history.replaceState(null, '', '/dashboard?lang=English&keep=1#results')
    render(
      <I18nProvider>
        <Consumer onValue={captureI18n} />
      </I18nProvider>,
    )

    await waitFor(() => assert.equal(latestI18n.locale, 'en'))
    assert.equal(latestI18n.localeTag, 'en-US')
    assert.equal(latestI18n.t('common.loading'), 'Loading…')
    assert.equal(localStorage.getItem('crecerank_locale'), 'en')
    assert.equal(window.location.pathname + window.location.search + window.location.hash, '/dashboard?keep=1#results')
    assert.equal(document.documentElement.lang, 'en')
  })

  it('restores Spanish, interpolates variables, ignores invalid changes, and switches locale', () => {
    localStorage.setItem('crecerank_locale', 'es')
    render(
      <I18nProvider>
        <Consumer onValue={captureI18n} />
      </I18nProvider>,
    )

    assert.equal(latestI18n.locale, 'es')
    assert.equal(latestI18n.localeTag, 'es-AR')
    assert.match(latestI18n.t('adminVisibility.hint', { scan: 42 }), /42/)
    assert.equal(latestI18n.t('missing.deep.key'), 'missing.deep.key')

    act(() => latestI18n.setLocale('fr'))
    assert.equal(latestI18n.locale, 'es')

    act(() => latestI18n.setLocale('en'))
    assert.equal(latestI18n.locale, 'en')
    assert.equal(latestI18n.t('common.user'), 'User')

    act(() => latestI18n.setLocale('pt'))
    assert.equal(latestI18n.locale, 'pt')
    assert.equal(latestI18n.localeTag, 'pt-BR')
    assert.equal(document.documentElement.lang, 'pt')
    assert.equal(latestI18n.t('perfil.language.pt'), 'Português')
  })

  it('falls back safely when browser storage is unavailable', () => {
    storage.getItem.mockImplementation(() => {
      throw new Error('blocked')
    })
    storage.setItem.mockImplementation(() => {
      throw new Error('blocked')
    })

    render(
      <I18nProvider>
        <Consumer onValue={captureI18n} />
      </I18nProvider>,
    )
    assert.equal(latestI18n.locale, 'es')
  })
})

describe('useI18n', () => {
  it('throws a clear error outside the provider', () => {
    function InvalidConsumer() {
      useI18n()
      return null
    }

    assert.throws(
      () => render(<InvalidConsumer />),
      /useI18n must be used within I18nProvider/,
    )
  })
})

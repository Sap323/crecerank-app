// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'

vi.mock('../api.js', () => ({ confirmAppleTransactions: vi.fn() }))

import { useAppleStoreProducts } from './appleIap.js'

const PRODUCT = {
  productId: 'com.crecerank.app.inicial.month',
  displayPrice: '$49.99',
  price: '49.99',
  currency: 'USD',
}

/** Shell nativa falsa: responde cada pedido de productos con la siguiente respuesta de la cola. */
function installBridge(replies) {
  const queue = [...replies]
  const postMessage = vi.fn((raw) => {
    const { requestId } = JSON.parse(raw)
    const reply = queue.shift() || { ok: true, products: [] }
    queueMicrotask(() => {
      window.dispatchEvent(new CustomEvent('crece-iap', { detail: { requestId, ...reply } }))
    })
  })
  window.ReactNativeWebView = { postMessage }
  return postMessage
}

function Probe() {
  const store = useAppleStoreProducts(true, { retryDelayMs: 0 })
  return (
    <div>
      <span data-testid="state">{store.loading ? 'loading' : store.error || 'ok'}</span>
      <span data-testid="offers">{Object.keys(store.offers).join(',')}</span>
      <button type="button" onClick={store.reload}>
        retry
      </button>
    </div>
  )
}

beforeEach(() => {
  delete window.ReactNativeWebView
})

afterEach(cleanup)

describe('useAppleStoreProducts', () => {
  it('loads the App Store offers by plan and interval', async () => {
    installBridge([{ ok: true, products: [PRODUCT] }])
    render(<Probe />)
    await waitFor(() => expect(screen.getByTestId('state').textContent).toBe('ok'))
    expect(screen.getByTestId('offers').textContent).toBe('inicial:month')
  })

  it('asks StoreKit again when the first answer comes back empty', async () => {
    const postMessage = installBridge([{ ok: true, products: [] }, { ok: true, products: [PRODUCT] }])
    render(<Probe />)
    await waitFor(() => expect(screen.getByTestId('offers').textContent).toBe('inicial:month'))
    expect(postMessage).toHaveBeenCalledTimes(2)
    expect(screen.getByTestId('state').textContent).toBe('ok')
  })

  it('reports an error when the App Store has no products, and recovers on retry', async () => {
    installBridge([
      { ok: true, products: [] },
      { ok: false, code: 'iap_failed' },
      { ok: true, products: [PRODUCT] },
    ])
    render(<Probe />)
    await waitFor(() => expect(screen.getByTestId('state').textContent).toBe('iap_failed'))
    expect(screen.getByTestId('offers').textContent).toBe('')

    await act(async () => {
      screen.getByRole('button', { name: 'retry' }).click()
    })
    await waitFor(() => expect(screen.getByTestId('state').textContent).toBe('ok'))
    expect(screen.getByTestId('offers').textContent).toBe('inicial:month')
  })

  it('reports an error instead of empty plan cards when nothing is for sale', async () => {
    installBridge([])
    render(<Probe />)
    await waitFor(() => expect(screen.getByTestId('state').textContent).toBe('iap_no_products'))
  })
})

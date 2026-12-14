// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'

vi.mock('../../api.js', () => ({
  adminAdLibraryCaptureIngest: vi.fn(),
  getAccessToken: () => 'token',
}))

import ChromeCaptureView from './ChromeCaptureView.jsx'
import { CHATGPT_AD_CAPTURE_VERSION, chatgptAdCaptureZipUrl } from './chromeExtensionVersion.js'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ version: '0.1.18' }),
  }))
})

describe('ChromeCaptureView', () => {
  it('shows the current extension version on the download button', async () => {
    render(<ChromeCaptureView />)
    const link = await screen.findByRole('link', { name: `Descargar extensión ${CHATGPT_AD_CAPTURE_VERSION} (zip)` })
    expect(link.getAttribute('href')).toBe(chatgptAdCaptureZipUrl(CHATGPT_AD_CAPTURE_VERSION))
    expect(link.getAttribute('href')).toContain('crecerank.onrender.com')
    expect(link.getAttribute('href')).toContain('pack=src')
    expect(link.getAttribute('href')).not.toContain('0.1.10')
    await waitFor(() => expect(globalThis.fetch).toHaveBeenCalled())
  })
})

// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'

const renderMock = vi.fn()
vi.mock('react-dom/client', () => ({
  createRoot: () => ({ render: renderMock }),
}))
vi.mock('./App.jsx', () => ({ default: () => null }))
vi.mock('./webmcp/index.js', () => ({
  bootstrapWebMcp: vi.fn(),
  installWebMcp: vi.fn(),
}))
vi.mock('./posthogInit.js', () => ({
  initPosthog: vi.fn(),
  tryInitPosthogFromServer: vi.fn(),
}))
vi.mock('./utils/metaPixel.js', () => ({
  initMetaPixel: vi.fn(),
  tryInitMetaPixelFromServer: vi.fn(),
  getMetaPixelIdFromEnv: () => '',
}))
vi.mock('./utils/googleTag.js', () => ({
  initGoogleTag: vi.fn(),
}))
vi.mock('./GoogleTagRouteCapture.jsx', () => ({ default: () => null }))
vi.mock('posthog-js', () => ({ default: { init: vi.fn() } }))
vi.mock('posthog-js/react', () => ({
  PostHogProvider: ({ children }) => children,
}))

describe('main bootstrap', () => {
  beforeEach(() => {
    document.body.innerHTML = '<div id="root"></div>'
    renderMock.mockReset()
  })

  it('mounts the app tree onto #root', async () => {
    await import('./main.jsx')
    expect(renderMock).toHaveBeenCalled()
  })
})

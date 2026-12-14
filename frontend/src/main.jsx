import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import posthog from 'posthog-js'
import { PostHogProvider } from 'posthog-js/react'
import './index.css'
import { initThemeFromStorage } from './theme.js'
import { initNativeAppDetection } from './utils/nativeApp.js'
import App from './App.jsx'
import PostHogRouteCapture from './PostHogRouteCapture.jsx'
import { I18nProvider } from './i18n/I18nContext.jsx'
import { initPosthog, tryInitPosthogFromServer } from './posthogInit.js'
import { initMetaPixel, tryInitMetaPixelFromServer, getMetaPixelIdFromEnv } from './utils/metaPixel.js'
import { initGoogleTag } from './utils/googleTag.js'
import { initOpenAiPixel } from './utils/openaiPixel.js'
import GoogleTagRouteCapture from './GoogleTagRouteCapture.jsx'
import { ErrorBoundary } from './ErrorBoundary.jsx'
import { installGlobalClientErrorHandlers } from './clientErrorReporting.js'
import { bootstrapWebMcp } from './webmcp/index.js'
import { captureSignupAttribution } from './utils/signupAttribution.js'
import { captureReferral } from './utils/referralCapture.js'
import WebMcpBridge from './components/WebMcpBridge.jsx'
import WebMcpDevBadge from './components/WebMcpDevBadge.jsx'

initThemeFromStorage()
initNativeAppDetection()
captureSignupAttribution()
const capturedReferral = captureReferral()
if (capturedReferral.counted && capturedReferral.code) {
  import('./api.js')
    .then(({ trackReferralClick }) => trackReferralClick(capturedReferral.code))
    .catch(() => {})
}
installGlobalClientErrorHandlers()
bootstrapWebMcp()
if (getMetaPixelIdFromEnv()) {
  initMetaPixel(getMetaPixelIdFromEnv())
}
initGoogleTag()
initOpenAiPixel()

const appTree = (
  <BrowserRouter>
    <WebMcpBridge />
    <WebMcpDevBadge />
    <I18nProvider>
      <ErrorBoundary>
        <PostHogRouteCapture />
        <GoogleTagRouteCapture />
        <App />
      </ErrorBoundary>
    </I18nProvider>
  </BrowserRouter>
)

async function bootstrap() {
  let posthogEnabled = initPosthog(posthog)
  if (!posthogEnabled) {
    posthogEnabled = await tryInitPosthogFromServer(posthog)
  }
  if (!posthogEnabled && import.meta.env.PROD) {
    console.info(
      '[CreceRank] PostHog desactivado: definí VITE_PUBLIC_POSTHOG_KEY en el build o PUBLIC_POSTHOG_KEY en el servidor (Render → Environment).',
    )
  }

  try {
    await tryInitMetaPixelFromServer()
  } catch {
    /* Meta Pixel no debe bloquear el boot */
  }

  const root = createRoot(document.getElementById('root'))
  root.render(
    <StrictMode>
      {posthogEnabled ? <PostHogProvider client={posthog}>{appTree}</PostHogProvider> : appTree}
    </StrictMode>,
  )

  requestAnimationFrame(() => {
    import('./webmcp/index.js').then(({ installWebMcp }) => installWebMcp())
  })
}

void bootstrap()

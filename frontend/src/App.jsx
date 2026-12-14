import { lazy, Suspense, useEffect, useLayoutEffect, useMemo, useState } from 'react'
import { Routes, Route, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'
import { capturePosthogOnce, identifyCreceUser } from './utils/posthogUser.js'
import { trackCompleteRegistration } from './utils/metaPixel.js'
import { trackRegistrationCompleted } from './utils/openaiPixel.js'
import { setGaUserData, trackGaEvent } from './utils/googleTag.js'
import Lottie from 'lottie-react'
import { me, login, logout, adminStopImpersonating, setAccessToken } from './api'
import lottieIsotipoLoading from './assets/lottie-isotipo-loading.json'
import LoadingQuipRotator from './components/LoadingQuipRotator.jsx'

/** Evita que fetch cuelgue sin límite (backend caído, proxy mal, Ahrefs lento). */
function withTimeout(promise, ms, label = 'timeout') {
  return Promise.race([
    promise,
    new Promise((_, reject) => setTimeout(() => reject(new Error(label)), ms)),
  ])
}
import Layout from './Layout'
import SetupOnlyLayout from './SetupOnlyLayout'
import Login from './pages/Login'
import SetPassword from './pages/SetPassword'
import Setup from './pages/Setup'
import Dashboard from './pages/Dashboard'
import Prompts from './pages/Prompts'
import AddPrompt from './pages/AddPrompt'
import PromptAnalysis from './pages/PromptAnalysis'
import Fuentes from './pages/Fuentes'
import Competidores from './pages/Competidores'
import Perfil from './pages/Perfil'
import InvitacionMarca from './pages/InvitacionMarca.jsx'
import Pagos from './pages/Pagos'
import MarcaNueva from './pages/MarcaNueva'
import AdminAuditLog from './pages/AdminAuditLog'
import AdminActivity from './pages/AdminActivity'
import AdminUsers from './pages/AdminUsers'
import Referidos from './pages/Referidos.jsx'
import AdminTesting from './pages/AdminTesting'
import AdminTestingOverview from './pages/AdminTestingOverview.jsx'
import AdminActiveBrandVisibility from './pages/AdminActiveBrandVisibility.jsx'
import AdminContentGap from './pages/AdminContentGap.jsx'
import AdminContentStudio from './pages/AdminContentStudio.jsx'
import AdminUgcMentions from './pages/AdminUgcMentions.jsx'
import AdminGeoDigest from './pages/AdminGeoDigest.jsx'
import AdminGmbProfile from './pages/AdminGmbProfile.jsx'
import AdminCompetitorIntel from './pages/AdminCompetitorIntel.jsx'
import AdminCaminoGeo, { LegacyCaminoGeoRedirect, LegacyPilotoMailsRedirect } from './pages/AdminCaminoGeo.jsx'
import AdminPiloto from './pages/AdminPiloto.jsx'
import AdminPilotoMails from './pages/AdminPilotoMails.jsx'
import AdminCorpus from './pages/AdminCorpus.jsx'
import GeoAccionables from './pages/GeoAccionables.jsx'
import Guia from './pages/Guia.jsx'
import McpLanding from './pages/McpLanding.jsx'
import McpAgents from './pages/McpAgents.jsx'
import McpDocs from './pages/McpDocs.jsx'
import McpOAuthConsent from './pages/McpOAuthConsent.jsx'
import AdminMcp from './pages/AdminMcp.jsx'
import { ScanRunningProvider } from './ScanRunningContext.jsx'
import WhatsAppFloatButton from './components/WhatsAppFloatButton.jsx'
import TrialPaywallModal from './components/TrialPaywallModal.jsx'
import LogoutConfirmModal from './components/LogoutConfirmModal.jsx'
import NativePagosGuard from './components/NativePagosGuard.jsx'
import { setWebMcpDeps } from './webmcp/depsStore.js'
import { isAppleIapApp, isNativeApp, NATIVE_APP_STORAGE_KEY, MACOS_APP_STORAGE_KEY } from './utils/nativeApp.js'

const AdminChatgptAdLibraryPage = lazy(
  () => import('./components/adLibrary/AdminChatgptAdLibraryPage.jsx'),
)

function AdLibraryRoute() {
  return (
    <Suspense fallback={<p className="text-sm text-crece-muted">Cargando biblioteca…</p>}>
      <AdminChatgptAdLibraryPage />
    </Suspense>
  )
}

function mcpPublicRouteList(onLogin, user) {
  return [
    <Route key="mcp-landing" path="/integrations/mcp" element={<McpLanding />} />,
    <Route key="mcp-agents" path="/integrations/mcp/agents" element={<McpAgents />} />,
    <Route key="mcp-docs" path="/integrations/mcp/docs" element={<McpDocs />} />,
    <Route key="mcp-docs-tool" path="/integrations/mcp/docs/:toolName" element={<McpDocs />} />,
    <Route
      key="mcp-consent"
      path="/integrations/mcp/oauth/consent"
      element={<McpOAuthConsent onLogin={onLogin} user={user} />}
    />,
  ]
}

function persistNativeClientFromUser(u) {
  if (typeof window === 'undefined' || !u?.native_client) return
  const kind =
    u.native_client === 'ios-app'
      ? 'ios'
      : u.native_client === 'android-app'
        ? 'android'
        : u.native_client === 'macos-app'
          ? 'macos'
          : null
  if (!kind) return
  try {
    sessionStorage.setItem(NATIVE_APP_STORAGE_KEY, kind)
    sessionStorage.setItem(MACOS_APP_STORAGE_KEY, kind === 'macos' ? '1' : '')
    localStorage.setItem(NATIVE_APP_STORAGE_KEY, kind)
    if (kind === 'macos') localStorage.setItem(MACOS_APP_STORAGE_KEY, '1')
    else localStorage.removeItem(MACOS_APP_STORAGE_KEY)
    window.__CRECE_NATIVE_APP__ = kind
    if (kind === 'macos') window.__CRECE_MACOS_APP__ = true
  } catch {
    /* storage no disponible */
  }
}

function App() {
  const navigate = useNavigate()
  const location = useLocation()
  const FIRST_TIME_SIM_KEY = 'cr_admin_simulate_first_time_user_v1'
  const posthog = usePostHog()
  const [user, setUser] = useState(null)
  const [hasScans, setHasScans] = useState(false)
  const [loading, setLoading] = useState(true)
  const [simulateFirstTimeUser, setSimulateFirstTimeUser] = useState(false)
  const [logoutConfirmOpen, setLogoutConfirmOpen] = useState(false)
  const [logoutBusy, setLogoutBusy] = useState(false)

  useEffect(() => {
    try {
      setSimulateFirstTimeUser(localStorage.getItem(FIRST_TIME_SIM_KEY) === '1')
    } catch {
      setSimulateFirstTimeUser(false)
    }
  }, [])

  const setFirstTimeSimulation = (enabled) => {
    const next = Boolean(enabled)
    setSimulateFirstTimeUser(next)
    try {
      if (next) localStorage.setItem(FIRST_TIME_SIM_KEY, '1')
      else localStorage.removeItem(FIRST_TIME_SIM_KEY)
    } catch {
      /* noop */
    }
  }

  /** OAuth Gmail: si localStorage falló (incógnito / otro navegador), el token viene en #cr_token= */
  useLayoutEffect(() => {
    if (typeof window === 'undefined') return
    const hash = window.location.hash
    const m = /^#cr_token=(.+)$/i.exec(hash)
    if (!m) return
    try {
      const tok = decodeURIComponent(m[1])
      if (tok) setAccessToken(tok)
    } catch {
      /* ignore */
    }
    const clean = `${window.location.pathname}${window.location.search}`
    window.history.replaceState(null, '', clean)
  }, [])

  /** Registro Google nuevo: ?cr_signup=1&cr_eid=…&cr_oeid=… (mismos event_id que CAPI Meta / OpenAI). */
  useEffect(() => {
    if (typeof window === 'undefined') return
    try {
      const params = new URLSearchParams(window.location.search)
      if (params.get('cr_signup') !== '1') return
      const eventId = (params.get('cr_eid') || '').trim() || undefined
      const openAiEventId = (params.get('cr_oeid') || '').trim() || undefined
      trackRegistrationCompleted({ eventId: openAiEventId })
      const fired = trackCompleteRegistration({ eventId, method: 'google' })
      if (fired) {
        const email = typeof user?.email === 'string' ? user.email.trim() : ''
        if (email) setGaUserData({ email })
        trackGaEvent('sign_up', { method: 'google' })
      }
      try {
        sessionStorage.setItem('crece.signup.google', '1')
      } catch {
        /* private mode */
      }
      params.delete('cr_signup')
      params.delete('cr_eid')
      params.delete('cr_oeid')
      const qs = params.toString()
      const next = `${window.location.pathname}${qs ? `?${qs}` : ''}${window.location.hash || ''}`
      window.history.replaceState(null, '', next)
    } catch {
      /* ignore */
    }
  }, [user])

  // Solo /auth/me al montar: no llamar GET /dashboard/panel aquí — Dashboard (y otras rutas) ya lo piden;
  // duplicar panel duplicaba ~30s de Ahrefs/DataForSEO por carga.
  useEffect(() => {
    let cancelled = false
    /** Producción / cold start Render: margen amplio. En dev local, fallar rápido si el API no está arriba. */
    const ME_MS = import.meta.env.DEV ? 8000 : 45000

    async function loadMeWithRetries() {
      const attempts = import.meta.env.DEV ? [0] : [0, 2000, 4000]
      let lastErr = null
      for (let i = 0; i < attempts.length; i++) {
        if (cancelled) return null
        if (attempts[i] > 0) {
          await new Promise((r) => setTimeout(r, attempts[i]))
        }
        if (cancelled) return null
        try {
          return await withTimeout(me(), ME_MS, 'me-timeout')
        } catch (e) {
          lastErr = e
        }
      }
      throw lastErr || new Error('me-failed')
    }

    ;(async () => {
      setLoading(true)
      let u = null
      try {
        u = await loadMeWithRetries()
        if (cancelled) return
        persistNativeClientFromUser(u)
        setUser(u)
        if (u) {
          identifyCreceUser(posthog, u)
          let googleSignup = false
          try {
            googleSignup = sessionStorage.getItem('crece.signup.google') === '1'
            if (googleSignup) sessionStorage.removeItem('crece.signup.google')
          } catch {
            googleSignup = false
          }
          if (googleSignup) {
            capturePosthogOnce(
              posthog,
              'signup_completed',
              { email: u.email, method: 'google' },
              `signup_completed.${u.id || u.user_id}`,
            )
          }
        }
        if (!u) {
          setHasScans(false)
          setLoading(false)
          return
        }
        // Misma regla que antes con panel cargado: quien nunca terminó un análisis sigue en flujo setup-only.
        // onFirstScanDone() pone hasScans en true al terminar el primer scan.
        if (cancelled) return
        setHasScans(Boolean(u.has_any_completed_scan || u.has_shared_brand_access || u.has_visible_scan))
        setLoading(false)
      } catch {
        if (cancelled) return
        setUser(null)
        setHasScans(false)
        setLoading(false)
      }
    })()

    return () => {
      cancelled = true
    }
  }, [posthog])

  const handleLogin = () => login()
  const handleLogout = () => {
    setLogoutConfirmOpen(true)
  }
  const confirmLogout = async () => {
    setLogoutBusy(true)
    try {
      await logout()
    } finally {
      setLogoutBusy(false)
      setLogoutConfirmOpen(false)
    }
  }

  const onFirstScanDone = () => {
    setHasScans(true)
    void me().then(setUser).catch(() => {})
  }

  const refreshUser = () => me().then(setUser).catch(() => setUser(null))

  const handleStopImpersonating = async () => {
    try {
      await adminStopImpersonating()
      await refreshUser()
      window.location.reload()
    } catch {
      /* ignore */
    }
  }

  const effectiveUser = useMemo(() => {
    if (!user) return user
    let u = user
    if ((isNativeApp() || user.native_app_free) && !isAppleIapApp()) {
      u = {
        ...u,
        subscription_blocked: false,
        trial_extra_scan_blocked: false,
        trial_expired: false,
        native_app_free: true,
      }
    }
    if (!(simulateFirstTimeUser && user.is_platform_admin)) return u
    return {
      ...u,
      has_any_completed_scan: false,
      has_shared_brand_access: false,
      trial_extra_scan_blocked: false,
      phone: null,
    }
  }, [user, simulateFirstTimeUser])

  const effectiveHasScans = simulateFirstTimeUser && user?.is_platform_admin ? false : hasScans

  const webMcpHasScans = Boolean(
    effectiveUser &&
      (effectiveUser.has_any_completed_scan || effectiveUser.has_shared_brand_access) &&
      effectiveHasScans,
  )

  useEffect(() => {
    setWebMcpDeps({
      getUser: () => effectiveUser ?? user,
      getLocation: () => ({ pathname: location.pathname, search: location.search }),
      navigate: (path) => navigate(path),
      hasCompletedScan: () => webMcpHasScans,
    })
  }, [effectiveUser, user, webMcpHasScans, navigate, location.pathname, location.search])

  if (loading) {
    return (
      <>
        <div
          className="min-h-screen flex flex-col items-center justify-center gap-4 bg-crece-bg text-crece-muted px-4"
          aria-busy="true"
        >
          <Lottie
            animationData={lottieIsotipoLoading}
            loop
            className="w-16 h-16 sm:w-20 sm:h-20 max-w-[28vw]"
            aria-hidden
          />
          <LoadingQuipRotator className="text-sm font-medium text-crece-muted text-center max-w-md" />
        </div>
        <WhatsAppFloatButton />
      </>
    )
  }

  if (!user) {
    return (
      <>
        <Routes>
        <Route path="/" element={<Login onLogin={handleLogin} />} />
        <Route path="/set-password" element={<SetPassword />} />
        <Route path="/invitacion-marca" element={<InvitacionMarca />} />
        {mcpPublicRouteList(handleLogin)}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </>
    )
  }

  const authenticatedRoutes = !effectiveHasScans ? (
    effectiveUser.is_platform_admin ? (
      <Routes>
        {mcpPublicRouteList(handleLogin, effectiveUser)}
        <Route
          path="/"
          element={
            <Layout
              user={effectiveUser}
              onLogout={handleLogout}
              impersonation={effectiveUser?.impersonating ? effectiveUser?.real_user_email : null}
              onStopImpersonating={effectiveUser?.impersonating ? handleStopImpersonating : undefined}
              simulateFirstTimeUser={simulateFirstTimeUser}
              onSetSimulateFirstTimeUser={setFirstTimeSimulation}
            />
          }
        >
          <Route index element={<Navigate to="/setup" replace />} />
          <Route path="setup" element={<Setup onFirstScanDone={onFirstScanDone} />} />
          <Route path="invitacion-marca" element={<InvitacionMarca />} />
          <Route path="marcas/nueva" element={<MarcaNueva user={effectiveUser} />} />
          <Route path="pagos" element={<NativePagosGuard><Pagos /></NativePagosGuard>} />
          <Route path="perfil" element={<Perfil user={effectiveUser} onLogout={handleLogout} />} />
          <Route path="referidos" element={<Referidos />} />
          <Route path="admin/usuarios" element={<AdminUsers />} />
          <Route path="admin/referidos" element={<Navigate to="/admin/usuarios?tab=referidos" replace />} />
          <Route path="admin/registro" element={<AdminAuditLog />} />
          <Route path="admin/actividad" element={<AdminActivity />} />
          <Route path="admin/mcp" element={<AdminMcp />} />
          <Route path="admin/piloto-automatico" element={<AdminPiloto />}>
            <Route index element={<AdminCaminoGeo />} />
            <Route path="mails" element={<AdminPilotoMails />} />
          </Route>
          <Route path="admin/testing" element={<AdminTesting />}>
            <Route index element={<AdminTestingOverview />} />
            <Route path="visibilidad" element={<AdminActiveBrandVisibility />} />
            <Route path="ad-library" element={<AdLibraryRoute />} />
            <Route path="content-gap" element={<AdminContentGap />} />
            <Route path="content-studio" element={<AdminContentStudio />} />
            <Route path="ugc-mentions" element={<AdminUgcMentions />} />
            <Route path="geo-digest" element={<AdminGeoDigest />} />
            <Route path="google-maps" element={<AdminGmbProfile />} />
            <Route path="competencia" element={<AdminCompetitorIntel />} />
            <Route path="piloto-automatico" element={<LegacyCaminoGeoRedirect />} />
            <Route path="piloto-mails" element={<LegacyPilotoMailsRedirect />} />
            <Route path="camino-geo" element={<LegacyCaminoGeoRedirect />} />
            <Route path="cosecha" element={<AdminCorpus />} />
          </Route>
          <Route path="guia" element={<Guia />} />
          <Route path="*" element={<Navigate to="/setup" replace />} />
        </Route>
      </Routes>
    ) : (
      <Routes>
        {mcpPublicRouteList(handleLogin, effectiveUser)}
        <Route path="/" element={<SetupOnlyLayout user={effectiveUser} simulateFirstTimeUser={simulateFirstTimeUser} />}>
          <Route index element={<Navigate to="/setup" replace />} />
          <Route path="setup" element={<Setup onFirstScanDone={onFirstScanDone} />} />
          <Route path="invitacion-marca" element={<InvitacionMarca />} />
          <Route path="marcas/nueva" element={<MarcaNueva user={effectiveUser} />} />
          <Route path="pagos" element={<NativePagosGuard><Pagos /></NativePagosGuard>} />
          <Route path="perfil" element={<Perfil user={effectiveUser} onLogout={handleLogout} />} />
          <Route path="referidos" element={<Referidos />} />
          <Route path="guia" element={<Guia />} />
          <Route path="*" element={<Navigate to="/setup" replace />} />
        </Route>
      </Routes>
    )
  ) : (
    <Routes>
      {mcpPublicRouteList(handleLogin, effectiveUser)}
      <Route
        path="/"
        element={
          <Layout
              user={effectiveUser}
            onLogout={handleLogout}
              impersonation={effectiveUser?.impersonating ? effectiveUser?.real_user_email : null}
              onStopImpersonating={effectiveUser?.impersonating ? handleStopImpersonating : undefined}
              simulateFirstTimeUser={simulateFirstTimeUser}
              onSetSimulateFirstTimeUser={setFirstTimeSimulation}
          />
        }
      >
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="prompts/agregar" element={<AddPrompt />} />
        <Route path="prompts/p/:promptId" element={<PromptAnalysis />} />
        <Route path="prompts" element={<Prompts />} />
        <Route path="fuentes" element={<Fuentes />} />
        <Route path="competidores" element={<Competidores />} />
        <Route path="accionables-geo" element={<GeoAccionables />} />
        <Route path="perfil" element={<Perfil user={effectiveUser} onLogout={handleLogout} />} />
        <Route path="referidos" element={<Referidos />} />
        <Route path="invitacion-marca" element={<InvitacionMarca />} />
        <Route path="pagos" element={<NativePagosGuard><Pagos /></NativePagosGuard>} />
        <Route path="geo" element={<Navigate to="/accionables-geo" replace />} />
        <Route path="setup" element={<Setup onFirstScanDone={onFirstScanDone} />} />
        <Route path="marcas/nueva" element={<MarcaNueva user={effectiveUser} />} />
        <Route path="admin/usuarios" element={<AdminUsers />} />
        <Route path="admin/referidos" element={<Navigate to="/admin/usuarios?tab=referidos" replace />} />
        <Route path="admin/registro" element={<AdminAuditLog />} />
        <Route path="admin/actividad" element={<AdminActivity />} />
        <Route path="admin/mcp" element={<AdminMcp />} />
        <Route path="admin/piloto-automatico" element={<AdminPiloto />}>
          <Route index element={<AdminCaminoGeo />} />
          <Route path="mails" element={<AdminPilotoMails />} />
        </Route>
        <Route path="admin/testing" element={<AdminTesting />}>
          <Route index element={<AdminTestingOverview />} />
          <Route path="visibilidad" element={<AdminActiveBrandVisibility />} />
          <Route path="ad-library" element={<AdLibraryRoute />} />
          <Route path="content-gap" element={<AdminContentGap />} />
          <Route path="content-studio" element={<AdminContentStudio />} />
          <Route path="ugc-mentions" element={<AdminUgcMentions />} />
          <Route path="geo-digest" element={<AdminGeoDigest />} />
          <Route path="google-maps" element={<AdminGmbProfile />} />
          <Route path="competencia" element={<AdminCompetitorIntel />} />
          <Route path="piloto-automatico" element={<LegacyCaminoGeoRedirect />} />
          <Route path="piloto-mails" element={<LegacyPilotoMailsRedirect />} />
          <Route path="camino-geo" element={<LegacyCaminoGeoRedirect />} />
          <Route path="cosecha" element={<AdminCorpus />} />
        </Route>
        <Route path="guia" element={<Guia />} />
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Route>
    </Routes>
  )

  return (
    <>
      <ScanRunningProvider user={effectiveUser}>
        {authenticatedRoutes}
        {!effectiveUser?.subscription_blocked ? <WhatsAppFloatButton /> : null}
      </ScanRunningProvider>
      {effectiveUser?.subscription_blocked ? (
        <TrialPaywallModal
          user={user}
          onResolved={() => me().then(setUser).catch(() => setUser(null))}
          onLogout={() => void confirmLogout()}
        />
      ) : null}
      <LogoutConfirmModal
        open={logoutConfirmOpen}
        busy={logoutBusy}
        onCancel={() => {
          if (!logoutBusy) setLogoutConfirmOpen(false)
        }}
        onConfirm={() => void confirmLogout()}
      />
    </>
  )
}

export default App

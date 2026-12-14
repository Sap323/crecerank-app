import { useState, useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'
import { loginEmail, requestEmailSignup } from '../api'
import { identifyCreceUser, identifyCreceUserByEmail } from '../utils/posthogUser.js'
import BrandLogo from '../components/BrandLogo.jsx'
import PasswordInput from '../components/PasswordInput.jsx'
import LoginSidePanel from '../components/LoginSidePanel.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import { isNativeApp } from '../utils/nativeApp.js'

function GoogleGIcon({ className = 'h-5 w-5 shrink-0' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <path
        fill="#4285F4"
        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
      />
      <path
        fill="#34A853"
        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
      />
      <path
        fill="#FBBC05"
        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z"
      />
      <path
        fill="#EA4335"
        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
      />
    </svg>
  )
}

function OrDivider({ label }) {
  return (
    <div className="flex items-center gap-3 py-1" aria-hidden={!label}>
      <div className="h-px flex-1 bg-black/10 dark:bg-white/15" />
      <span className="text-xs font-medium uppercase tracking-wide text-crece-muted">{label}</span>
      <div className="h-px flex-1 bg-black/10 dark:bg-white/15" />
    </div>
  )
}

export default function Login({ onLogin }) {
  const { t } = useI18n()
  const posthog = usePostHog()
  const [searchParams, setSearchParams] = useSearchParams()
  /** login (default) | signup */
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    const err = searchParams.get('error')
    if (!err) return
    const msgKey = `login.oauthErrors.${err}`
    const msg = t(msgKey)
    setError(msg === msgKey ? t('login.oauthErrors.generic', { code: err }) : msg)
    const next = new URLSearchParams(searchParams.toString())
    next.delete('error')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams, t])

  const switchMode = (next) => {
    setMode(next)
    setError('')
    setInfo('')
    setEmail('')
    setPassword('')
  }

  const handleGoogle = () => {
    if (mode === 'signup') {
      posthog?.capture('signup_google_clicked')
    } else {
      posthog?.capture('login_google_clicked')
    }
    onLogin()
  }

  const handleLoginEmail = async (e) => {
    e.preventDefault()
    setError('')
    setInfo('')
    setLoading(true)
    try {
      const user = await loginEmail(email.trim(), password)
      try {
        identifyCreceUser(posthog, user)
        posthog?.capture('login_email_submitted', { email: user.email })
      } catch {
        /* PostHog no debe impedir el redirect */
      }
      await new Promise((r) => setTimeout(r, 150))
      const native =
        typeof sessionStorage !== 'undefined'
          ? sessionStorage.getItem('cr_native_app_v1')
          : null
      const nativeQuery =
        native === 'android' || native === 'ios' || native === 'macos'
          ? `?crece_native=${native}`
          : ''
      window.location.replace(`${window.location.origin}/${nativeQuery}`)
    } catch (err) {
      setError(err.message || 'Error')
    } finally {
      setLoading(false)
    }
  }

  const handleSignupLink = async (e) => {
    e.preventDefault()
    setError('')
    setInfo('')
    setLoading(true)
    try {
      await requestEmailSignup(email.trim())
      identifyCreceUserByEmail(posthog, email.trim())
      posthog?.capture('signup_email_requested', { email: email.trim() })
      setInfo(t('login.signupEmailSent'))
      switchMode('login')
    } catch (err) {
      setError(err.message || 'Error')
    } finally {
      setLoading(false)
    }
  }

  const btnPrimary =
    'w-full py-3 px-4 bg-crece-mint text-zinc-950 font-semibold rounded-xl hover:bg-crece-mint-hover shadow-sm ring-1 ring-black/10 dark:ring-white/20 transition-colors disabled:opacity-50'
  const btnGoogle =
    'w-full flex items-center justify-center gap-3 py-3 px-4 border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100 font-semibold rounded-xl hover:bg-gray-50 dark:hover:bg-zinc-800 transition-colors shadow-sm'
  const inputCls =
    'w-full border border-black/10 dark:border-white/15 rounded-xl px-3 py-2.5 bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100 placeholder:text-crece-muted/70 dark:placeholder:text-zinc-500 focus:outline-none focus:ring-2 focus:ring-crece-mint/50 focus:border-crece-mint'

  const cardTitle = mode === 'signup' ? t('login.signupTitle') : t('login.loginTitle')
  const googleLabel = mode === 'signup' ? t('login.googleSignup') : t('login.google')
  const nativeApp = isNativeApp()

  return (
    <div className="crece-ios-safe-top crece-ios-safe-bottom min-h-screen bg-crece-bg">
      <div className="flex min-h-screen w-full flex-col lg:flex-row">
        <div className="flex min-h-0 w-full flex-1 flex-col items-center justify-center px-4 py-10 sm:px-6 sm:py-12 lg:min-h-screen lg:px-10 lg:py-14">
          <div className="mb-8 flex justify-center">
            <BrandLogo className="h-8 sm:h-9" />
          </div>
          <h1 className="mb-6 text-center text-2xl sm:text-3xl font-extrabold text-crece-ink">
            Aumenta la visibilidad IA de tu marca
          </h1>
          <div className="w-full max-w-md crece-card p-8 sm:p-10">
            <h2 className="mb-6 text-center text-xl font-bold text-crece-ink sm:text-2xl">{cardTitle}</h2>

            {info && (
              <p className="mb-4 text-center text-sm text-emerald-700 dark:text-emerald-400" role="status">
                {info}
              </p>
            )}
            {error && (
              <p className="mb-4 text-center text-sm text-red-600 dark:text-red-400" role="alert">
                {error}
              </p>
            )}

            {!nativeApp ? (
              <>
                <button type="button" onClick={handleGoogle} className={btnGoogle}>
                  <GoogleGIcon />
                  <span>{googleLabel}</span>
                </button>
                <OrDivider label={t('login.or')} />
              </>
            ) : null}

            {mode === 'login' ? (
              <>
                <form
                  onSubmit={handleLoginEmail}
                  className="space-y-4"
                  toolname="crecerank_login"
                  tooldescription="Iniciar sesión en CreceRank con email y contraseña (cuenta de usuario, no panel de administración)."
                  toolautosubmit="true"
                >
                  <div>
                    <label htmlFor="login-email" className="mb-1.5 block text-sm font-medium text-crece-ink">
                      {t('login.emailLabel')}
                    </label>
                    <input
                      id="login-email"
                      name="email"
                      type="email"
                      autoComplete="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      required
                      className={inputCls}
                      placeholder="tu@email.com"
                      toolparamtitle="Email"
                      toolparamdescription="Correo de la cuenta CreceRank"
                    />
                  </div>
                  <div>
                    <label htmlFor="login-password" className="mb-1.5 block text-sm font-medium text-crece-ink">
                      {t('login.passwordLabel')}
                    </label>
                    <PasswordInput
                      id="login-password"
                      name="password"
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                      maxLength={128}
                      className={inputCls}
                      toolparamtitle="Contraseña"
                      toolparamdescription="Contraseña de la cuenta"
                    />
                  </div>
                  <button type="submit" disabled={loading} className={btnPrimary}>
                    {loading ? '...' : t('login.enter')}
                  </button>
                </form>
                <p className="mt-8 text-center text-sm text-crece-muted">
                  {t('login.noAccountYet')}{' '}
                  <button
                    type="button"
                    onClick={() => switchMode('signup')}
                    className="font-semibold text-zinc-900 underline-offset-2 hover:text-crece-mint-hover hover:underline dark:text-zinc-100 dark:hover:text-crece-mint-muted"
                  >
                    {t('login.signupFree')}
                  </button>
                </p>
              </>
            ) : (
              <>
                <form
                  onSubmit={handleSignupLink}
                  className="space-y-4"
                  toolname="crecerank_request_signup_link"
                  tooldescription="Solicitar enlace por email para crear una cuenta nueva en CreceRank (registro de usuario)."
                  toolautosubmit="true"
                >
                  <p className="text-sm text-crece-muted">{t('login.signupIntro')}</p>
                  <div>
                    <label htmlFor="signup-email" className="mb-1.5 block text-sm font-medium text-crece-ink">
                      {t('login.emailLabel')}
                    </label>
                    <input
                      id="signup-email"
                      name="email"
                      type="email"
                      autoComplete="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      required
                      className={inputCls}
                      placeholder="tu@email.com"
                      toolparamtitle="Email"
                      toolparamdescription="Correo donde llegará el enlace para completar el registro"
                    />
                  </div>
                  <button type="submit" disabled={loading} className={btnPrimary}>
                    {loading ? t('login.sending') : t('login.sendLink')}
                  </button>
                </form>
                <p className="mt-8 text-center text-sm text-crece-muted">
                  {t('login.alreadyHaveAccount')}{' '}
                  <button
                    type="button"
                    onClick={() => switchMode('login')}
                    className="font-semibold text-zinc-900 underline-offset-2 hover:text-crece-mint-hover hover:underline dark:text-zinc-100 dark:hover:text-crece-mint-muted"
                  >
                    {t('login.loginLink')}
                  </button>
                </p>
              </>
            )}
          </div>
        </div>
        <div className="flex w-full flex-1 flex-col items-center justify-center border-t border-black/[0.06] bg-zinc-100 px-5 py-12 dark:border-white/10 dark:bg-zinc-900 sm:px-10 lg:min-h-screen lg:border-l lg:border-t-0 lg:px-12 lg:py-16">
          <LoginSidePanel />
        </div>
      </div>
    </div>
  )
}

import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { loginEmail, mcpConsent, mcpPending, requestEmailSignup } from '../api'
import { usePostHog } from 'posthog-js/react'
import McpShell from '../components/McpShell.jsx'
import PasswordInput from '../components/PasswordInput.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

const btnPrimary =
  'w-full py-3 px-4 bg-crece-mint text-zinc-950 font-semibold rounded-xl hover:bg-crece-mint-hover shadow-sm ring-1 ring-black/10 dark:ring-white/20 transition-colors disabled:opacity-50'
const btnGoogle =
  'w-full flex items-center justify-center gap-3 py-3 px-4 border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100 font-semibold rounded-xl hover:bg-gray-50 dark:hover:bg-zinc-800 transition-colors shadow-sm'
const btnGhost =
  'w-full py-3 px-4 border border-black/10 dark:border-white/15 font-semibold rounded-xl text-crece-ink'
const inputCls =
  'w-full border border-black/10 dark:border-white/15 rounded-xl px-3 py-2.5 bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100'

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

export default function McpOAuthConsent({ onLogin, user }) {
  const { t } = useI18n()
  const posthog = usePostHog()
  const [params] = useSearchParams()
  const rid = params.get('rid') || ''
  const [info, setInfo] = useState(null)
  const [error, setError] = useState('')
  const [infoMsg, setInfoMsg] = useState('')
  const [loading, setLoading] = useState(false)
  const [destructive, setDestructive] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  useEffect(() => {
    if (!rid) return
    mcpPending(rid)
      .then(setInfo)
      .catch(() => setError(t('mcpConsent.expired')))
  }, [rid, user?.id, t])

  const allow = async (ok) => {
    setLoading(true)
    setError('')
    try {
      const res = await mcpConsent({ rid, allow: ok, include_destructive: destructive })
      if (ok) posthog?.capture('mcp_oauth_authorized', { destructive })
      if (res.redirect_to) window.location.replace(res.redirect_to)
    } catch (e) {
      if (e?.code === 'trial_expired') {
        window.location.assign('/pagos')
        return
      }
      setError(e.message || t('mcpConsent.error'))
    } finally {
      setLoading(false)
    }
  }

  const submitLogin = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      await loginEmail(email.trim(), password)
      window.location.reload()
    } catch (err) {
      setError(err.message || t('mcpConsent.error'))
    } finally {
      setLoading(false)
    }
  }

  const submitSignup = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    setInfoMsg('')
    try {
      await requestEmailSignup(email.trim())
      setInfoMsg(t('login.signupEmailSent'))
    } catch (err) {
      setError(err.message || t('mcpConsent.error'))
    } finally {
      setLoading(false)
    }
  }

  if (!rid) {
    return (
      <McpShell title={t('mcpConsent.headline')}>
        <p className="text-sm text-red-600">{t('mcpConsent.missing')}</p>
      </McpShell>
    )
  }

  const loggedIn = Boolean(info?.authenticated || user)

  return (
    <McpShell title={t('mcpConsent.headline')}>
      <h2 className="mb-4 text-center text-xl font-bold text-crece-ink sm:text-2xl">{t('mcpConsent.cardTitle')}</h2>
      {infoMsg ? (
        <p className="mb-4 text-center text-sm text-emerald-700 dark:text-emerald-400" role="status">
          {infoMsg}
        </p>
      ) : null}
      {error ? (
        <p className="mb-4 text-center text-sm text-red-600" role="alert">
          {error}
        </p>
      ) : null}
      {info ? (
        <div className="mb-6 space-y-2 text-sm text-crece-ink">
          <p>
            <span className="text-crece-muted">{t('mcpConsent.client')}</span> {info.client_name}
          </p>
          <p>
            <span className="text-crece-muted">{t('mcpConsent.redirect')}</span>{' '}
            <span className="font-mono text-xs">{info.redirect_host}</span>
          </p>
          {info.loopback ? <p className="text-amber-800 dark:text-amber-200">{t('mcpConsent.loopbackWarning')}</p> : null}
          {loggedIn ? (
            <p>
              <span className="text-crece-muted">{t('mcpConsent.as')}</span> {info.email}
            </p>
          ) : null}
        </div>
      ) : (
        <p className="mb-6 text-sm text-crece-muted">{t('common.loading')}</p>
      )}

      {!loggedIn ? (
        <>
          <button type="button" className={btnGoogle} onClick={onLogin}>
            <GoogleGIcon />
            <span>{t('login.google')}</span>
          </button>
          <OrDivider label={t('mcpConsent.or')} />
          <form onSubmit={submitLogin} className="mt-4 space-y-3">
            <input
              className={inputCls}
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="tu@email.com"
            />
            <PasswordInput className={inputCls} value={password} onChange={(e) => setPassword(e.target.value)} required />
            <button type="submit" disabled={loading} className={btnPrimary}>
              {t('login.enter')}
            </button>
          </form>
          <form onSubmit={submitSignup} className="mt-3">
            <p className="mb-2 text-center text-xs text-crece-muted">{t('mcpConsent.signupHint')}</p>
            <button type="submit" disabled={loading || !email.trim()} className={btnGhost}>
              {t('login.sendLink')}
            </button>
          </form>
        </>
      ) : (
        <>
          <label className="mb-4 flex items-start gap-2 text-sm text-crece-ink">
            <input type="checkbox" checked={destructive} onChange={(e) => setDestructive(e.target.checked)} className="mt-1" />
            <span>{t('mcpConsent.destructive')}</span>
          </label>
          <button type="button" disabled={loading} className={`${btnPrimary} mb-3`} onClick={() => allow(true)}>
            {t('mcpConsent.allow')}
          </button>
          <button type="button" disabled={loading} className={btnGhost} onClick={() => allow(false)}>
            {t('mcpConsent.deny')}
          </button>
        </>
      )}
      <p className="mt-6 text-center text-xs text-crece-muted">
        <Link to="/integrations/mcp/docs">{t('mcpConsent.docs')}</Link>
      </p>
    </McpShell>
  )
}

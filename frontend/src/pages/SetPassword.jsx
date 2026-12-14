import { useState, useEffect } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'
import { validateSignupToken, completeSignup } from '../api'
import { identifyCreceUser } from '../utils/posthogUser.js'
import {
  newMetaEventId,
  readMetaCookies,
  trackCompleteRegistration,
} from '../utils/metaPixel.js'
import { setGaUserData, trackGaEvent } from '../utils/googleTag.js'
import { readOpenAiCookies, trackRegistrationCompleted } from '../utils/openaiPixel.js'
import BrandLogo from '../components/BrandLogo.jsx'
import PasswordInput from '../components/PasswordInput.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

export default function SetPassword() {
  const { t } = useI18n()
  const posthog = usePostHog()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const token = searchParams.get('token') || ''
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [password2, setPassword2] = useState('')
  const [fatalError, setFatalError] = useState('')
  const [formError, setFormError] = useState('')
  const [loading, setLoading] = useState(true)
  const [valid, setValid] = useState(false)

  const inputCls =
    'w-full border border-black/10 dark:border-white/15 rounded-xl px-3 py-2.5 bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100 placeholder:text-crece-muted/70 dark:placeholder:text-zinc-500 focus:outline-none focus:ring-2 focus:ring-crece-mint/50 focus:border-crece-mint'

  useEffect(() => {
    if (!token) {
      setFatalError(t('setPassword.invalidLink'))
      setLoading(false)
      return
    }
    validateSignupToken(token)
      .then((d) => {
        setEmail(d.email || '')
        const ok = !!d.valid
        setValid(ok)
        if (!ok) setFatalError(t('setPassword.invalidOrExpired'))
      })
      .catch((e) => setFatalError(e.message || t('setPassword.invalidOrExpired')))
      .finally(() => setLoading(false))
  }, [token, t])

  const handleSubmit = async (e) => {
    e.preventDefault()
    setFormError('')
    if (password.length < 6) {
      setFormError(t('setPassword.errorShort'))
      return
    }
    if (password !== password2) {
      setFormError(t('setPassword.errorMismatch'))
      return
    }
    setLoading(true)
    try {
      const eventId = newMetaEventId()
      const { fbp, fbc } = readMetaCookies()
      const { oppref: oaiOppref, obref: oaiObref } = readOpenAiCookies()
      const user = await completeSignup(token, password, { eventId, fbp, fbc, oaiOppref, oaiObref })
      identifyCreceUser(posthog, user)
      posthog?.capture('signup_completed', { email: user.email })
      // OpenAI Ads: solo con la cuenta confirmada por el backend y con su event_id (dedupe con CAPI).
      trackRegistrationCompleted({ eventId: user.openai_event_id })
      const fired = trackCompleteRegistration({
        eventId: user.meta_event_id || eventId,
        method: 'email',
      })
      if (fired) {
        if (user.email) setGaUserData({ email: user.email })
        trackGaEvent('sign_up', { method: 'email' })
      }
      await new Promise((r) => setTimeout(r, 250))
      window.location.replace(`${window.location.origin}/`)
    } catch (err) {
      setFormError(err.message || t('common.error'))
    } finally {
      setLoading(false)
    }
  }

  if (loading && !fatalError && !valid) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center gap-4 bg-crece-bg text-crece-muted">
        <BrandLogo className="h-8 opacity-80" />
        <p>{t('setPassword.validating')}</p>
      </div>
    )
  }

  if (!token || fatalError || !valid) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center bg-crece-bg p-4">
        <BrandLogo className="h-8 mb-6" />
        <p className="text-red-600 mb-4 text-center">{fatalError || t('setPassword.invalidLink')}</p>
        <button
          type="button"
          onClick={() => navigate('/')}
          className="text-sm font-semibold text-crece-ink hover:text-crece-mint-hover underline"
        >
          {t('setPassword.backHome')}
        </button>
      </div>
    )
  }

  return (
    <div className="min-h-screen flex flex-col items-center justify-center bg-crece-bg p-4">
      <div className="w-full max-w-md crece-card p-8 sm:p-10">
        <div className="flex justify-center mb-6">
          <BrandLogo className="h-8" />
        </div>
        <h1 className="text-xl font-bold text-crece-ink mb-1 text-center">{t('setPassword.title')}</h1>
        <p className="text-sm text-crece-muted mb-6 text-center break-all">{email}</p>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-crece-ink mb-1.5">{t('setPassword.passwordLabel')}</label>
            <PasswordInput
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={6}
              maxLength={128}
              className={inputCls}
              placeholder={t('setPassword.passwordPlaceholder')}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-crece-ink mb-1.5">{t('setPassword.passwordRepeat')}</label>
            <PasswordInput
              autoComplete="new-password"
              value={password2}
              onChange={(e) => setPassword2(e.target.value)}
              required
              minLength={6}
              maxLength={128}
              className={inputCls}
            />
          </div>
          {formError && (
            <p className="text-sm text-red-600 dark:text-red-400" role="alert">
              {formError}
            </p>
          )}
          <button
            type="submit"
            disabled={loading}
            className="w-full py-3 px-4 bg-crece-mint text-zinc-950 font-semibold rounded-xl hover:bg-crece-mint-hover ring-1 ring-black/10 dark:ring-white/20 disabled:opacity-50 transition-colors"
          >
            {loading ? t('setPassword.submitting') : t('setPassword.submit')}
          </button>
        </form>
      </div>
    </div>
  )
}

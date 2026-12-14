import { useEffect, useState, useCallback } from 'react'
import { useSearchParams, useNavigate, Link } from 'react-router-dom'
import { acceptBrandShareInvite, login, me } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'
import { isNativeApp } from '../utils/nativeApp.js'

const INVITE_TOKEN_KEY = 'cr_pending_brand_invite_token'

export default function InvitacionMarca() {
  const { t } = useI18n()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const [status, setStatus] = useState('loading')
  const [message, setMessage] = useState('')

  const tokenFromUrl = (searchParams.get('token') || '').trim()

  const tryAccept = useCallback(async () => {
    const token = tokenFromUrl || (typeof sessionStorage !== 'undefined' ? sessionStorage.getItem(INVITE_TOKEN_KEY) || '' : '')
    if (!token) {
      setStatus('error')
      setMessage(t('brandInvite.missingToken'))
      return
    }
    try {
      sessionStorage.setItem(INVITE_TOKEN_KEY, token)
    } catch {
      /* ignore */
    }
    const user = await me().catch(() => null)
    if (!user) {
      setStatus('need_login')
      setMessage(t('brandInvite.needLogin'))
      return
    }
    setStatus('accepting')
    try {
      await acceptBrandShareInvite(token)
      try {
        sessionStorage.removeItem(INVITE_TOKEN_KEY)
      } catch {
        /* ignore */
      }
      setStatus('ok')
      navigate('/dashboard', { replace: true })
    } catch (e) {
      setStatus('error')
      setMessage(e?.message || t('common.error'))
    }
  }, [tokenFromUrl, navigate, t])

  useEffect(() => {
    void tryAccept()
  }, [tryAccept])

  return (
    <div className="min-h-screen flex flex-col items-center justify-center gap-4 bg-crece-bg text-crece-ink px-4 py-12">
      <div className="crece-card max-w-md w-full p-8 shadow-lg">
        <h1 className="text-lg font-bold text-crece-ink mb-2">{t('brandInvite.title')}</h1>
        {status === 'loading' || status === 'accepting' ? (
          <p className="text-sm text-crece-muted">{t('brandInvite.working')}</p>
        ) : null}
        {status === 'need_login' ? (
          <div className="space-y-4">
            <p className="text-sm text-crece-muted">{message}</p>
            <button
              type="button"
              onClick={() => (isNativeApp() ? navigate('/') : login())}
              className="w-full rounded-xl bg-crece-mint px-4 py-3 text-sm font-semibold text-zinc-950 hover:bg-crece-mint-hover"
            >
              {isNativeApp() ? t('brandInvite.emailLoginCta') : t('brandInvite.loginCta')}
            </button>
            <p className="text-xs text-crece-muted">{t('brandInvite.afterLoginHint')}</p>
          </div>
        ) : null}
        {status === 'error' ? (
          <div className="space-y-4">
            <p className="text-sm text-red-600" role="alert">
              {message}
            </p>
            <Link to="/dashboard" className="inline-block text-sm font-semibold text-crece-mint hover:underline">
              {t('brandInvite.goDashboard')}
            </Link>
          </div>
        ) : null}
      </div>
    </div>
  )
}

import { useEffect, useState } from 'react'
import {
  adminCmsWordpressConnect,
  adminCmsWordpressDisconnect,
  adminCmsWordpressGet,
  adminCmsWordpressTest,
} from '../../api'

export default function WordpressConnect({ brandId, initial }) {
  const [info, setInfo] = useState(initial || { connected: false })
  const [siteUrl, setSiteUrl] = useState(initial?.site_url || '')
  const [username, setUsername] = useState(initial?.username || '')
  const [appPassword, setAppPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [okMsg, setOkMsg] = useState('')

  useEffect(() => {
    if (!brandId) return
    let cancelled = false
    adminCmsWordpressGet(brandId)
      .then((data) => {
        if (cancelled) return
        setInfo(data || { connected: false })
        if (data?.site_url) setSiteUrl(data.site_url)
        if (data?.username) setUsername(data.username)
      })
      .catch(() => {})
    return () => { cancelled = true }
  }, [brandId])

  async function connect(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    setOkMsg('')
    try {
      const data = await adminCmsWordpressConnect({
        brandId,
        siteUrl,
        username,
        appPassword,
      })
      setInfo(data)
      setAppPassword('')
      setOkMsg('WordPress conectado. Los apply de artículo pueden crear borradores.')
    } catch (err) {
      setError(err?.message || 'No se pudo conectar')
    } finally {
      setBusy(false)
    }
  }

  async function retest() {
    setBusy(true)
    setError('')
    setOkMsg('')
    try {
      const data = await adminCmsWordpressTest(brandId)
      setInfo(data)
      setOkMsg('Conexión OK')
    } catch (err) {
      setError(err?.message || 'Falló la prueba')
    } finally {
      setBusy(false)
    }
  }

  async function disconnect() {
    setBusy(true)
    setError('')
    setOkMsg('')
    try {
      const data = await adminCmsWordpressDisconnect(brandId)
      setInfo(data || { connected: false })
      setOkMsg('Desconectado')
    } catch (err) {
      setError(err?.message || 'No se pudo desconectar')
    } finally {
      setBusy(false)
    }
  }

  const connected = Boolean(info?.connected)

  return (
    <div className="cr-sim-card open cr-wp-connect">
      <div className="cr-sim-body">
        <p className="cr-kicker">WordPress · cosas sencillas</p>
        <strong>{connected ? 'Conectado' : 'Sin conectar'}</strong>
        <p className="cr-sim-note">
          Usa un Application Password (Usuarios → Perfil → Contraseñas de aplicación).
          Usuario = nombre de usuario de login (exacto). URL = https sin /wp-admin.
          CreceRank solo crea borradores: no publica en vivo.
        </p>
        {connected ? (
          <>
            <p className="cr-sim-note">
              {info.site_url} · {info.display_name || info.username}
              {info.status === 'error' && info.last_error ? ` · Error: ${info.last_error}` : ''}
            </p>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              <button type="button" className="cr-sim-run" disabled={busy} onClick={retest}>Probar</button>
              <button type="button" disabled={busy} onClick={disconnect}>Desconectar</button>
            </div>
          </>
        ) : (
          <form className="cr-wp-form" onSubmit={connect}>
            <label>
              URL del sitio
              <input
                value={siteUrl}
                onChange={(e) => setSiteUrl(e.target.value)}
                placeholder="https://tudominio.com"
                autoComplete="url"
                required
              />
            </label>
            <label>
              Usuario
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="editor"
                autoComplete="username"
                required
              />
            </label>
            <label>
              Application Password
              <input
                type="password"
                value={appPassword}
                onChange={(e) => setAppPassword(e.target.value)}
                placeholder="xxxx xxxx xxxx xxxx xxxx xxxx"
                autoComplete="new-password"
                required
              />
            </label>
            <button type="submit" className="cr-sim-run" disabled={busy}>
              {busy ? 'Conectando…' : 'Conectar WordPress'}
            </button>
          </form>
        )}
        {error ? <p className="cr-sim-note" style={{ color: '#b91c1c' }}>{error}</p> : null}
        {okMsg ? <p className="cr-sim-note" style={{ color: '#047857' }}>{okMsg}</p> : null}
      </div>
    </div>
  )
}

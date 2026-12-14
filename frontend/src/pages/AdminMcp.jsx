import { useEffect, useState } from 'react'
import { Link, Navigate, useOutletContext } from 'react-router-dom'
import { adminMcpCalls } from '../api'
import LoadingQuipRotator from '../components/LoadingQuipRotator.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

export default function AdminMcp() {
  const { t } = useI18n()
  const ctx = useOutletContext() || {}
  const user = ctx.user
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')

  useEffect(() => {
    adminMcpCalls()
      .then(setData)
      .catch((e) => setErr(e.message || t('common.error')))
  }, [t])

  if (user && !user.is_platform_admin) return <Navigate to="/dashboard" replace />

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <Link to="/admin/actividad" className="text-sm text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100">
          ← {t('layout.admin.activity')}
        </Link>
        <Link
          to="/admin/registro"
          className="ml-auto inline-flex items-center rounded-xl border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 px-3 py-1.5 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800"
        >
          {t('layout.admin.audit')}
        </Link>
      </div>
      <h1 className="mb-2 text-2xl font-extrabold text-crece-ink">{t('mcpAdmin.title')}</h1>
      <p className="mb-6 text-sm text-crece-muted">{t('mcpAdmin.intro')}</p>
      {err ? <p className="text-sm text-red-600">{err}</p> : null}
      {!data ? <LoadingQuipRotator /> : null}
      {data ? (
        <>
          <p className="mb-4 text-sm text-crece-ink">
            {t('mcpAdmin.grants')}: <strong>{data.connected_grants}</strong> · {t('mcpAdmin.events')}: {data.total}
          </p>
          <div className="crece-card mb-6 overflow-x-auto p-4">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="text-crece-muted">
                  <th className="py-2">{t('mcpAdmin.tool')}</th>
                  <th>{t('mcpAdmin.count')}</th>
                  <th>{t('mcpAdmin.avgMs')}</th>
                </tr>
              </thead>
              <tbody>
                {(data.by_tool || []).map((row) => (
                  <tr key={row.tool} className="border-t border-black/5 dark:border-white/10">
                    <td className="py-2 font-mono text-xs">{row.tool}</td>
                    <td>{row.count}</td>
                    <td>{row.avg_latency_ms}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="crece-card overflow-x-auto p-4">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="text-crece-muted">
                  <th className="py-2">{t('mcpAdmin.when')}</th>
                  <th>{t('mcpAdmin.tool')}</th>
                  <th>{t('mcpAdmin.ok')}</th>
                  <th>ms</th>
                  <th>{t('mcpAdmin.user')}</th>
                </tr>
              </thead>
              <tbody>
                {(data.calls || []).map((row) => (
                  <tr key={row.id} className="border-t border-black/5 dark:border-white/10">
                    <td className="py-2">{row.created_at ? new Date(row.created_at).toLocaleString() : '—'}</td>
                    <td className="font-mono">{row.tool_name}</td>
                    <td>{row.ok ? t('mcpAdmin.yes') : row.error_code || 'no'}</td>
                    <td>{row.latency_ms ?? '—'}</td>
                    <td className="font-mono">{(row.user_id || '').slice(0, 8)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </div>
  )
}

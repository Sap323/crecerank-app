import { useEffect, useState } from 'react'
import { Link, Navigate, useOutletContext } from 'react-router-dom'
import { adminAuditEvents } from '../api'
import LoadingQuipRotator from '../components/LoadingQuipRotator.jsx'

function formatDate(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('es-AR', {
    dateStyle: 'short',
    timeStyle: 'medium',
  })
}

const AUDIT_ACTION_LABELS = {
  'scan.started': 'Análisis iniciado',
  'scan.completed': 'Análisis completado',
  'scan.failed': 'Análisis fallido',
  'scan.deleted_by_user': 'Análisis eliminado',
  'scan.append_prompt_started': 'Append 1 prompt (inicio)',
  'scan.append_prompts_started': 'Append varios prompts (inicio)',
  'scan.append_prompt_completed': 'Append completado',
  'scan.prompts_configured': 'Prompts configurados (sin análisis)',
  'auth.login.oauth': 'Login Google',
  'auth.login.password': 'Login contraseña',
  'auth.signup.password_set': 'Contraseña en registro',
  'admin.impersonate.start': 'Impersonación (inicio)',
  'admin.impersonate.stop': 'Impersonación (fin)',
  'memory.pressure': '⚠ Pico de RAM (≥90%)',
}

function memoryBadge(row) {
  const pct = row.memory_pct
  const rss = row.rss_mb
  if (pct == null && rss == null) return <span className="text-crece-muted">—</span>
  const high = row.high_memory || (typeof pct === 'number' && pct >= 90)
  const label =
    typeof pct === 'number'
      ? `${pct}%`
      : typeof rss === 'number'
        ? `${rss} MB`
        : '—'
  const sub =
    typeof rss === 'number' && typeof row.memory_limit_mb === 'number'
      ? `${rss} / ${row.memory_limit_mb} MB`
      : null
  return (
    <span
      className={
        high
          ? 'inline-flex flex-col font-semibold text-red-700 dark:text-red-300'
          : 'inline-flex flex-col text-crece-ink dark:text-zinc-200'
      }
      title={sub || undefined}
    >
      <span>{label}</span>
      {sub && typeof pct === 'number' ? (
        <span className="text-[10px] font-normal text-crece-muted">{sub}</span>
      ) : null}
    </span>
  )
}

function resourceCell(row) {
  if (!row.resource_type || !row.resource_id) return '—'
  const short = `${row.resource_type}:${row.resource_id.slice(0, 8)}…`
  if (row.resource_type === 'scan') {
    return (
      <Link
        to="/admin/actividad"
        className="font-mono text-xs text-crece-mint-hover hover:underline"
        title={row.resource_id}
      >
        {short}
      </Link>
    )
  }
  return (
    <span className="font-mono text-xs" title={row.resource_id}>
      {short}
    </span>
  )
}

export default function AdminAuditLog() {
  const { user } = useOutletContext() || {}
  const [items, setItems] = useState([])
  const [notice, setNotice] = useState('')
  const [memoryLimitMb, setMemoryLimitMb] = useState(null)
  const [category, setCategory] = useState('')
  const [highMemoryOnly, setHighMemoryOnly] = useState(false)
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const limit = 50

  const load = () => {
    setLoading(true)
    setError('')
    adminAuditEvents({ limit, offset, category, highMemoryOnly })
      .then((d) => {
        setItems(d.items || [])
        setNotice(d.notice || '')
        setMemoryLimitMb(d.memory_limit_mb ?? null)
      })
      .catch((e) => setError(e.message || 'Error'))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    if (!user?.is_platform_admin) return
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps -- recarga al cambiar offset/category/filtro RAM
  }, [offset, category, highMemoryOnly, user?.is_platform_admin])

  if (!user?.is_platform_admin) {
    return <Navigate to="/dashboard" replace />
  }

  return (
    <div className="w-full max-w-5xl mx-auto">
      <div className="flex flex-wrap items-center gap-3 mb-6">
        <Link to="/admin/actividad" className="text-sm text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100">
          ← Actividad y análisis
        </Link>
        <Link
          to="/admin/mcp"
          className="ml-auto inline-flex items-center rounded-xl border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 px-3 py-1.5 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800"
        >
          MCP
        </Link>
      </div>
      <h1 className="text-2xl sm:text-3xl font-bold text-crece-ink tracking-tight mb-1">System log</h1>
      <p className="text-sm text-crece-muted mb-2">
        Eventos con <strong className="text-crece-ink dark:text-zinc-200">RAM del proceso</strong> en cada acción de
        análisis. Compará la columna <strong className="text-crece-ink dark:text-zinc-200">RAM</strong> con el gráfico de
        Render (misma ventana horaria). Configurá <code className="text-xs">MEMORY_LIMIT_MB</code> en el servidor igual
        que el límite del plan{memoryLimitMb ? ` (ahora ${memoryLimitMb} MB)` : ''}.
      </p>
      {notice ? (
        <p className="text-xs text-amber-800 dark:text-amber-200/90 bg-amber-500/15 rounded-lg px-3 py-2 mb-4">{notice}</p>
      ) : null}

      <div className="flex flex-wrap gap-2 mb-4 items-center">
        <select
          value={category}
          onChange={(e) => {
            setOffset(0)
            setCategory(e.target.value)
          }}
          className="rounded-xl border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 px-3 py-2 text-sm"
        >
          <option value="">Todas las categorías</option>
          <option value="scan">scan (análisis)</option>
          <option value="system">system (picos RAM)</option>
          <option value="auth">auth</option>
          <option value="admin">admin</option>
        </select>
        <label className="flex items-center gap-2 text-sm text-crece-muted cursor-pointer select-none">
          <input
            type="checkbox"
            checked={highMemoryOnly}
            onChange={(e) => {
              setOffset(0)
              setHighMemoryOnly(e.target.checked)
            }}
            className="rounded border-black/20"
          />
          Solo RAM ≥90%
        </label>
        <button
          type="button"
          onClick={() => load()}
          className="rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950"
        >
          Actualizar
        </button>
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400 mb-4">{error}</p> : null}
      {loading ? <LoadingQuipRotator className="text-crece-muted text-sm" intervalMs={3000} /> : null}

      {!loading && !error && (
        <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-black/10 dark:border-white/10 text-crece-muted">
              <tr>
                <th className="p-3 font-medium">Cuándo</th>
                <th className="p-3 font-medium">Acción</th>
                <th className="p-3 font-medium">RAM</th>
                <th className="p-3 font-medium">Recurso</th>
                <th className="p-3 font-medium hidden lg:table-cell">Actor</th>
                <th className="p-3 font-medium">Más</th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr
                  key={row.id}
                  className={
                    row.high_memory
                      ? 'border-b border-red-500/20 bg-red-500/5 dark:bg-red-500/10 align-top'
                      : 'border-b border-black/5 dark:border-white/5 align-top'
                  }
                >
                  <td className="p-3 whitespace-nowrap text-crece-muted">{formatDate(row.created_at)}</td>
                  <td className="p-3 text-xs max-w-[260px]" title={row.action || ''}>
                    <span className="font-medium text-crece-ink dark:text-zinc-200">
                      {AUDIT_ACTION_LABELS[row.action] || row.action}
                    </span>
                    {row.action === 'memory.pressure' && row.trigger_action ? (
                      <span className="block text-[10px] text-crece-muted mt-0.5">
                        durante: {AUDIT_ACTION_LABELS[row.trigger_action] || row.trigger_action}
                      </span>
                    ) : AUDIT_ACTION_LABELS[row.action] ? (
                      <span className="block font-mono text-[10px] text-crece-muted mt-0.5">{row.action}</span>
                    ) : (
                      <span className="block font-mono text-[10px] text-crece-muted mt-0.5">{row.category}</span>
                    )}
                  </td>
                  <td className="p-3 whitespace-nowrap">{memoryBadge(row)}</td>
                  <td className="p-3">{resourceCell(row)}</td>
                  <td className="p-3 font-mono text-[10px] break-all max-w-[120px] hidden lg:table-cell text-crece-muted">
                    {row.actor_user_id ? `${row.actor_user_id.slice(0, 8)}…` : '—'}
                  </td>
                  <td className="p-3 text-xs align-top max-w-[min(240px,36vw)]">
                    {row.detail && typeof row.detail === 'object' ? (
                      <details className="group">
                        <summary className="cursor-pointer font-semibold text-crece-mint-hover hover:underline list-none [&::-webkit-details-marker]:hidden">
                          JSON
                        </summary>
                        <pre className="mt-2 text-[10px] leading-snug overflow-x-auto max-h-40 overflow-y-auto bg-black/5 dark:bg-white/5 p-2 rounded-lg border border-black/10 dark:border-white/10">
                          {JSON.stringify(row.detail, null, 2)}
                        </pre>
                      </details>
                    ) : (
                      '—'
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {items.length === 0 ? (
            <p className="p-4 text-crece-muted text-sm">
              {highMemoryOnly
                ? 'Sin eventos con RAM ≥90% en esta página. Probá ampliar el rango en Render o desactivá el filtro.'
                : 'Sin eventos aún.'}
            </p>
          ) : null}
        </div>
      )}

      {!loading && items.length >= limit ? (
        <div className="flex gap-2 mt-4">
          <button
            type="button"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - limit))}
            className="text-sm text-crece-mint-hover disabled:opacity-40"
          >
            Anterior
          </button>
          <button type="button" onClick={() => setOffset(offset + limit)} className="text-sm text-crece-mint-hover">
            Siguiente
          </button>
        </div>
      ) : null}
    </div>
  )
}

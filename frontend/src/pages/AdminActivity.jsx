import { Fragment, useEffect, useState } from 'react'
import { Link, Navigate, useOutletContext } from 'react-router-dom'
import {
  adminActivityScans,
  adminBackfillScanPerplexity,
  adminCloroAsyncQueue,
  adminScanDetail,
  adminScanQueue,
  adminScanQueueCancelBlocking,
  adminScanQueueCancelQueued,
  adminScanQueueReconcile,
  providerLabels,
} from '../api'
import LoadingQuipRotator from '../components/LoadingQuipRotator.jsx'
import AdminEmailStats from './AdminEmailStats.jsx'
import AdminBusinessMetrics from './AdminBusinessMetrics.jsx'
import AdminReferrals from './AdminReferrals.jsx'

const ACTIVITY_TABS = [
  { id: 'scans', label: 'Análisis' },
  { id: 'emails', label: 'Emails (Resend)' },
  { id: 'metrics', label: 'Métricas' },
  { id: 'referidos', label: 'Referidos' },
]

function initialActivityTab() {
  try {
    const t = new URLSearchParams(window.location.search).get('tab')
    return ACTIVITY_TABS.some((x) => x.id === t) ? t : 'scans'
  } catch {
    return 'scans'
  }
}

function providerDisplayName(provider) {
  const key = String(provider || '').trim().toLowerCase()
  return providerLabels[key] || key || '—'
}

function formatDate(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('es-AR', {
    dateStyle: 'short',
    timeStyle: 'short',
  })
}

function formatDuration(sec) {
  if (sec == null || Number.isNaN(Number(sec))) return '—'
  const s = Number(sec)
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  const r = s % 60
  return r ? `${m}m ${r}s` : `${m}m`
}

function formatDurationMs(ms) {
  if (ms == null || Number.isNaN(Number(ms))) return '—'
  return formatDuration(Math.round(Number(ms) / 1000))
}

const PHASE_TIMING_LABELS = {
  queue_wait_ms: 'Espera en cola',
  cloro_fetch_ms: 'Cloro (LLMs)',
  brand_mentions_ms: 'Detección de marca (OpenAI)',
  persist_results_ms: 'Guardar respuestas en BD',
  visibility_ms: 'Visibilidad y resumen',
  competitors_ms: 'Competidores',
  brand_display_name_ms: 'Nombre de marca (IA)',
  geo_sources_ms: 'GEO / fuentes accionables',
  sources_panel_ms: 'Panel de fuentes citadas',
  ahrefs_ms: 'Ahrefs (post-análisis)',
  dataforseo_ms: 'DataForSEO (post-análisis)',
}

const PHASE_TIMING_ORDER = [
  'queue_wait_ms',
  'cloro_fetch_ms',
  'brand_mentions_ms',
  'persist_results_ms',
  'visibility_ms',
  'competitors_ms',
  'brand_display_name_ms',
  'geo_sources_ms',
  'sources_panel_ms',
  'ahrefs_ms',
  'dataforseo_ms',
]

function PhaseTimingsBreakdown({ phaseTimings, durationSeconds }) {
  if (!phaseTimings || typeof phaseTimings !== 'object') {
    return (
      <p className="text-xs text-crece-muted">
        Sin desglose de tiempos (análisis anterior a esta función o aún en curso).
      </p>
    )
  }
  const entries = Object.entries(phaseTimings)
    .filter(([, ms]) => ms != null && Number(ms) >= 0)
    .map(([key, ms]) => ({ key, ms: Number(ms) }))
  if (!entries.length) {
    return <p className="text-xs text-crece-muted">Sin fases registradas.</p>
  }
  const totalMs = entries.reduce((acc, e) => acc + e.ms, 0)
  const totalSec = durationSeconds != null ? Number(durationSeconds) : null
  const orderIdx = (key) => {
    const i = PHASE_TIMING_ORDER.indexOf(key)
    return i === -1 ? 999 : i
  }
  entries.sort((a, b) => orderIdx(a.key) - orderIdx(b.key) || b.ms - a.ms)
  return (
    <div>
      <p className="text-xs font-semibold text-crece-muted mb-2">Tiempos por fase</p>
      <ul className="text-xs space-y-1.5 bg-white dark:bg-zinc-900 border border-black/10 dark:border-white/10 rounded-lg p-3">
        {entries.map(({ key, ms }) => {
          const pct = totalMs > 0 ? Math.round((ms / totalMs) * 100) : 0
          return (
            <li
              key={key}
              className="flex flex-wrap items-baseline justify-between gap-2 border-b border-black/5 dark:border-white/5 pb-1.5 last:border-0 last:pb-0"
            >
              <span className="font-medium text-crece-ink dark:text-zinc-200 min-w-0">
                {PHASE_TIMING_LABELS[key] || key}
                {totalMs > 0 ? (
                  <span className="ml-1.5 text-[10px] font-normal text-crece-muted tabular-nums">
                    {pct}%
                  </span>
                ) : null}
              </span>
              <span className="tabular-nums text-crece-muted shrink-0">{formatDurationMs(ms)}</span>
            </li>
          )
        })}
        <li className="flex flex-wrap justify-between gap-2 pt-1 font-semibold text-crece-ink dark:text-zinc-100 border-t border-black/10 dark:border-white/10">
          <span>Suma fases medidas</span>
          <span className="tabular-nums">{formatDurationMs(totalMs)}</span>
        </li>
        {totalSec != null && Math.abs(totalSec - totalMs / 1000) > 5 ? (
          <li className="text-[10px] text-crece-muted leading-snug">
            Duración total del análisis (inicio ejecución → fin): {formatDuration(totalSec)}. La suma
            puede ser menor (fases no instrumentadas o trabajo entre fases).
          </li>
        ) : null}
      </ul>
    </div>
  )
}

function formatUsdEstimate(n) {
  if (n == null || Number.isNaN(Number(n))) return '—'
  const x = Number(n)
  if (x === 0) return '$0'
  return `~$${x.toFixed(4)}`
}

function perplexityBackfillStatus(detail) {
  const blob = detail?.provider_backfill
  if (!blob || blob.provider !== 'perplexity') return null
  return blob
}

function PerplexityBackfillAction({ detail, busy, message, messageIsError, onRun }) {
  const backfill = perplexityBackfillStatus(detail)
  const running = backfill?.status === 'running'
  const hasPerplexity = Number(detail?.providers_breakdown?.perplexity || 0) > 0
  const label = running
    ? 'Perplexity en curso…'
    : hasPerplexity
      ? 'Volver a correr Perplexity'
      : 'Completar Perplexity'
  const serverNote =
    backfill?.status === 'completed'
      ? `Perplexity guardado en este análisis${backfill.saved != null ? ` (${backfill.saved} respuestas)` : ''}.`
      : backfill?.status === 'failed'
        ? backfill.error || 'Perplexity no se pudo completar.'
        : backfill?.status === 'running'
          ? 'Perplexity se está completando en este análisis. Actualiza en unos minutos.'
          : ''
  return (
    <div className="rounded-xl border border-amber-300/80 bg-amber-50 px-3 py-3 dark:border-amber-600/50 dark:bg-amber-950/40">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-amber-950 dark:text-amber-100 max-w-xl leading-snug">
          Consulta solo Perplexity y guarda las respuestas en este mismo análisis. ChatGPT, AI Overview, Gemini y el
          resto se mantienen.
        </p>
        <button
          type="button"
          onClick={onRun}
          disabled={busy || running}
          className="rounded-lg border border-amber-400 bg-white px-3 py-1.5 text-xs font-semibold text-amber-950 shadow-sm hover:bg-amber-100 disabled:opacity-50 dark:border-amber-500 dark:bg-amber-900/60 dark:text-amber-50 dark:hover:bg-amber-900"
        >
          {busy ? 'Consultando Perplexity…' : label}
        </button>
      </div>
      {serverNote ? (
        <p className={`mt-2 text-[11px] leading-snug ${backfill?.status === 'failed' ? 'text-red-700 dark:text-red-300' : 'text-amber-900 dark:text-amber-100/90'}`}>
          {serverNote}
        </p>
      ) : null}
      {message ? (
        <p className={`mt-2 text-[11px] leading-snug ${messageIsError ? 'text-red-700 dark:text-red-300' : 'text-amber-900 dark:text-amber-100/90'}`}>
          {message}
        </p>
      ) : null}
    </div>
  )
}

function ScanResultsSummary({ detail }) {
  if (!detail) return null
  const byProvider = detail.by_provider && typeof detail.by_provider === 'object' ? detail.by_provider : {}
  const entries = Object.entries(byProvider).sort(([a], [b]) =>
    providerDisplayName(a).localeCompare(providerDisplayName(b), 'es'),
  )
  return (
    <div className="space-y-3">
      <div className="grid sm:grid-cols-3 gap-3">
        <div className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-3">
          <p className="text-[10px] uppercase tracking-wide text-crece-muted mb-1">Visibilidad</p>
          <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
            {detail.visibility_pct != null ? `${detail.visibility_pct}%` : '—'}
          </p>
        </div>
        <div className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-3">
          <p className="text-[10px] uppercase tracking-wide text-crece-muted mb-1">Prompts con mención</p>
          <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
            {detail.prompts_with_mention != null && detail.total_prompts != null
              ? `${detail.prompts_with_mention}/${detail.total_prompts}`
              : '—'}
          </p>
        </div>
        <div className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-3">
          <p className="text-[10px] uppercase tracking-wide text-crece-muted mb-1">Posición promedio</p>
          <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
            {detail.avg_position != null ? detail.avg_position : '—'}
          </p>
        </div>
      </div>
      <div>
        <p className="text-xs font-semibold text-crece-muted mb-2">Apariciones por LLM</p>
        {entries.length === 0 ? (
          <p className="text-xs text-crece-muted">Sin datos por proveedor para este análisis.</p>
        ) : (
          <ul className="text-xs space-y-1.5 bg-white dark:bg-zinc-900 border border-black/10 dark:border-white/10 rounded-lg p-3">
            {entries.map(([provider, row]) => {
              const mentioned = row?.mentioned ?? 0
              const total = row?.total ?? 0
              const vis = row?.visibility_pct
              return (
                <li
                  key={provider}
                  className="flex flex-wrap items-baseline justify-between gap-2 border-b border-black/5 dark:border-white/5 pb-1.5 last:border-0 last:pb-0"
                >
                  <span className="font-medium text-crece-ink dark:text-zinc-200">
                    {providerDisplayName(provider)}
                  </span>
                  <span className="tabular-nums text-crece-muted">
                    {mentioned}/{total} apariciones
                    {vis != null ? (
                      <span className="ml-2 font-semibold text-crece-ink dark:text-zinc-200">{vis}%</span>
                    ) : null}
                  </span>
                </li>
              )
            })}
          </ul>
        )}
      </div>
      <div>
        <p className="text-xs font-semibold text-crece-muted mb-2">Prompts</p>
        {Array.isArray(detail.prompts) && detail.prompts.length > 0 ? (
          <ul className="text-xs space-y-1.5 bg-white dark:bg-zinc-900 border border-black/10 dark:border-white/10 rounded-lg p-3">
            {detail.prompts.map((row, idx) => (
              <li
                key={row.prompt_id || `prompt-${idx}`}
                className="flex items-start justify-between gap-3 border-b border-black/5 dark:border-white/5 pb-1.5 last:border-0 last:pb-0"
              >
                <span className="min-w-0 flex-1 text-crece-ink dark:text-zinc-200 leading-snug">
                  {row.prompt_text?.trim() || `Prompt ${idx + 1}`}
                </span>
                <span className="shrink-0 tabular-nums font-semibold text-crece-ink dark:text-zinc-100">
                  {row.visibility_pct != null ? `${row.visibility_pct}%` : '—'}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-crece-muted">Sin prompts listados para este análisis.</p>
        )}
      </div>
      {detail.source === 'daily_cron' ? (
        <p className="text-[11px] text-amber-800 dark:text-amber-200/90 bg-amber-500/15 rounded-lg px-3 py-1.5">
          Análisis automático (cron semanal).
        </p>
      ) : null}
    </div>
  )
}

function CostBreakdown({ apiCosts }) {
  if (!apiCosts || typeof apiCosts !== 'object') return null
  const cl = apiCosts.cloro || {}
  const oa = apiCosts.openai || {}
  const dfs = apiCosts.dataforseo || {}
  const rs = apiCosts.resend || {}
  const ah = apiCosts.ahrefs || {}
  const dfsLines = [
    `SERP ${dfs.serp_requests ?? 0} · on-page ${dfs.onpage_requests ?? 0} · otro ${dfs.other_requests ?? 0}`,
    dfs.usd_source === 'dataforseo_api_tasks_cost' && dfs.api_cost_sum != null
      ? `Suma cost API (tasks) $${Number(dfs.api_cost_sum).toFixed(4)}`
      : null,
  ].filter(Boolean)
  const rows = [
    ['Cloro', cl.usd, cl.successful_requests != null ? `${cl.successful_requests} req.` : null],
    ['OpenAI (gpt-4o-mini)', oa.usd, oa.input_tokens != null ? `${oa.input_tokens} in / ${oa.output_tokens || 0} out tok.` : null],
    ['DataForSEO', dfs.usd, dfsLines.join(' · ')],
    ['Resend', rs.usd, rs.emails_sent != null ? `${rs.emails_sent} email(s)` : null],
    [
      'Ahrefs',
      ah.usd,
      ah.http_requests != null
        ? `${ah.http_requests} req.${
            ah.credits_consumed_estimate != null ? ` · ~${ah.credits_consumed_estimate} cr.` : ''
          }`
        : null,
    ],
  ]
  return (
    <div>
      <p className="text-xs font-semibold text-crece-muted mb-2">Costo estimado por proveedor (USD)</p>
      <p className="text-[11px] text-crece-muted mb-2">{apiCosts.note || ''}</p>
      <ul className="text-xs space-y-1.5 bg-white dark:bg-zinc-900 border border-black/10 dark:border-white/10 rounded-lg p-3">
        {rows.map(([label, usd, detail]) => (
          <li key={label} className="flex flex-wrap justify-between gap-2 border-b border-black/5 dark:border-white/5 pb-1.5 last:border-0 last:pb-0">
            <span className="font-medium text-crece-ink dark:text-zinc-200">{label}</span>
            <span className="tabular-nums text-crece-muted">
              {formatUsdEstimate(usd)}
              {detail ? <span className="block text-[10px] text-crece-muted/90">{detail}</span> : null}
            </span>
          </li>
        ))}
        <li className="flex flex-wrap justify-between gap-2 pt-1 font-semibold text-crece-ink dark:text-zinc-100">
          <span>Total estimado</span>
          <span className="tabular-nums">{formatUsdEstimate(apiCosts.total_usd_estimate)}</span>
        </li>
      </ul>
      {oa.verify_hint ? <p className="text-[10px] text-crece-muted mt-2 leading-snug">{oa.verify_hint}</p> : null}
    </div>
  )
}

const statusLabel = {
  running: 'En curso',
  queued: 'En cola',
  completed: 'Completado',
  failed: 'Fallido',
}

const PROMPT_EVENT_LABELS = {
  'scan.append_prompt_started': 'Agregó 1 prompt (análisis parcial, sin scan nuevo)',
  'scan.append_prompts_started': 'Agregó prompts (análisis parcial, sin scan nuevo)',
  'scan.append_prompt_completed': 'Append de prompt(s) completado',
  'scan.prompts_configured': 'Agregó prompts en configuración (sin análisis nuevo)',
  'scan.perplexity_backfill_started': 'Completó Perplexity en este análisis (inicio)',
  'scan.perplexity_backfill_completed': 'Perplexity en este análisis (fin)',
}

function promptEventLabel(action) {
  return PROMPT_EVENT_LABELS[action] || action || '—'
}

function scanRowMatchesSearch(row, q) {
  const needle = String(q || '').trim().toLowerCase()
  if (!needle) return true
  if (!row) return false
  return `${row.owner_email || ''} ${row.brand_url || ''}`.toLowerCase().includes(needle)
}

function PromptActivityList({ events, emptyText = 'Sin eventos de prompts para este análisis.' }) {
  if (!Array.isArray(events) || events.length === 0) {
    return <p className="text-xs text-crece-muted">{emptyText}</p>
  }
  return (
    <ul className="text-xs space-y-2 bg-white dark:bg-zinc-900 border border-black/10 dark:border-white/10 rounded-lg p-3 max-h-48 overflow-y-auto">
      {events.map((ev, idx) => (
        <li
          key={`${ev.created_at || ''}-${ev.action || ''}-${idx}`}
          className="border-b border-black/5 dark:border-white/5 pb-2 last:border-0 last:pb-0"
        >
          <span className="text-crece-muted whitespace-nowrap">{ev.created_at ? formatDate(ev.created_at) : '—'}</span>
          <span className="ml-2 font-medium text-crece-ink dark:text-zinc-200">{promptEventLabel(ev.action)}</span>
          {ev.detail && typeof ev.detail.count === 'number' ? (
            <span className="ml-2 text-crece-muted">· {ev.detail.count} prompt(s)</span>
          ) : null}
          {Array.isArray(ev.detail?.prompt_ids) && ev.detail.prompt_ids.length ? (
            <pre className="mt-1 text-[10px] leading-snug overflow-x-auto bg-black/5 dark:bg-white/5 p-2 rounded">
              {JSON.stringify(ev.detail.prompt_ids, null, 0)}
            </pre>
          ) : ev.detail?.prompt_id ? (
            <pre className="mt-1 text-[10px] leading-snug overflow-x-auto bg-black/5 dark:bg-white/5 p-2 rounded">
              {String(ev.detail.prompt_id)}
            </pre>
          ) : null}
        </li>
      ))}
    </ul>
  )
}

function queueWorkerPhaseLabel(phase) {
  if (phase === 'finalizing') return 'Finalizando (fuentes)'
  if (phase === 'running') return 'En ejecución'
  return 'Ocupando worker'
}

const cloroTaskStatusLabel = {
  PENDING_SUBMIT: 'Por enviar',
  QUEUED: 'Cola Cloro',
  PROCESSING: 'Procesando',
  COMPLETED: 'Completada',
  FAILED: 'Fallida',
  SUBMIT_FAILED: 'Envío fallido',
  POLL_ERROR: 'Error polling',
  TASK_TIMEOUT: 'Timeout tarea',
}

function cloroTaskStatusClass(status) {
  const s = String(status || '').toUpperCase()
  if (s === 'COMPLETED') return 'text-green-700 dark:text-green-400'
  if (s === 'QUEUED' || s === 'PROCESSING' || s === 'PENDING_SUBMIT') return 'text-amber-700 dark:text-amber-300'
  return 'text-red-600 dark:text-red-400'
}

function CloroAsyncQueuePanel({ payload }) {
  if (!payload) return null
  const org = payload.org_queue || {}
  const orgOk = org.ok === true
  const conc = org.concurrency
  const breakdown = Array.isArray(org.priorityBreakdown) ? org.priorityBreakdown : []
  const active = Array.isArray(payload.active_scans) ? payload.active_scans : []

  return (
    <div className="mb-8">
      <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100 mb-1">Cola Cloro (async)</h2>
      <p className="text-xs text-crece-muted mb-3 max-w-3xl leading-relaxed">
        {payload.notice || ''}{' '}
        <span className="font-medium text-crece-ink dark:text-zinc-300">
          modo {payload.cloro_transport_mode || (payload.cloro_use_async ? 'async' : 'sync')}
        </span>
        . Org-wide vía <code className="text-[10px] bg-black/5 dark:bg-white/10 px-1 rounded">GET /v1/async/status</code>
        ; por scan se actualiza al encolar y en cada ronda de polling.
      </p>

      <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
        <div className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-3">
          <p className="text-[10px] uppercase tracking-wide text-crece-muted mb-1">En cola (org)</p>
          <p className="text-xl font-bold tabular-nums">{orgOk ? org.queuedTasks ?? '—' : '—'}</p>
        </div>
        <div className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-3">
          <p className="text-[10px] uppercase tracking-wide text-crece-muted mb-1">Procesando (org)</p>
          <p className="text-xl font-bold tabular-nums">{orgOk ? org.processingTasks ?? '—' : '—'}</p>
        </div>
        <div className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-3">
          <p className="text-[10px] uppercase tracking-wide text-crece-muted mb-1">Concurrencia</p>
          <p className="text-xl font-bold tabular-nums">
            {conc ? `${conc.used ?? '?'}/${conc.max ?? '?'}` : orgOk ? '—' : 'N/D'}
          </p>
        </div>
        <div className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-3">
          <p className="text-[10px] uppercase tracking-wide text-crece-muted mb-1">Prioridades en cola</p>
          <p className="text-xs text-crece-muted leading-snug">
            {breakdown.length
              ? breakdown.map((b) => `P${b.priority}: ${b.count}`).join(' · ')
              : orgOk
                ? 'Vacío'
                : org.error || 'Sin datos'}
          </p>
        </div>
      </div>

      {Array.isArray(payload.org_alerts) && payload.org_alerts.length > 0 ? (
        <ul className="mb-3 text-xs text-amber-800 dark:text-amber-200/95 space-y-1">
          {payload.org_alerts.map((msg) => (
            <li key={msg} className="rounded-lg bg-amber-500/15 px-3 py-1.5">
              {msg}
            </li>
          ))}
        </ul>
      ) : null}

      {active.length === 0 ? (
        <p className="text-sm text-crece-muted mb-2">Ningún análisis con tareas Cloro async visibles ahora.</p>
      ) : (
        active.map((row) => {
          const ca = row.cloro_async || {}
          const tasks = Array.isArray(ca.tasks) ? ca.tasks : []
          const counts = ca.counts || {}
          return (
            <div
              key={row.scan_id}
              className="mb-4 rounded-xl border border-violet-500/25 dark:border-violet-400/20 bg-violet-500/5 dark:bg-violet-500/10 overflow-hidden"
            >
              <div className="px-3 py-2 border-b border-violet-500/15 flex flex-wrap gap-2 items-center justify-between text-xs">
                <span className="font-semibold text-crece-ink dark:text-zinc-100">
                  Scan {row.scan_id?.slice(0, 8)}…
                  {row.live_in_memory ? (
                    <span className="ml-2 font-normal text-violet-700 dark:text-violet-300">en vivo</span>
                  ) : (
                    <span className="ml-2 font-normal text-crece-muted">snapshot BD</span>
                  )}
                </span>
                <span className="text-crece-muted">
                  {row.owner_email || '—'} · {row.brand_url || '—'}
                </span>
                <span className="tabular-nums text-crece-muted">
                  {counts.completed ?? 0}/{counts.total ?? tasks.length} OK · cola {counts.queued ?? 0} · proc.{' '}
                  {counts.processing ?? 0} · fallos {counts.failed ?? 0}
                </span>
              </div>
              {tasks.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs min-w-[640px]">
                    <thead className="text-[10px] uppercase tracking-wide text-crece-muted border-b border-violet-500/10">
                      <tr>
                        <th className="px-3 py-1.5">Proveedor</th>
                        <th className="px-3 py-1.5">Run</th>
                        <th className="px-3 py-1.5">Estado</th>
                        <th className="px-3 py-1.5">Task ID</th>
                        <th className="px-3 py-1.5">X-Request-Id</th>
                        <th className="px-3 py-1.5">Prompt</th>
                      </tr>
                    </thead>
                    <tbody>
                      {tasks.map((t) => (
                        <tr key={`${t.provider}-${t.run_index}-${t.task_id || t.idempotency_key}`} className="border-b border-violet-500/5 last:border-0">
                          <td className="px-3 py-1.5 font-medium">{t.provider}</td>
                          <td className="px-3 py-1.5 tabular-nums">{t.run_index}</td>
                          <td className={`px-3 py-1.5 font-semibold ${cloroTaskStatusClass(t.status)}`}>
                            {cloroTaskStatusLabel[String(t.status || '').toUpperCase()] || t.status || '—'}
                            {t.error ? (
                              <span className="block font-normal text-[10px] text-red-600/90 dark:text-red-400/90 truncate max-w-[140px]">
                                {t.error}
                              </span>
                            ) : null}
                          </td>
                          <td className="px-3 py-1.5 font-mono text-[10px]" title={t.task_id || undefined}>
                            {t.task_id ? `${String(t.task_id).slice(0, 8)}…` : '—'}
                          </td>
                          <td className="px-3 py-1.5 font-mono text-[10px]" title={t.cloro_request_id || undefined}>
                            {t.cloro_request_id ? `${String(t.cloro_request_id).slice(0, 8)}…` : '—'}
                          </td>
                          <td className="px-3 py-1.5 text-crece-muted max-w-[240px] truncate" title={t.prompt_preview}>
                            {t.prompt_preview || '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          )
        })
      )}
      <p className="text-[10px] text-crece-muted">Actualizado: {formatDate(payload.as_of)}</p>
    </div>
  )
}

export default function AdminActivity() {
  const { user } = useOutletContext() || {}
  const [tab, setTab] = useState(initialActivityTab)
  const [items, setItems] = useState([])
  const [notice, setNotice] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [expandedId, setExpandedId] = useState(null)
  const [detailById, setDetailById] = useState({})
  const [detailLoading, setDetailLoading] = useState(null)
  const [detailErr, setDetailErr] = useState(null)
  const [queuePayload, setQueuePayload] = useState(null)
  const [cloroAsyncPayload, setCloroAsyncPayload] = useState(null)
  const [reconcileBusy, setReconcileBusy] = useState(false)
  const [cancelBusyId, setCancelBusyId] = useState(null)
  const [queueActionMsg, setQueueActionMsg] = useState('')
  const [queueActionErr, setQueueActionErr] = useState('')
  const [backfillBusyId, setBackfillBusyId] = useState(null)
  const [backfillNote, setBackfillNote] = useState({ scanId: '', message: '', error: false })
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')

  const limit = 40

  const load = (opts = {}) => {
    const quiet = Boolean(opts.quiet)
    const q = opts.q !== undefined ? opts.q : search
    if (!quiet) {
      setLoading(true)
    }
    setError('')
    Promise.all([
      adminActivityScans({ limit, offset, q }),
      adminScanQueue().catch(() => null),
      adminCloroAsyncQueue().catch(() => null),
    ])
      .then(([d, q, cloro]) => {
        setItems(d.items || [])
        setNotice(d.notice || '')
        setQueuePayload(q)
        setCloroAsyncPayload(cloro)
      })
      .catch((e) => setError(e.message || 'Error'))
      .finally(() => {
        if (!quiet) setLoading(false)
      })
  }

  useEffect(() => {
    if (!user?.is_platform_admin) return
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [offset, search, user?.is_platform_admin])

  useEffect(() => {
    if (!user?.is_platform_admin) return
    const id = window.setInterval(() => {
      adminCloroAsyncQueue()
        .then(setCloroAsyncPayload)
        .catch(() => {})
    }, 8000)
    return () => window.clearInterval(id)
  }, [user?.is_platform_admin])

  const toggleDetail = async (scanId) => {
    if (expandedId === scanId) {
      setExpandedId(null)
      setDetailErr(null)
      return
    }
    setExpandedId(scanId)
    setDetailErr(null)
    if (detailById[scanId]) return
    setDetailLoading(scanId)
    try {
      const d = await adminScanDetail(scanId)
      setDetailById((prev) => ({ ...prev, [scanId]: d }))
    } catch (e) {
      setDetailErr(e.message || 'No se pudo cargar el detalle')
    } finally {
      setDetailLoading(null)
    }
  }

  const copyId = (id) => {
    void navigator.clipboard?.writeText(id)
  }

  const runPerplexityBackfill = async (scanId) => {
    if (!scanId || backfillBusyId) return
    const ok = window.confirm(
      'Esto consulta Perplexity para los prompts de este análisis y guarda las respuestas aquí. ChatGPT, AI Overview, Gemini y el resto quedan igual. No se crea un análisis nuevo.',
    )
    if (!ok) return
    setBackfillBusyId(scanId)
    setBackfillNote({ scanId, message: '', error: false })
    try {
      const out = await adminBackfillScanPerplexity(scanId)
      const n = out?.tasks ?? out?.prompts
      setBackfillNote({
        scanId,
        error: false,
        message: n
          ? `Perplexity se está completando en este análisis (${n} consultas). Puede tardar varios minutos. Actualiza para ver el resultado.`
          : 'Perplexity se está completando en este análisis. Puede tardar varios minutos. Actualiza para ver el resultado.',
      })
      const d = await adminScanDetail(scanId)
      setDetailById((prev) => ({ ...prev, [scanId]: d }))
      if (d?.provider_backfill?.status === 'completed' || d?.provider_backfill?.status === 'failed') {
        setBackfillNote({ scanId, message: '', error: false })
      }
    } catch (e) {
      setBackfillNote({
        scanId,
        error: true,
        message: e?.message || 'No se pudo completar Perplexity',
      })
    } finally {
      setBackfillBusyId(null)
    }
  }

  if (!user?.is_platform_admin) {
    return <Navigate to="/dashboard" replace />
  }

  const runningVisible =
    queuePayload?.running && scanRowMatchesSearch(queuePayload.running, search) ? queuePayload.running : null
  const queuedVisible = (queuePayload?.queued || []).filter((row) => scanRowMatchesSearch(row, search))

  return (
    <div className="w-full max-w-6xl mx-auto">
      <div className="flex flex-wrap items-center gap-3 mb-6">
        <Link to="/perfil" className="text-sm text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100">
          ← Perfil
        </Link>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Link
            to="/admin/registro"
            className="inline-flex items-center rounded-xl border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 px-3 py-1.5 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800"
          >
            System log
          </Link>
          <Link
            to="/admin/mcp"
            className="inline-flex items-center rounded-xl border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 px-3 py-1.5 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800"
          >
            MCP
          </Link>
        </div>
      </div>
      <h1 className="text-2xl sm:text-3xl font-bold text-crece-ink tracking-tight mb-1">Actividad y análisis</h1>
      <p className="text-sm text-crece-muted mb-2">
        Resumen por usuario y marca. Abrí un análisis para ver visibilidad y apariciones por LLM. El registro técnico
        del sistema está en <strong className="text-crece-ink dark:text-zinc-200">System log</strong>.
      </p>
      <div className="mb-5 flex flex-wrap gap-1 rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-1 w-fit" role="tablist">
        {ACTIVITY_TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => {
              setTab(t.id)
              try {
                const u = new URL(window.location.href)
                if (t.id === 'scans') u.searchParams.delete('tab')
                else u.searchParams.set('tab', t.id)
                window.history.replaceState({}, '', u)
              } catch {
                /* noop */
              }
            }}
            className={`rounded-lg px-3 py-1.5 text-sm font-semibold ${
              tab === t.id ? 'bg-crece-mint text-zinc-950' : 'text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'emails' ? (
        <AdminEmailStats />
      ) : tab === 'metrics' ? (
        <AdminBusinessMetrics />
      ) : tab === 'referidos' ? (
        <AdminReferrals embedded />
      ) : (
        <>
      {notice ? (
        <p className="text-xs text-amber-800 dark:text-amber-200/90 bg-amber-500/15 rounded-lg px-3 py-2 mb-4">{notice}</p>
      ) : null}

      <p className="text-xs text-crece-muted mb-3">
        ¿Problemas de login en el celular? En el repo del proyecto abrí{' '}
        <code className="text-[11px] bg-black/5 dark:bg-white/10 px-1 rounded">docs/DEBUG_MOVIL_LOGIN.md</code>
        (Chrome remoto, parámetros <code className="text-[11px]">?error=</code> en la URL, logs en Render).
      </p>

      <button
        type="button"
        onClick={() => {
          setQueueActionMsg('')
          setQueueActionErr('')
          load()
        }}
        className="mb-4 rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950"
      >
        Actualizar
      </button>

      {queuePayload ? (
        <div className="mb-6">
          <div className="flex flex-wrap items-start gap-3 mb-3">
            <button
              type="button"
              disabled={reconcileBusy}
              onClick={async () => {
                setReconcileBusy(true)
                setQueueActionErr('')
                setQueueActionMsg('')
                try {
                  const r = await adminScanQueueReconcile()
                  setQueuePayload({
                    running: r.running,
                    queued: r.queued,
                    queued_count: r.queued_count,
                    as_of: r.as_of,
                  })
                  const n = Number(r.stale_abandoned_count) || 0
                  setQueueActionMsg(
                    n > 0
                      ? `Se marcaron ${n} análisis colgados como fallidos y se intentó avanzar la cola.`
                      : 'Cola revisada: no había scans bloqueados por tiempo (o la cola ya podía avanzar).',
                  )
                  load({ quiet: true })
                } catch (e) {
                  setQueueActionErr(e.message || 'Error al reconciliar')
                } finally {
                  setReconcileBusy(false)
                }
              }}
              className="rounded-xl bg-amber-500/90 px-4 py-2 text-sm font-semibold text-zinc-950 disabled:opacity-50 dark:bg-amber-400/90"
            >
              {reconcileBusy ? 'Procesando…' : 'Liberar cola atascada'}
            </button>
            <p className="text-xs text-crece-muted max-w-xl leading-relaxed">
              Si ves muchos &quot;Esperando&quot; pero nadie en ejecución, suele haber un scan en{' '}
              <code className="text-[10px] bg-black/5 dark:bg-white/10 px-1 rounded">finalizing</code> colgado o un{' '}
              <code className="text-[10px] bg-black/5 dark:bg-white/10 px-1 rounded">running</code> sin hilo. Este botón
              aplica los mismos timeouts que el servidor (<code className="text-[10px]">SCAN_STALE_*</code>) y reintenta
              arrancar el siguiente.
            </p>
          </div>
          {queueActionMsg ? (
            <p className="text-xs text-green-800 dark:text-green-300/95 mb-2">{queueActionMsg}</p>
          ) : null}
          {queueActionErr ? <p className="text-xs text-red-600 dark:text-red-400 mb-2">{queueActionErr}</p> : null}
          <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900">
            <table className="w-full text-left text-sm min-w-[720px]">
              <thead className="border-b border-black/10 dark:border-white/10 text-xs uppercase tracking-wide text-crece-muted">
                <tr>
                  <th className="px-3 py-2 font-semibold">Orden</th>
                  <th className="px-3 py-2 font-semibold">Estado</th>
                  <th className="px-3 py-2 font-semibold">Usuario</th>
                  <th className="px-3 py-2 font-semibold">Marca</th>
                  <th className="px-3 py-2 font-semibold">ID</th>
                  <th className="px-3 py-2 font-semibold">Listo desde</th>
                  <th className="px-3 py-2 font-semibold">Acción</th>
                </tr>
              </thead>
              <tbody>
                {runningVisible ? (
                  <tr className="border-b border-black/5 dark:border-white/10">
                    <td className="px-3 py-2 font-semibold tabular-nums">0</td>
                    <td className="px-3 py-2">{queueWorkerPhaseLabel(runningVisible.phase)}</td>
                    <td className="px-3 py-2 break-all text-xs max-w-[200px]">{runningVisible.owner_email}</td>
                    <td className="px-3 py-2 break-all text-xs max-w-[200px]">{runningVisible.brand_url || '—'}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{runningVisible.scan_id?.slice(0, 8)}…</td>
                    <td className="px-3 py-2 text-xs text-crece-muted whitespace-nowrap">
                      {formatDate(runningVisible.run_started_at || runningVisible.started_at)}
                    </td>
                    <td className="px-3 py-2">
                      <button
                        type="button"
                        disabled={cancelBusyId === `blocking:${runningVisible.scan_id}`}
                        onClick={async () => {
                          const rid = runningVisible.scan_id
                          if (
                            !window.confirm(
                              '¿Forzar detención de este análisis? Quedará marcado como fallido y se intentará arrancar el siguiente en cola. Si el servidor sigue llamando a modelos, puede tardar unos minutos hasta que el hilo lea el cambio; no corta la red al instante.',
                            )
                          ) {
                            return
                          }
                          setCancelBusyId(`blocking:${rid}`)
                          setQueueActionErr('')
                          setQueueActionMsg('')
                          try {
                            await adminScanQueueCancelBlocking(rid)
                            setQueueActionMsg('Análisis marcado como fallido; cola reintentada.')
                            const q = await adminScanQueue()
                            setQueuePayload({
                              running: q.running,
                              queued: q.queued,
                              queued_count: q.queued_count,
                              as_of: q.as_of,
                            })
                            load({ quiet: true })
                          } catch (e) {
                            setQueueActionErr(e.message || 'No se pudo forzar la detención')
                          } finally {
                            setCancelBusyId(null)
                          }
                        }}
                        className="text-xs font-semibold text-amber-700 hover:underline dark:text-amber-300 disabled:opacity-50"
                      >
                        {cancelBusyId === `blocking:${runningVisible.scan_id}`
                          ? 'Procesando…'
                          : 'Forzar detención'}
                      </button>
                    </td>
                  </tr>
                ) : (
                  <tr className="border-b border-black/5 dark:border-white/10">
                    <td className="px-3 py-2 text-crece-muted" colSpan={7}>
                      {search
                        ? 'Ningún análisis en ejecución coincide con la búsqueda.'
                        : 'Nadie en ejecución (ni running ni finalizing).'}
                    </td>
                  </tr>
                )}
                {queuedVisible.map((row) => (
                  <tr key={row.scan_id} className="border-b border-black/5 dark:border-white/10 last:border-0">
                    <td className="px-3 py-2 font-semibold tabular-nums">{row.position}</td>
                    <td className="px-3 py-2">Esperando</td>
                    <td className="px-3 py-2 break-all text-xs max-w-[200px]">{row.owner_email}</td>
                    <td className="px-3 py-2 break-all text-xs max-w-[200px]">{row.brand_url || '—'}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{row.scan_id?.slice(0, 8)}…</td>
                    <td className="px-3 py-2 text-xs text-crece-muted whitespace-nowrap">
                      {formatDate(row.queue_ready_at || row.started_at)}
                    </td>
                    <td className="px-3 py-2">
                      <button
                        type="button"
                        disabled={cancelBusyId === row.scan_id}
                        onClick={async () => {
                          if (
                            !window.confirm(
                              '¿Quitar este análisis de la cola? Quedará marcado como fallido (cancelado por admin).',
                            )
                          ) {
                            return
                          }
                          setCancelBusyId(row.scan_id)
                          setQueueActionErr('')
                          setQueueActionMsg('')
                          try {
                            await adminScanQueueCancelQueued(row.scan_id)
                            const q = await adminScanQueue()
                            setQueuePayload(q)
                            setQueueActionMsg('Análisis quitado de la cola.')
                            load({ quiet: true })
                          } catch (e) {
                            setQueueActionErr(e.message || 'No se pudo quitar')
                          } finally {
                            setCancelBusyId(null)
                          }
                        }}
                        className="text-xs font-semibold text-amber-800 hover:underline dark:text-amber-200 disabled:opacity-40"
                      >
                        {cancelBusyId === row.scan_id ? '…' : 'Quitar de cola'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      <CloroAsyncQueuePanel payload={cloroAsyncPayload} />

      {error ? <p className="text-sm text-red-600 dark:text-red-400 mb-4">{error}</p> : null}
      {loading ? <LoadingQuipRotator className="text-crece-muted text-sm" intervalMs={3000} /> : null}

      {!loading && !error && (
        <div className="space-y-2">
          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              const next = searchInput.trim()
              setOffset(0)
              setSearch(next)
            }}
          >
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Buscar por web, marca o mail"
              aria-label="Buscar análisis por web, marca o mail"
              className="min-w-[16rem] flex-1 rounded-xl border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 px-3 py-2 text-sm text-crece-ink dark:text-zinc-100"
            />
            <button type="submit" className="rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950">
              Buscar
            </button>
            {search ? (
              <button
                type="button"
                onClick={() => {
                  setSearchInput('')
                  setOffset(0)
                  setSearch('')
                }}
                className="rounded-xl px-3 py-2 text-sm font-medium text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100"
              >
                Limpiar
              </button>
            ) : null}
          </form>
          <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900">
            <table className="w-full text-left text-sm min-w-[900px]">
              <thead className="border-b border-black/10 dark:border-white/10 text-crece-muted">
                <tr>
                  <th className="p-2 font-medium">Detalle</th>
                  <th className="p-2 font-medium">ID</th>
                  <th
                    className="p-2 font-medium"
                    title="Hora en que arrancó la ejecución (Cloro). Si sigue en cola o es antiguo sin run_started_at, se muestra el encolado."
                  >
                    Inicio
                  </th>
                  <th className="p-2 font-medium">Duración</th>
                  <th className="p-2 font-medium">Estado</th>
                  <th className="p-2 font-medium">Visib.</th>
                  <th className="p-2 font-medium">Prompts</th>
                  <th
                    className="p-2 font-medium whitespace-nowrap"
                    title="Suma estimada en USD (Cloro, OpenAI, DataForSEO, Resend, Ahrefs); ver detalle."
                  >
                    Costo (est.)
                  </th>
                  <th className="p-2 font-medium">País</th>
                  <th className="p-2 font-medium">Usuario</th>
                  <th className="p-2 font-medium">Marca</th>
                  <th className="p-2 font-medium">Extras</th>
                  <th className="p-2 font-medium">Error</th>
                </tr>
              </thead>
              <tbody>
                {items.map((row) => (
                  <Fragment key={row.scan_id}>
                    <tr className="border-b border-black/5 dark:border-white/5 align-top">
                      <td className="p-2">
                        <button
                          type="button"
                          onClick={() => toggleDetail(row.scan_id)}
                          className="text-xs font-semibold text-crece-mint-hover hover:underline"
                        >
                          {expandedId === row.scan_id ? 'Cerrar' : 'Ver'}
                        </button>
                      </td>
                      <td className="p-2 font-mono text-[11px]">
                        <span title={row.scan_id}>{row.scan_id?.slice(0, 8)}…</span>
                        <button
                          type="button"
                          title="Copiar ID completo"
                          onClick={() => copyId(row.scan_id)}
                          className="ml-1 text-crece-muted hover:text-crece-ink"
                        >
                          📋
                        </button>
                      </td>
                      <td
                        className="p-2 whitespace-nowrap text-crece-muted text-xs"
                        title={
                          row.run_started_at && row.started_at && row.run_started_at !== row.started_at
                            ? `Encolado: ${formatDate(row.started_at)} · Ejecución: ${formatDate(row.run_started_at)}`
                            : row.run_started_at
                              ? 'Inicio de ejecución (salida de cola)'
                              : row.started_at
                                ? 'Registro / encolado (sin run_started_at aún o análisis previo a ese campo)'
                                : undefined
                        }
                      >
                        {formatDate(row.run_started_at || row.started_at)}
                      </td>
                      <td className="p-2 text-xs">{formatDuration(row.duration_seconds)}</td>
                      <td className="p-2 text-xs">{statusLabel[row.status] || row.status}</td>
                      <td className="p-2 text-xs">{row.visibility_pct != null ? `${row.visibility_pct}%` : '—'}</td>
                      <td className="p-2 text-xs whitespace-nowrap">
                        {row.prompts_with_mention != null && row.total_prompts != null
                          ? `${row.prompts_with_mention}/${row.total_prompts}`
                          : '—'}
                      </td>
                      <td className="p-2 text-xs tabular-nums whitespace-nowrap" title="USD estimado (ver detalle)">
                        {formatUsdEstimate(row.api_costs_total_usd)}
                      </td>
                      <td className="p-2 text-xs">{row.country_iso || '—'}</td>
                      <td className="p-2 break-all max-w-[140px] text-[11px]">{row.owner_email}</td>
                      <td className="p-2 break-all max-w-[160px] text-[11px]">{row.brand_url || '—'}</td>
                      <td className="p-2 text-[10px] text-crece-muted max-w-[140px]">
                        {row.competitor_count != null ? `${row.competitor_count} comp.` : '—'}
                        <br />
                        {row.has_geo_cache ? 'GEO ✓' : ''}
                        {row.has_sources_cache ? ' Fuentes ✓' : ''}
                        {Array.isArray(row.prompt_activity) && row.prompt_activity.length > 0 ? (
                          <span
                            className="block mt-1 text-violet-700 dark:text-violet-300 font-medium"
                            title={row.prompt_activity.map((e) => promptEventLabel(e.action)).join(' · ')}
                          >
                            {row.prompt_activity.length} evt. prompt(s)
                          </span>
                        ) : null}
                      </td>
                      <td className="p-2 text-[11px] text-red-600 dark:text-red-400 max-w-[120px]">
                        {row.error_preview || '—'}
                      </td>
                    </tr>
                    {expandedId === row.scan_id ? (
                      <tr className="bg-gray-50/80 dark:bg-zinc-800/50">
                        <td colSpan={13} className="p-4 border-b border-black/10 dark:border-white/10">
                          {detailLoading === row.scan_id ? (
                            <LoadingQuipRotator className="text-sm text-crece-muted" intervalMs={2800} />
                          ) : detailErr ? (
                            <p className="text-sm text-red-600">{detailErr}</p>
                          ) : detailById[row.scan_id] ? (
                            <div className="space-y-4 text-sm">
                              <ScanResultsSummary detail={detailById[row.scan_id]} />
                              {row.status === 'completed' ? (
                                <PerplexityBackfillAction
                                  detail={detailById[row.scan_id]}
                                  busy={backfillBusyId === row.scan_id}
                                  message={backfillNote.scanId === row.scan_id ? backfillNote.message : ''}
                                  messageIsError={backfillNote.scanId === row.scan_id && backfillNote.error}
                                  onRun={() => runPerplexityBackfill(row.scan_id)}
                                />
                              ) : null}
                              {detailById[row.scan_id].api_costs ? (
                                <CostBreakdown apiCosts={detailById[row.scan_id].api_costs} />
                              ) : null}
                              <details className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900">
                                <summary className="cursor-pointer list-none px-3 py-2 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800 rounded-xl [&::-webkit-details-marker]:hidden">
                                  Detalle técnico
                                </summary>
                                <div className="space-y-3 border-t border-black/5 dark:border-white/5 p-3">
                                  <p className="font-mono text-xs break-all">
                                    <strong className="text-crece-ink dark:text-zinc-200">scan_id:</strong>{' '}
                                    {detailById[row.scan_id].scan_id}
                                  </p>
                                  <p className="text-xs text-crece-muted">{detailById[row.scan_id].notice}</p>
                                  <PhaseTimingsBreakdown
                                    phaseTimings={detailById[row.scan_id].phase_timings}
                                    durationSeconds={detailById[row.scan_id].duration_seconds}
                                  />
                                  {detailById[row.scan_id].analysis_prompt_text_preview ? (
                                    <div>
                                      <p className="text-xs font-semibold text-crece-muted mb-1">
                                        Prompt(s) del análisis (vista previa)
                                      </p>
                                      <pre className="text-xs bg-gray-50 dark:bg-zinc-950 border border-black/10 dark:border-white/10 rounded-lg p-3 overflow-x-auto whitespace-pre-wrap max-h-40">
                                        {detailById[row.scan_id].analysis_prompt_text_preview}
                                      </pre>
                                    </div>
                                  ) : null}
                                  <div>
                                    <p className="text-xs font-semibold text-crece-muted mb-1">
                                      Eventos de prompts (append o configuración sin análisis nuevo)
                                    </p>
                                    <PromptActivityList
                                      events={
                                        detailById[row.scan_id].append_prompt_activity?.length
                                          ? detailById[row.scan_id].append_prompt_activity
                                          : row.prompt_activity
                                      }
                                    />
                                  </div>
                                  {Array.isArray(detailById[row.scan_id].cloro_runs) &&
                                  detailById[row.scan_id].cloro_runs.length > 0 ? (
                                    <div>
                                      <p className="text-xs font-semibold text-crece-muted mb-1">
                                        Trazas Cloro (task_id / X-Request-Id)
                                      </p>
                                      <pre className="text-[10px] bg-gray-50 dark:bg-zinc-950 border border-black/10 dark:border-white/10 rounded-lg p-3 overflow-x-auto max-h-48">
                                        {JSON.stringify(detailById[row.scan_id].cloro_runs, null, 2)}
                                      </pre>
                                    </div>
                                  ) : null}
                                  <div>
                                    <p className="text-xs font-semibold text-crece-muted mb-1">
                                      Filas por proveedor (scan_results)
                                    </p>
                                    <pre className="text-xs bg-gray-50 dark:bg-zinc-950 border border-black/10 dark:border-white/10 rounded-lg p-3 overflow-x-auto">
                                      {JSON.stringify(detailById[row.scan_id].providers_breakdown || {}, null, 2)}
                                    </pre>
                                    <p className="text-xs text-crece-muted mt-1">
                                      Total filas: {detailById[row.scan_id].result_rows_total ?? '—'} · Claves
                                      citation_map: {detailById[row.scan_id].citation_map_keys_count ?? '—'} · Claves en
                                      summary: {(detailById[row.scan_id].summary_keys || []).join(', ') || '—'}
                                    </p>
                                  </div>
                                </div>
                              </details>
                            </div>
                          ) : null}
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                ))}
              </tbody>
            </table>
            {items.length === 0 ? (
              <p className="p-4 text-crece-muted text-sm">
                {search ? 'Ningún análisis coincide con esa búsqueda.' : 'Sin análisis registrados.'}
              </p>
            ) : null}
          </div>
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
        </>
      )}
    </div>
  )
}

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  adminEsEnExperimentExport,
  adminEsEnExperimentList,
  adminEsEnExperimentPreview,
  adminEsEnExperimentResume,
  adminEsEnExperimentStart,
  adminEsEnExperimentStatus,
  providerLabels,
} from '../api'
import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from '../constants/promptLimits.js'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'

const PROVIDER_OPTIONS = ['chatgpt', 'aioverview', 'gemini', 'perplexity']
const POLL_MS = 3000
const MAX_PAIRS = 150
const MAX_REPS = 20
const DEFAULT_REPS = 3

function countLines(text) {
  const normalized = String(text || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n')
  const lines = normalized.split('\n')
  while (lines.length && !lines[lines.length - 1].trim()) lines.pop()
  return lines.length
}

function formatEta(sec) {
  const n = Number(sec) || 0
  if (n <= 0) return '—'
  if (n < 60) return `~${n}s`
  const m = Math.round(n / 60)
  if (m < 60) return `~${m} min`
  const h = Math.floor(m / 60)
  const rem = m % 60
  return rem ? `~${h}h ${rem}m` : `~${h}h`
}

function formatEtaRange(low, high) {
  const a = Number(low) || 0
  const b = Number(high) || a
  if (!a) return '—'
  if (!b || b <= a) return formatEta(a)
  return `${formatEta(a)} – ${formatEta(b)}`
}

function formatJobWhen(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' })
  } catch {
    return iso
  }
}

function downloadBlob(filename, blob) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.rel = 'noopener'
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export default function AdminEsEnExperimentPanel() {
  const [promptsEs, setPromptsEs] = useState('')
  const [promptsEn, setPromptsEn] = useState('')
  const [providers, setProviders] = useState(() => new Set(PROVIDER_OPTIONS))
  const [repetitions, setRepetitions] = useState(DEFAULT_REPS)
  const [experimentLabel, setExperimentLabel] = useState('')
  const [preview, setPreview] = useState(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [job, setJob] = useState(null)
  const [savedJobs, setSavedJobs] = useState([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const pollRef = useRef(null)

  const esCount = countLines(promptsEs)
  const enCount = countLines(promptsEn)
  const lineMismatch = esCount > 0 && enCount > 0 && esCount !== enCount
  const repsValid = Number(repetitions) >= 1 && Number(repetitions) <= MAX_REPS
  const labelValid = experimentLabel.trim().length > 0
  const providersList = PROVIDER_OPTIONS.filter((p) => providers.has(p))
  const jobBusy = job && (job.status === 'running' || job.status === 'queued')
  const progress = job?.progress || {}
  const runs = job?.summary?.runs || job?.runs || []
  const canExport =
    job?.status === 'completed' &&
    Number(progress.pending || 0) === 0 &&
    Number(progress.total || 0) > 0 &&
    Number(progress.done || 0) >= Number(progress.total || 0)
  const canResume = job && (job.status === 'interrupted' || job.status === 'failed') && !jobBusy

  const stopPoll = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
  }, [])

  const refreshHistory = useCallback(() => {
    setHistoryLoading(true)
    setHistoryError('')
    adminEsEnExperimentList({ limit: 40 })
      .then((data) => setSavedJobs(data?.jobs || []))
      .catch((e) => {
        setSavedJobs([])
        setHistoryError(e.message || 'No se pudo cargar el historial')
      })
      .finally(() => setHistoryLoading(false))
  }, [])

  const pollJob = useCallback(
    (jobId) => {
      stopPoll()
      pollRef.current = setInterval(async () => {
        try {
          const data = await adminEsEnExperimentStatus(jobId)
          setJob(data)
          if (['completed', 'failed', 'interrupted'].includes(data.status)) {
            stopPoll()
            refreshHistory()
            if (data.status !== 'completed' && data.error) setError(data.error)
          }
        } catch (e) {
          setError(e.message || 'Error al consultar el job')
          stopPoll()
        }
      }, POLL_MS)
    },
    [stopPoll, refreshHistory],
  )

  useEffect(() => () => stopPoll(), [stopPoll])
  useEffect(() => {
    refreshHistory()
  }, [refreshHistory])

  const toggleProvider = (p) => {
    setProviders((prev) => {
      const next = new Set(prev)
      if (next.has(p)) next.delete(p)
      else next.add(p)
      return next
    })
  }

  const loadSavedJob = async (jobId) => {
    if (!jobId) return
    setError('')
    stopPoll()
    try {
      const data = await adminEsEnExperimentStatus(jobId)
      setJob(data)
      if (data.experiment_label) setExperimentLabel(data.experiment_label)
      if (data.repetitions != null) setRepetitions(data.repetitions)
      if (Array.isArray(data.providers)) setProviders(new Set(data.providers))
      if (Array.isArray(data.pairs)) {
        setPromptsEs(data.pairs.map((p) => p.es).join('\n'))
        setPromptsEn(data.pairs.map((p) => p.en).join('\n'))
      }
      if (data.status === 'running' || data.status === 'queued') pollJob(jobId)
    } catch (e) {
      setError(e.message || 'No se pudo cargar la corrida guardada')
    }
  }

  const handlePreview = async () => {
    if (lineMismatch || !esCount || !enCount || !repsValid || !labelValid || !providersList.length) return
    setBusy(true)
    setError('')
    setPreview(null)
    try {
      const data = await adminEsEnExperimentPreview({
        promptsEs,
        promptsEn,
        providers: providersList,
        repetitions: Number(repetitions),
        experimentLabel: experimentLabel.trim(),
      })
      setPreview(data)
      setConfirmOpen(true)
    } catch (e) {
      setError(e.message || 'No se pudo validar la corrida')
    } finally {
      setBusy(false)
    }
  }

  const handleConfirmStart = async () => {
    setBusy(true)
    setError('')
    stopPoll()
    try {
      const data = await adminEsEnExperimentStart({
        promptsEs,
        promptsEn,
        providers: providersList,
        repetitions: Number(repetitions),
        experimentLabel: experimentLabel.trim(),
      })
      setConfirmOpen(false)
      setJob(data)
      pollJob(data.job_id)
      refreshHistory()
    } catch (e) {
      setError(e.message || 'No se pudo iniciar el job')
    } finally {
      setBusy(false)
    }
  }

  const handleResume = async () => {
    if (!job?.job_id || !canResume) return
    setBusy(true)
    setError('')
    stopPoll()
    try {
      const data = await adminEsEnExperimentResume(job.job_id)
      setJob(data)
      pollJob(data.job_id)
      refreshHistory()
    } catch (e) {
      setError(e.message || 'No se pudo reanudar el job')
    } finally {
      setBusy(false)
    }
  }

  const handleExport = async () => {
    if (!job?.job_id || !canExport) return
    setBusy(true)
    setError('')
    try {
      const { blob, filename } = await adminEsEnExperimentExport(job.job_id)
      downloadBlob(filename, blob)
    } catch (e) {
      setError(e.message || 'No se pudo descargar el ZIP')
    } finally {
      setBusy(false)
    }
  }

  const statusLabel = useMemo(() => {
    if (!job) return null
    if (job.status === 'completed') {
      const failed = Number(job?.progress?.failed || 0)
      return failed > 0 ? `Completado (${failed} fallidas)` : 'Completado'
    }
    const map = {
      queued: 'En cola…',
      running: 'Ejecutando…',
      failed: 'Falló',
      interrupted: 'Interrumpido',
    }
    return map[job.status] || job.status
  }, [job])

  const pct = useMemo(() => {
    const total = Number(progress.total) || 0
    const ok = Number(progress.completed) || 0
    const failed = Number(progress.failed) || 0
    const done = Number(progress.done) || ok + failed
    if (!total) return 0
    return Math.min(100, Math.round((done / total) * 100))
  }, [progress])

  return (
    <section className="crece-card p-4 sm:p-6 space-y-4">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          Experimento ES vs EN
        </h2>
        <p className="text-sm text-crece-muted leading-relaxed">
          Misma intención en español e inglés (emparejados por línea). Corre contra los motores Cloro en
          sesión limpia, persiste resultados y exporta CSV crudos (sin análisis).
        </p>
        <p className="text-xs text-crece-muted">
          Localización: ES → España (ES), EN → EEUU (US). Máx. {MAX_PAIRS} pares · {ANALYSIS_PROMPT_MIN_LEN}–
          {ANALYSIS_PROMPT_MAX_LEN} caracteres por prompt.
        </p>
      </div>

      <div className="rounded-xl border border-gray-200/80 dark:border-white/10 bg-gray-50/50 dark:bg-zinc-800/30 p-3 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-crece-muted">
            Corridas guardadas
          </h3>
          <button
            type="button"
            onClick={refreshHistory}
            disabled={historyLoading || jobBusy}
            className="text-xs font-medium text-sky-800 hover:underline dark:text-emerald-400 disabled:opacity-50"
          >
            Actualizar lista
          </button>
        </div>
        {historyError ? (
          <p className="text-sm text-amber-700 dark:text-amber-300">{historyError}</p>
        ) : null}
        {historyLoading ? (
          <p className="text-sm text-crece-muted">Cargando historial…</p>
        ) : savedJobs.length === 0 ? (
          <p className="text-sm text-crece-muted">Aún no hay experimentos guardados.</p>
        ) : (
          <ul className="max-h-44 overflow-y-auto space-y-1.5 text-sm">
            {savedJobs.map((j) => {
              const active = job?.job_id === j.job_id
              return (
                <li key={j.job_id}>
                  <button
                    type="button"
                    onClick={() => void loadSavedJob(j.job_id)}
                    disabled={jobBusy && active}
                    className={`w-full text-left rounded-lg px-2.5 py-2 border transition ${
                      active
                        ? 'border-sky-300 bg-sky-50 dark:border-emerald-500/40 dark:bg-emerald-950/30'
                        : 'border-transparent hover:bg-white dark:hover:bg-zinc-800/80'
                    }`}
                  >
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                      <span className="font-medium text-crece-ink dark:text-zinc-100">
                        {j.experiment_label || 'sin-etiqueta'}
                      </span>
                      <span className="text-xs text-crece-muted tabular-nums">
                        {j.pair_count} pares · {j.task_count} llamadas
                      </span>
                      <span
                        className={
                          j.status === 'completed'
                            ? 'text-emerald-700 dark:text-emerald-400'
                            : j.status === 'failed' || j.status === 'interrupted'
                              ? 'text-red-700 dark:text-red-400'
                              : 'text-crece-muted'
                        }
                      >
                        {j.status === 'completed'
                          ? 'completado'
                          : j.status === 'running'
                            ? 'ejecutando'
                            : j.status === 'queued'
                              ? 'en cola'
                              : j.status === 'interrupted'
                                ? 'interrumpido'
                                : j.status === 'failed'
                                  ? 'falló'
                                  : j.status}
                      </span>
                    </span>
                    <span className="block text-xs text-crece-muted mt-0.5">
                      {formatJobWhen(j.finished_at || j.created_at)}
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div>
          <label htmlFor="es-en-prompts-es" className="block text-xs font-semibold text-crece-muted mb-1.5">
            Prompts en español ({esCount}/{MAX_PAIRS})
          </label>
          <textarea
            id="es-en-prompts-es"
            value={promptsEs}
            onChange={(e) => setPromptsEs(e.target.value)}
            rows={10}
            disabled={jobBusy || busy}
            placeholder={'Mejores dentistas en Madrid\nAgencias de marketing en Barcelona'}
            className="w-full rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm font-mono dark:bg-zinc-900 dark:border-white/15"
          />
        </div>
        <div>
          <label htmlFor="es-en-prompts-en" className="block text-xs font-semibold text-crece-muted mb-1.5">
            Prompts en inglés ({enCount}/{MAX_PAIRS})
          </label>
          <textarea
            id="es-en-prompts-en"
            value={promptsEn}
            onChange={(e) => setPromptsEn(e.target.value)}
            rows={10}
            disabled={jobBusy || busy}
            placeholder={'Best dentists in Madrid\nMarketing agencies in Barcelona'}
            className="w-full rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm font-mono dark:bg-zinc-900 dark:border-white/15"
          />
        </div>
      </div>

      {lineMismatch ? (
        <p className="text-sm text-red-600 dark:text-red-400">
          Las cajas no coinciden: ES tiene {esCount} líneas y EN tiene {enCount}. Emparejá por número de
          línea antes de ejecutar.
        </p>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <p className="block text-xs font-semibold text-crece-muted mb-1.5">Motores</p>
          <div className="flex flex-wrap gap-3">
            {PROVIDER_OPTIONS.map((p) => (
              <label key={p} className="inline-flex items-center gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  className="h-4 w-4 rounded border-gray-300 text-crece-mint focus:ring-crece-mint"
                  checked={providers.has(p)}
                  disabled={jobBusy || busy}
                  onChange={() => toggleProvider(p)}
                />
                <LlmProviderIcon provider={p} size={16} title={providerLabels[p]} />
                <span>{providerLabels[p] || p}</span>
              </label>
            ))}
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="es-en-reps" className="block text-xs font-semibold text-crece-muted mb-1.5">
              Repeticiones / prompt / motor
            </label>
            <input
              id="es-en-reps"
              type="number"
              min={1}
              max={MAX_REPS}
              value={repetitions}
              onChange={(e) => setRepetitions(e.target.value)}
              disabled={jobBusy || busy}
              className="w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm tabular-nums dark:bg-zinc-900 dark:border-white/15"
            />
          </div>
          <div>
            <label htmlFor="es-en-label" className="block text-xs font-semibold text-crece-muted mb-1.5">
              Etiqueta de la corrida
            </label>
            <input
              id="es-en-label"
              type="text"
              value={experimentLabel}
              onChange={(e) => setExperimentLabel(e.target.value)}
              disabled={jobBusy || busy}
              placeholder="oleada-1-dia-1"
              className="w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm dark:bg-zinc-900 dark:border-white/15"
            />
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={handlePreview}
          disabled={
            busy ||
            jobBusy ||
            lineMismatch ||
            !esCount ||
            !enCount ||
            !repsValid ||
            !labelValid ||
            !providersList.length
          }
          className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
        >
          {busy ? 'Validando…' : 'Revisar y ejecutar'}
        </button>
        {canResume ? (
          <button
            type="button"
            onClick={handleResume}
            disabled={busy}
            className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm font-semibold text-amber-900 dark:bg-amber-950/40 dark:border-amber-500/40 dark:text-amber-200"
          >
            Reanudar (salta completadas)
          </button>
        ) : null}
        {canExport ? (
          <button
            type="button"
            onClick={handleExport}
            disabled={busy}
            className="rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold dark:bg-zinc-900 dark:border-white/15"
          >
            Descargar CSV
          </button>
        ) : null}
        {statusLabel ? (
          <span className="text-xs font-medium text-crece-muted">{statusLabel}</span>
        ) : null}
      </div>

      {job && (jobBusy || progress.total) ? (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs tabular-nums text-crece-muted">
            <span>Ok: {progress.completed ?? 0}</span>
            <span>Fallidos: {progress.failed ?? 0}</span>
            <span>Pendientes: {progress.pending ?? 0}</span>
            <span>
              Avance: {(Number(progress.completed) || 0) + (Number(progress.failed) || 0)}/
              {progress.total ?? 0} ({pct}%)
            </span>
          </div>
          <div className="h-2 rounded-full bg-gray-200 dark:bg-zinc-700 overflow-hidden">
            <div
              className="h-full bg-crece-mint transition-all duration-300"
              style={{ width: `${pct}%` }}
            />
          </div>
          {job.status === 'completed' ? (
            <p className="text-xs text-crece-muted">
              Terminado: las fallidas ya se reintentaron y no frenan el resto. Podés exportar el CSV.
            </p>
          ) : null}
          {job.status === 'interrupted' || job.status === 'failed' ? (
            <p className="text-xs text-amber-800 dark:text-amber-200">
              Quedan {progress.pending ?? 0} pendientes. Pulsá «Reanudar (salta completadas)» — no
              vuelve a ejecutar las {progress.done ?? 0} ya hechas.
            </p>
          ) : null}
        </div>
      ) : null}

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}

      {confirmOpen && preview ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-lg rounded-2xl bg-white dark:bg-zinc-900 p-5 shadow-xl space-y-4 border border-gray-200 dark:border-white/10">
            <h3 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
              Confirmar experimento
            </h3>
            <ul className="text-sm text-crece-ink dark:text-zinc-200 space-y-1.5">
              <li>
                Etiqueta: <strong>{preview.experiment_label}</strong>
              </li>
              <li>
                Pares: {preview.pair_count} · Motores: {preview.providers?.join(', ')} · Repeticiones:{' '}
                {preview.repetitions}
              </li>
              <li>
                Total de llamadas: <strong>{preview.task_count}</strong> (pares × 2 idiomas × motores ×
                reps)
              </li>
              <li>
                Costo estimado: ~${preview.estimate?.usd_estimate} USD (~
                {preview.estimate?.credits_estimate} créditos Cloro)
              </li>
              <li>
                Tiempo estimado:{' '}
                {formatEtaRange(
                  preview.estimate?.eta_sec_estimate,
                  preview.estimate?.eta_sec_estimate_high,
                )}{' '}
                <span className="text-crece-muted text-xs">(ES y EN en serie; orientativo)</span>
              </li>
              <li className="text-crece-muted text-xs">
                Localización efectiva: ES→{preview.locations?.es}, EN→{preview.locations?.en}
              </li>
            </ul>
            <div className="flex flex-wrap gap-2 justify-end">
              <button
                type="button"
                onClick={() => setConfirmOpen(false)}
                disabled={busy}
                className="rounded-xl border border-gray-200 px-4 py-2 text-sm font-semibold dark:border-white/15"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={handleConfirmStart}
                disabled={busy}
                className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
              >
                {busy ? 'Encolando…' : 'Confirmar y ejecutar'}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {canExport ? (
        <p className="text-xs text-crece-muted">
          {runs.length} corridas · Descargar CSV genera un ZIP (runs.csv + citations.csv). Las corridas
          sin citas quedan en runs.csv con citations_count=0.
        </p>
      ) : runs.length && jobBusy ? (
        <p className="text-xs text-crece-muted">
          {runs.length} corridas ya persistidas · el CSV se habilita al terminar todas las llamadas.
        </p>
      ) : null}
    </section>
  )
}

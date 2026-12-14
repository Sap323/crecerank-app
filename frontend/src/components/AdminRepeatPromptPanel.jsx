import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  adminRepeatPromptList,
  adminRepeatPromptStart,
  adminRepeatPromptStatus,
  providerLabels,
} from '../api'
import { FALLBACK_COUNTRIES, countryFlagEmoji } from '../countriesData'
import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from '../constants/promptLimits.js'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'

const PROVIDER_OPTIONS = ['chatgpt', 'aioverview', 'gemini', 'perplexity']
const POLL_MS = 4000
const MAX_RUNS = 100
const TEXT_CSV_LIMIT = 8000

function csvEscape(value) {
  const s = String(value ?? '')
  if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`
  return s
}

function downloadCsvFile(filename, csvText) {
  const blob = new Blob([`\uFEFF${csvText}`], { type: 'text/csv;charset=utf-8' })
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

function buildRepeatPromptCsv(job) {
  const header = [
    'corrida',
    'llm',
    'llm_id',
    'pais',
    'job_id',
    'exito',
    'error',
    'cantidad_fuentes',
    'urls_fuentes',
    'texto_respuesta',
    'prompt',
  ]
  const lines = [header.join(',')]
  const runs = job?.summary?.runs || []
  for (const row of runs) {
    const urls = Array.isArray(row.source_urls) ? row.source_urls.join(' | ') : ''
    lines.push(
      [
        row.run_index ?? '',
        csvEscape(providerLabels[row.provider] || row.provider),
        csvEscape(row.provider),
        csvEscape(job.country_iso),
        csvEscape(job.job_id),
        row.success ? '1' : '0',
        csvEscape(row.error || ''),
        row.source_count ?? '',
        csvEscape(urls),
        csvEscape(String(row.text || '').slice(0, TEXT_CSV_LIMIT)),
        csvEscape(job.prompt || row.prompt || ''),
      ].join(','),
    )
  }
  return lines.join('\n')
}

function repeatExportFilename(job) {
  const cc = (job?.country_iso || 'XX').toLowerCase()
  const prov = (job?.provider || 'llm').toLowerCase()
  const id = String(job?.job_id || 'export').slice(0, 8)
  const d = new Date()
  const stamp = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`
  return `repeat-prompt-${prov}-${cc}-${id}-${stamp}.csv`
}

function formatJobWhen(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' })
  } catch {
    return iso
  }
}

function ResponsePreviewCell({ row }) {
  const [expanded, setExpanded] = useState(false)
  if (row.error) {
    return <span className="text-red-600 dark:text-red-400 text-xs">{row.error}</span>
  }
  const text = row.text || '—'
  const canExpand = text.length > 280 || text.includes('\n')
  return (
    <div className="space-y-1.5">
      <p
        className={`text-xs text-crece-ink dark:text-zinc-200 whitespace-pre-wrap ${
          expanded ? 'max-h-[min(32rem,70vh)] overflow-y-auto' : 'line-clamp-4'
        }`}
      >
        {text}
      </p>
      {canExpand ? (
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="text-[11px] font-semibold text-sky-800 hover:underline dark:text-emerald-400"
        >
          {expanded ? 'Ver menos' : 'Ver respuesta completa'}
        </button>
      ) : null}
    </div>
  )
}

export default function AdminRepeatPromptPanel() {
  const [countryIso, setCountryIso] = useState('AR')
  const [provider, setProvider] = useState('chatgpt')
  const [runCount, setRunCount] = useState(5)
  const [promptText, setPromptText] = useState('')
  const [job, setJob] = useState(null)
  const [savedJobs, setSavedJobs] = useState([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState('')
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(false)
  const pollRef = useRef(null)

  const trimmedPrompt = promptText.trim()
  const promptValid =
    trimmedPrompt.length >= ANALYSIS_PROMPT_MIN_LEN && trimmedPrompt.length <= ANALYSIS_PROMPT_MAX_LEN
  const runsValid = Number(runCount) >= 1 && Number(runCount) <= MAX_RUNS
  const jobBusy = job && (job.status === 'running' || job.status === 'queued')
  const runs = job?.summary?.runs || []
  const stats = job?.summary?.stats

  const stopPoll = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
  }, [])

  const refreshHistory = useCallback(() => {
    setHistoryLoading(true)
    setHistoryError('')
    adminRepeatPromptList({ limit: 40 })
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
          const data = await adminRepeatPromptStatus(jobId)
          setJob(data)
          if (data.status === 'completed' || data.status === 'failed') {
            stopPoll()
            refreshHistory()
            if (data.status === 'failed' && data.error) {
              setError(data.error)
            }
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

  const loadSavedJob = async (jobId) => {
    if (!jobId) return
    setError('')
    stopPoll()
    try {
      const data = await adminRepeatPromptStatus(jobId)
      setJob(data)
      if (data.prompt) setPromptText(data.prompt)
      if (data.country_iso) setCountryIso(data.country_iso)
      if (data.provider) setProvider(data.provider)
      if (data.run_count != null) setRunCount(data.run_count)
      if (data.status === 'running' || data.status === 'queued') {
        pollJob(jobId)
      }
    } catch (e) {
      setError(e.message || 'No se pudo cargar la corrida guardada')
    }
  }

  const handleStart = async () => {
    if (!promptValid || !runsValid || jobBusy) return
    setStarting(true)
    setError('')
    setJob(null)
    stopPoll()
    try {
      const data = await adminRepeatPromptStart({
        countryIso,
        prompt: trimmedPrompt,
        provider,
        runCount: Number(runCount),
      })
      setJob(data)
      pollJob(data.job_id)
      refreshHistory()
    } catch (e) {
      setError(e.message || 'No se pudo iniciar el job')
    } finally {
      setStarting(false)
    }
  }

  const handleDownloadCsv = () => {
    if (!job?.summary?.runs?.length) return
    downloadCsvFile(repeatExportFilename(job), buildRepeatPromptCsv(job))
  }

  const statusLabel = useMemo(() => {
    if (!job) return null
    if (job.status === 'queued') return 'En cola…'
    if (job.status === 'running') return 'Ejecutando…'
    if (job.status === 'completed') return 'Completado'
    if (job.status === 'failed') return 'Falló'
    return job.status
  }, [job])

  return (
    <section className="crece-card p-4 sm:p-6 space-y-4">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          Repetir prompt (mismo texto, N corridas)
        </h2>
        <p className="text-sm text-crece-muted leading-relaxed">
          Ejecutá el mismo prompt varias veces contra un LLM y un país, y descargá las respuestas en CSV.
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
          <p className="text-sm text-crece-muted">
            Aún no hay corridas guardadas. Al terminar un análisis queda disponible acá para reabrirlo.
          </p>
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
                      <span className="font-mono text-[10px] text-crece-muted">{j.country_iso}</span>
                      <span className="font-medium text-crece-ink dark:text-zinc-100">
                        {j.run_count}× {providerLabels[j.provider] || j.provider}
                      </span>
                      <span
                        className={
                          j.status === 'completed'
                            ? 'text-emerald-700 dark:text-emerald-400'
                            : j.status === 'failed'
                              ? 'text-red-700 dark:text-red-400'
                              : 'text-crece-muted'
                        }
                      >
                        {j.status}
                      </span>
                    </span>
                    <span className="block text-xs text-crece-muted mt-0.5 truncate">
                      {formatJobWhen(j.finished_at || j.created_at)}
                      {j.preview_prompt ? ` · ${j.preview_prompt}` : ''}
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <label htmlFor="repeat-prompt-country" className="block text-xs font-semibold text-crece-muted mb-1.5">
            País
          </label>
          <select
            id="repeat-prompt-country"
            value={countryIso}
            onChange={(e) => setCountryIso(e.target.value)}
            disabled={jobBusy || starting}
            className="w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm dark:bg-zinc-900 dark:border-white/15"
          >
            {FALLBACK_COUNTRIES.map((c) => (
              <option key={c.code} value={c.code}>
                {countryFlagEmoji(c.code)} {c.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="repeat-prompt-llm" className="block text-xs font-semibold text-crece-muted mb-1.5">
            LLM
          </label>
          <select
            id="repeat-prompt-llm"
            value={provider}
            onChange={(e) => setProvider(e.target.value)}
            disabled={jobBusy || starting}
            className="w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm dark:bg-zinc-900 dark:border-white/15"
          >
            {PROVIDER_OPTIONS.map((p) => (
              <option key={p} value={p}>
                {providerLabels[p] || p}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="repeat-prompt-runs" className="block text-xs font-semibold text-crece-muted mb-1.5">
            Cantidad de corridas
          </label>
          <input
            id="repeat-prompt-runs"
            type="number"
            min={1}
            max={MAX_RUNS}
            value={runCount}
            onChange={(e) => setRunCount(e.target.value)}
            disabled={jobBusy || starting}
            className="w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm tabular-nums dark:bg-zinc-900 dark:border-white/15"
          />
        </div>
      </div>

      <div>
        <label htmlFor="repeat-prompt-text" className="block text-xs font-semibold text-crece-muted mb-1.5">
          Prompt
        </label>
        <textarea
          id="repeat-prompt-text"
          value={promptText}
          onChange={(e) => setPromptText(e.target.value)}
          rows={4}
          disabled={jobBusy || starting}
          placeholder="Escribí un único prompt de análisis…"
          className="w-full rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm dark:bg-zinc-900 dark:border-white/15"
        />
        <p className="text-xs text-crece-muted mt-1.5">
          {ANALYSIS_PROMPT_MIN_LEN}–{ANALYSIS_PROMPT_MAX_LEN} caracteres · máx. {MAX_RUNS} corridas
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={handleStart}
          disabled={starting || jobBusy || !promptValid || !runsValid}
          className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
        >
          {starting || jobBusy ? 'Ejecutando…' : `Correr ${Number(runCount) || 0} vez(es)`}
        </button>
        {job?.status === 'completed' && runs.length ? (
          <button
            type="button"
            onClick={handleDownloadCsv}
            className="rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold dark:bg-zinc-900 dark:border-white/15"
          >
            Descargar CSV
          </button>
        ) : null}
        {statusLabel ? (
          <span className="text-xs font-medium text-crece-muted">{statusLabel}</span>
        ) : null}
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}

      {stats ? (
        <p className="text-xs text-crece-muted tabular-nums">
          {stats.success_count}/{stats.run_count} exitosas · {stats.elapsed_sec}s ·{' '}
          {providerLabels[stats.provider] || stats.provider} · {stats.country_iso}
        </p>
      ) : null}

      {runs.length ? (
        <div className="overflow-x-auto rounded-xl border border-gray-200 dark:border-white/10">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="text-left text-xs text-crece-muted border-b border-gray-200 dark:border-white/10">
                <th className="py-2 px-3 w-12">#</th>
                <th className="py-2 px-3 w-16">LLM</th>
                <th className="py-2 px-3 w-16">OK</th>
                <th className="py-2 px-3">Respuesta</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((row) => (
                <tr key={row.run_index} className="border-b border-gray-100 dark:border-white/5 align-top">
                  <td className="py-2 px-3 tabular-nums text-crece-muted">{row.run_index}</td>
                  <td className="py-2 px-3">
                    <LlmProviderIcon provider={row.provider} size={18} title={providerLabels[row.provider]} />
                  </td>
                  <td className="py-2 px-3">{row.success ? '✓' : '✗'}</td>
                  <td className="py-2 px-3">
                    <ResponsePreviewCell row={row} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  )
}

import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  adminBulkPromptSourcesList,
  adminBulkPromptSourcesStart,
  adminBulkPromptSourcesStatus,
  providerLabels,
} from '../api'
import { FALLBACK_COUNTRIES, countryFlagEmoji } from '../countriesData'
import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from '../constants/promptLimits.js'
import { useI18n } from '../i18n/I18nContext.jsx'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'
import SourcesCategoryDonut from './SourcesCategoryDonut.jsx'

const PROVIDER_ORDER = ['chatgpt', 'aioverview', 'gemini', 'perplexity', 'bingaimode', 'copilot', 'aimode', 'claude']
const POLL_MS = 4000
const MAX_POLL_FAILS = 5
const MAX_PROMPTS = 250

function progressLabel(progress) {
  if (!progress?.phase) return null
  const phaseLabels = {
    queued: 'En cola',
    starting: 'Iniciando',
    cloro: 'Consultando LLMs (Cloro)',
    summarizing: 'Armando resumen',
  }
  const label = phaseLabels[progress.phase] || progress.phase
  const done = Number(progress.done)
  const total = Number(progress.total)
  if (Number.isFinite(done) && Number.isFinite(total) && total > 0) {
    return `${label} · ${done}/${total}`
  }
  return label
}

function parsePromptLines(text) {
  const seen = new Set()
  const out = []
  for (const line of String(text || '').split('\n')) {
    const t = line.trim().slice(0, ANALYSIS_PROMPT_MAX_LEN)
    if (!t || seen.has(t)) continue
    seen.add(t)
    out.push(t)
  }
  return out
}

const URL_CATEGORY_BADGE = {
  ugc: 'bg-violet-100 text-violet-900 border-violet-200/90 dark:bg-violet-950/55 dark:text-violet-200 dark:border-violet-400/40',
  corporate:
    'bg-rose-100 text-rose-900 border-rose-200/90 dark:bg-rose-950/50 dark:text-rose-100 dark:border-rose-400/40',
  own_brand:
    'bg-emerald-100 text-emerald-900 border-emerald-200/90 dark:bg-emerald-950/50 dark:text-emerald-100 dark:border-emerald-400/40',
  editorial:
    'bg-amber-100 text-amber-950 border-amber-200/90 dark:bg-amber-950/45 dark:text-amber-100 dark:border-amber-400/40',
  reference:
    'bg-sky-100 text-sky-900 border-sky-200/90 dark:bg-sky-950/50 dark:text-sky-100 dark:border-sky-400/40',
  other: 'bg-zinc-100 text-zinc-800 border-zinc-200/80 dark:bg-zinc-800 dark:text-zinc-200 dark:border-white/12',
}

const LINK_CLASS =
  'text-sky-800 underline decoration-sky-300/80 underline-offset-2 hover:text-sky-950 dark:text-emerald-400 dark:decoration-emerald-500/50 dark:hover:text-emerald-300'

function formatJobWhen(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' })
  } catch {
    return iso
  }
}

function csvEscape(value) {
  const s = String(value ?? '')
  if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`
  return s
}

function domainUrls(row) {
  const urls = row.urls?.length ? row.urls : row.sample_urls || []
  if (urls.length) return urls
  if (row.representative_url) {
    return [{ url: row.representative_url, count: row.citation_count ?? 1 }]
  }
  return []
}

/** Una fila por URL citada, agrupada por LLM. */
function buildBulkSourcesCsv(summary, { countryIso, jobId, promptCount }) {
  const byProvider = summary?.by_provider || {}
  const header = [
    'llm',
    'llm_id',
    'pais',
    'job_id',
    'prompts_analizados',
    'rank_dominio',
    'dominio',
    'url',
    'citas_url',
    'citas_dominio',
    'urls_en_dominio',
    'tipo_fuente',
    'prompts_con_dominio',
    'relevancia_promedio',
    'score_dominio',
  ]
  const lines = [header.join(',')]

  for (const prov of PROVIDER_ORDER) {
    const llmLabel = providerLabels[prov] || prov
    for (const row of byProvider[prov] || []) {
      for (const u of domainUrls(row)) {
        lines.push(
          [
            csvEscape(llmLabel),
            csvEscape(prov),
            csvEscape(countryIso),
            csvEscape(jobId),
            promptCount ?? '',
            row.rank ?? '',
            csvEscape(row.domain),
            csvEscape(u.url),
            u.count ?? '',
            row.citation_count ?? '',
            row.url_count ?? '',
            csvEscape(row.url_category),
            row.prompt_count ?? '',
            row.avg_relevance ?? '',
            row.score ?? '',
          ].join(','),
        )
      }
    }
  }
  return lines.join('\n')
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

function bulkSourcesExportFilename(job) {
  const cc = (job?.country_iso || 'XX').toLowerCase()
  const id = String(job?.job_id || 'export').slice(0, 8)
  const d = new Date()
  const stamp = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`
  return `bulk-fuentes-${cc}-${id}-${stamp}.csv`
}

function CategoryBadge({ cat, t }) {
  const c = (cat || 'other').toLowerCase()
  const key = `fuentes.category.${c}`
  const label = t(key) !== key ? t(key) : c
  const cls = URL_CATEGORY_BADGE[c] || URL_CATEGORY_BADGE.other
  return (
    <span className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold ${cls}`}>{label}</span>
  )
}

function DomainSourceTable({ rows, t }) {
  const [expanded, setExpanded] = useState(() => new Set())
  if (!rows?.length) {
    return <p className="text-sm text-crece-muted">Sin fuentes agregadas para este modelo.</p>
  }
  const toggle = (domain) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(domain)) next.delete(domain)
      else next.add(domain)
      return next
    })
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm border-collapse">
        <thead>
          <tr className="text-left text-xs text-crece-muted border-b border-gray-200 dark:border-white/10">
            <th className="py-2 pr-2 w-8">#</th>
            <th className="py-2 pr-2">Dominio</th>
            <th className="py-2 pr-2">Tipo</th>
            <th className="py-2 pr-2 text-right">URLs</th>
            <th className="py-2 pr-2 text-right">Citas</th>
            <th className="py-2 pr-2 text-right">Prompts</th>
            <th className="py-2 pr-2 text-right">Rel.</th>
            <th className="py-2 text-right">Score</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const open = expanded.has(r.domain)
            const urls = domainUrls(r)
            const canExpand = urls.length > 0
            return (
              <Fragment key={r.domain}>
                <tr className="border-b border-gray-100 dark:border-white/5">
                  <td className="py-2 pr-2 text-crece-muted">{r.rank}</td>
                  <td className="py-2 pr-2">
                    <button
                      type="button"
                      onClick={() => canExpand && toggle(r.domain)}
                      disabled={!canExpand}
                      className={`text-left font-medium text-crece-ink dark:text-zinc-100 ${canExpand ? 'hover:text-sky-800 dark:hover:text-emerald-300 cursor-pointer' : ''}`}
                      title={
                        canExpand
                          ? `${urls.length} URL(s) — clic para ver enlaces`
                          : r.representative_url
                      }
                    >
                      {r.domain}
                      {canExpand ? (
                        <span className="ml-1 text-[10px] text-crece-muted">{open ? '▾' : '▸'}</span>
                      ) : null}
                    </button>
                  </td>
                  <td className="py-2 pr-2">
                    <CategoryBadge cat={r.url_category} t={t} />
                  </td>
                  <td className="py-2 pr-2 text-right tabular-nums">{r.url_count ?? urls.length ?? 1}</td>
                  <td className="py-2 pr-2 text-right tabular-nums font-semibold">{r.citation_count}</td>
                  <td className="py-2 pr-2 text-right tabular-nums">{r.prompt_count}</td>
                  <td className="py-2 pr-2 text-right tabular-nums">{r.avg_relevance}</td>
                  <td className="py-2 text-right tabular-nums font-semibold">{r.score}</td>
                </tr>
                {open && canExpand ? (
                  <tr className="bg-gray-50/80 dark:bg-zinc-800/40">
                    <td colSpan={8} className="py-2 px-3">
                      <p className="text-[10px] uppercase tracking-wide text-crece-muted mb-1.5">
                        {urls.length} enlace{urls.length === 1 ? '' : 's'} de {r.domain}
                      </p>
                      <ul className="space-y-1 text-xs max-h-56 overflow-y-auto">
                        {urls.map((u) => (
                          <li key={u.url} className="flex justify-between gap-2">
                            <a
                              href={u.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className={`${LINK_CLASS} truncate`}
                            >
                              {u.url}
                            </a>
                            <span className="tabular-nums text-crece-muted shrink-0">{u.count} citas</span>
                          </li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                ) : null}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export default function AdminBulkPromptSourcesPanel() {
  const { t } = useI18n()
  const [countryIso, setCountryIso] = useState('AR')
  const [promptText, setPromptText] = useState('')
  const [job, setJob] = useState(null)
  const [savedJobs, setSavedJobs] = useState([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState('')
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(false)
  const pollRef = useRef(null)
  const pollFailRef = useRef(0)

  const lines = useMemo(() => parsePromptLines(promptText), [promptText])
  const invalidLines = useMemo(
    () =>
      lines
        .map((t, i) => ({ i: i + 1, t }))
        .filter(({ t }) => t.length < ANALYSIS_PROMPT_MIN_LEN || t.length > ANALYSIS_PROMPT_MAX_LEN),
    [lines],
  )
  const taskEstimate = lines.length * 4
  const jobBusy = job && (job.status === 'running' || job.status === 'queued')
  const progressText = progressLabel(job?.progress)

  const stopPoll = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
  }, [])

  const refreshHistory = useCallback(() => {
    setHistoryLoading(true)
    setHistoryError('')
    adminBulkPromptSourcesList({ limit: 40 })
      .then((data) => setSavedJobs(data?.jobs || []))
      .catch((e) => {
        setSavedJobs([])
        setHistoryError(e.message || 'No se pudo cargar el historial de análisis')
      })
      .finally(() => setHistoryLoading(false))
  }, [])

  const pollJob = useCallback(
    (jobId) => {
      stopPoll()
      pollFailRef.current = 0
      pollRef.current = setInterval(async () => {
        try {
          const data = await adminBulkPromptSourcesStatus(jobId)
          pollFailRef.current = 0
          setJob(data)
          if (data.status === 'completed' || data.status === 'failed') {
            stopPoll()
            refreshHistory()
            if (data.status === 'failed' && data.error) {
              setError(data.error)
            }
          }
        } catch (e) {
          pollFailRef.current += 1
          if (pollFailRef.current >= MAX_POLL_FAILS) {
            setError(e.message || 'Error al consultar el job')
            stopPoll()
          }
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
      const data = await adminBulkPromptSourcesStatus(jobId)
      setJob(data)
      if (Array.isArray(data.prompts) && data.prompts.length) {
        setPromptText(data.prompts.join('\n'))
      }
      if (data.country_iso) setCountryIso(data.country_iso)
      if (data.status === 'running' || data.status === 'queued') {
        pollJob(jobId)
      }
    } catch (e) {
      setError(e.message || 'No se pudo cargar el análisis guardado')
    }
  }

  const onStart = async () => {
    setError('')
    if (!lines.length) {
      setError('Pegá al menos un prompt (una línea por prompt).')
      return
    }
    if (invalidLines.length) {
      setError(
        `Hay líneas inválidas (mín. ${ANALYSIS_PROMPT_MIN_LEN}, máx. ${ANALYSIS_PROMPT_MAX_LEN} caracteres).`,
      )
      return
    }
    if (lines.length > MAX_PROMPTS) {
      setError(`Máximo ${MAX_PROMPTS} prompts por corrida.`)
      return
    }
    setStarting(true)
    setJob(null)
    try {
      const data = await adminBulkPromptSourcesStart({ countryIso, prompts: lines })
      setJob(data)
      if (data.job_id) pollJob(data.job_id)
      refreshHistory()
    } catch (e) {
      setError(e.message || 'No se pudo iniciar el análisis')
    } finally {
      setStarting(false)
    }
  }

  const summary = job?.summary
  const byProvider = summary?.by_provider || {}
  const categoryByProvider = summary?.category_by_provider || {}
  const insights = summary?.insights || {}
  const stats = summary?.stats
  const canExportCsv = job?.status === 'completed' && summary

  const onExportCsv = () => {
    if (!canExportCsv) return
    const csv = buildBulkSourcesCsv(summary, {
      countryIso: job.country_iso,
      jobId: job.job_id,
      promptCount: job.prompt_count ?? summary?.prompt_count,
    })
    if (csv.split('\n').length < 2) {
      setError('No hay enlaces para exportar en este análisis.')
      return
    }
    setError('')
    downloadCsvFile(bulkSourcesExportFilename(job), csv)
  }

  return (
    <section className="crece-card p-4 sm:p-6 space-y-4">
      <div>
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          Bulk prompts → fuentes por LLM
        </h2>
        <p className="text-sm text-crece-muted mt-1">
          Pegá cientos de prompts, elegí país (LATAM y España) y analizá con Cloro async los 4 modelos. Solo
          fuentes devueltas por Cloro; ranking por relevancia (posición) y cantidad de citas. Sin
          fetch web ni OpenAI extra.
        </p>
      </div>

      <div className="rounded-xl border border-gray-200/80 dark:border-white/10 bg-gray-50/50 dark:bg-zinc-800/30 p-3 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-crece-muted">
            Análisis guardados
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
                        {j.prompt_count} prompts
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

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
        <div>
          <label className="text-xs font-semibold text-crece-muted uppercase tracking-wide block mb-1.5">
            País (ISO)
          </label>
          <select
            className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:bg-zinc-900 dark:border-white/15"
            value={countryIso}
            onChange={(e) => setCountryIso(e.target.value)}
            disabled={jobBusy}
          >
            {FALLBACK_COUNTRIES.map((c) => (
              <option key={c.code} value={c.code}>
                {countryFlagEmoji(c.code)} {c.name} ({c.code})
              </option>
            ))}
          </select>
        </div>
        <div className="md:col-span-2 text-xs text-crece-muted">
          <p>
            {lines.length} prompt{lines.length === 1 ? '' : 's'} · ~{taskEstimate} tareas Cloro (4
            LLM × 1 corrida)
          </p>
          {invalidLines.length ? (
            <p className="text-amber-700 dark:text-amber-300 mt-1">
              {invalidLines.length} línea(s) fuera de rango de longitud.
            </p>
          ) : null}
        </div>
      </div>

      <div>
        <label className="text-xs font-semibold text-crece-muted uppercase tracking-wide block mb-1.5">
          Prompts (uno por línea)
        </label>
        <textarea
          className="w-full min-h-[200px] rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm font-mono dark:bg-zinc-900 dark:border-white/15"
          placeholder={`mejor crédito hipotecario en argentina\nseguro de auto barato buenos aires\n...`}
          value={promptText}
          onChange={(e) => setPromptText(e.target.value)}
          disabled={jobBusy}
        />
      </div>

      <div className="flex flex-wrap gap-3 items-center pt-1 border-t border-gray-200 dark:border-white/10">
        <button
          type="button"
          onClick={onStart}
          disabled={starting || !lines.length || jobBusy}
          className="inline-flex items-center justify-center rounded-xl bg-crece-mint px-5 py-2.5 text-sm font-semibold text-zinc-950 shadow-sm hover:bg-crece-mint-hover disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {starting ? 'Encolando…' : 'Analizar fuentes'}
        </button>
        {job?.status ? (
          <span className="text-sm text-crece-muted">
            Estado: <strong className="text-crece-ink dark:text-zinc-200">{job.status}</strong>
            {progressText ? (
              <>
                {' '}
                · <span className="text-crece-muted">{progressText}</span>
              </>
            ) : job.task_count ? (
              ` · ${job.task_count} tareas`
            ) : null}
          </span>
        ) : null}
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}

      {stats ? (
        <p className="text-xs text-crece-muted">
          OK {stats.tasks_success}/{stats.tasks_total} · fallidas {stats.tasks_failed} ·{' '}
          {stats.elapsed_sec}s · dominios únicos {stats.unique_domains_total ?? stats.unique_sources_total}
        </p>
      ) : null}

      {canExportCsv ? (
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-gray-200 dark:border-white/10">
          <p className="text-sm text-crece-muted">
            Exportá todas las URLs del análisis (una fila por enlace, columnas por LLM y dominio).
          </p>
          <button
            type="button"
            onClick={onExportCsv}
            className="inline-flex items-center justify-center rounded-xl border border-gray-200 bg-white px-4 py-2 text-sm font-semibold text-crece-ink shadow-sm hover:bg-gray-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800"
          >
            Exportar fuentes (CSV)
          </button>
        </div>
      ) : null}

      {canExportCsv ? (
        <div className="space-y-8 pt-2">
          {PROVIDER_ORDER.map((prov) => (
            <div key={prov} className="space-y-4 rounded-xl border border-gray-200/80 dark:border-white/10 p-4">
              <div className="flex items-center gap-2">
                <LlmProviderIcon provider={prov} size="sm" />
                <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
                  {providerLabels[prov] || prov}
                </h3>
                <span className="text-xs text-crece-muted">
                  Top {(byProvider[prov] || []).length} dominios (sin repetir)
                </span>
              </div>

              <SourcesCategoryDonut categoryCounts={categoryByProvider[prov] || {}} />

              <DomainSourceTable rows={byProvider[prov] || []} t={t} />

              {(insights.by_provider?.[prov] || []).length ? (
                <div className="rounded-xl bg-gray-50/70 dark:bg-zinc-800/40 p-3 space-y-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-crece-muted">
                    Insights
                  </h4>
                  <ul className="list-disc pl-4 space-y-1.5 text-sm text-crece-ink dark:text-zinc-200">
                    {insights.by_provider[prov].map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          ))}

          {(insights.global || []).length ? (
            <div className="rounded-xl border border-gray-200/90 bg-gray-50/80 dark:bg-emerald-950/25 dark:border-emerald-500/30 p-4 space-y-2">
              <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
                Conclusiones generales
              </h3>
              <ul className="list-disc pl-4 space-y-1.5 text-sm text-crece-ink dark:text-zinc-200">
                {insights.global.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}

      {jobBusy ? (
        <p className="text-sm text-crece-muted animate-pulse">
          Cloro async en curso… esto puede tardar varios minutos con muchos prompts.
        </p>
      ) : null}
    </section>
  )
}

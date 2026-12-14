import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  adminBrandOverlapList,
  adminBrandOverlapStart,
  adminBrandOverlapStatus,
  brandOverlapSourceLabels,
} from '../api'
import { FALLBACK_COUNTRIES, countryFlagEmoji } from '../countriesData'
import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from '../constants/promptLimits.js'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'

const DISPLAY_SOURCES = ['chatgpt', 'aioverview', 'gemini', 'perplexity']
const POLL_MS = 4000
const MAX_POLL_FAILS = 5
const MAX_PROMPTS = 100
const CSV_TEXT_LIMIT = 8000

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

function formatJobWhen(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' })
  } catch {
    return iso
  }
}

function sourceLabel(src) {
  return brandOverlapSourceLabels[src] || src
}

function progressLabel(progress) {
  if (!progress?.phase) return null
  const phaseLabels = {
    queued: 'En cola',
    starting: 'Iniciando',
    cloro: 'Consultando LLMs (Cloro)',
    extracting_brands: 'Extrayendo marcas (OpenAI)',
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

function jaccardCellClass(value) {
  const v = Number(value) || 0
  if (v >= 0.5) return 'bg-emerald-200/90 dark:bg-emerald-900/50'
  if (v >= 0.25) return 'bg-amber-100/90 dark:bg-amber-900/40'
  if (v > 0) return 'bg-sky-50 dark:bg-sky-950/30'
  return 'bg-gray-50 dark:bg-zinc-800/40'
}

function buildBrandsCsv(job, summary) {
  const header = ['job_id', 'country_iso', 'prompt', 'source', 'brand', 'position', 'domain', 'canonical_key']
  const lines = [header.join(',')]
  const jobId = job?.job_id || ''
  const cc = job?.country_iso || ''
  for (const pr of summary?.prompt_results || []) {
    const prompt = pr.prompt || ''
    for (const src of DISPLAY_SOURCES) {
      for (const row of pr.brands_by_source?.[src] || []) {
        lines.push(
          [
            csvEscape(jobId),
            csvEscape(cc),
            csvEscape(prompt),
            csvEscape(src),
            csvEscape(row.brand),
            csvEscape(row.position),
            csvEscape(row.domain || ''),
            csvEscape(row.key),
          ].join(','),
        )
      }
    }
  }
  return lines.join('\n')
}

function buildLlmResponsesCsv(job, summary) {
  const header = [
    'job_id',
    'country_iso',
    'prompt',
    'provider',
    'success',
    'response_text',
    'truncated',
    'source_count',
    'cloro_task_id',
  ]
  const lines = [header.join(',')]
  const jobId = job?.job_id || ''
  const cc = job?.country_iso || ''
  for (const pr of summary?.prompt_results || []) {
    const prompt = pr.prompt || ''
    const llm = pr.raw?.llm_responses || {}
    for (const prov of DISPLAY_SOURCES) {
      const entry = llm[prov] || {}
      const rawText = entry.text || ''
      const truncated = rawText.length > CSV_TEXT_LIMIT
      const text = truncated ? rawText.slice(0, CSV_TEXT_LIMIT) : rawText
      lines.push(
        [
          csvEscape(jobId),
          csvEscape(cc),
          csvEscape(prompt),
          csvEscape(prov),
          csvEscape(entry.success ? 'true' : 'false'),
          csvEscape(text),
          csvEscape(truncated ? 'true' : 'false'),
          csvEscape(entry.source_count ?? 0),
          csvEscape(entry.cloro_task_id || ''),
        ].join(','),
      )
    }
  }
  return lines.join('\n')
}

function buildOverlapCsv(job, summary) {
  const header = [
    'job_id',
    'country_iso',
    'prompt',
    'source_a',
    'source_b',
    'jaccard',
    'overlap_pct_a',
    'overlap_pct_b',
    'brand',
    'in_intersection',
    'only_in_a',
    'only_in_b',
  ]
  const lines = [header.join(',')]
  const jobId = job?.job_id || ''
  const cc = job?.country_iso || ''
  for (const pr of summary?.prompt_results || []) {
    const prompt = pr.prompt || ''
    for (const [pairKey, pair] of Object.entries(pr.overlap_pairs || {})) {
      const [sourceA, sourceB] = pairKey.split('__')
      if (!DISPLAY_SOURCES.includes(sourceA) || !DISPLAY_SOURCES.includes(sourceB)) continue
      const interKeys = new Set((pair.intersection || []).map((x) => x.key))
      const onlyAKeys = new Set((pair.only_a || []).map((x) => x.key))
      const onlyBKeys = new Set((pair.only_b || []).map((x) => x.key))
      const allKeys = new Set([...interKeys, ...onlyAKeys, ...onlyBKeys])
      const brandMap = {}
      for (const group of [pair.intersection, pair.only_a, pair.only_b]) {
        for (const item of group || []) {
          if (item?.key) brandMap[item.key] = item.brand || item.key
        }
      }
      if (!allKeys.size) {
        lines.push(
          [
            csvEscape(jobId),
            csvEscape(cc),
            csvEscape(prompt),
            csvEscape(sourceA),
            csvEscape(sourceB),
            csvEscape(pair.jaccard),
            csvEscape(pair.overlap_pct_a),
            csvEscape(pair.overlap_pct_b),
            '',
            'false',
            'false',
            'false',
          ].join(','),
        )
        continue
      }
      for (const key of [...allKeys].sort()) {
        lines.push(
          [
            csvEscape(jobId),
            csvEscape(cc),
            csvEscape(prompt),
            csvEscape(sourceA),
            csvEscape(sourceB),
            csvEscape(pair.jaccard),
            csvEscape(pair.overlap_pct_a),
            csvEscape(pair.overlap_pct_b),
            csvEscape(brandMap[key] || key),
            csvEscape(interKeys.has(key) ? 'true' : 'false'),
            csvEscape(onlyAKeys.has(key) ? 'true' : 'false'),
            csvEscape(onlyBKeys.has(key) ? 'true' : 'false'),
          ].join(','),
        )
      }
    }
  }
  return lines.join('\n')
}

function exportFilename(job, kind) {
  const cc = (job?.country_iso || 'XX').toLowerCase()
  const id = String(job?.job_id || 'export').slice(0, 8)
  const d = new Date()
  const stamp = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`
  return `brand-overlap-${kind}-${cc}-${id}-${stamp}.csv`
}

function JaccardMatrix({ matrix }) {
  if (!matrix) return null
  const sources = DISPLAY_SOURCES
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs border-collapse min-w-[28rem]">
        <thead>
          <tr>
            <th className="p-1.5 text-left text-crece-muted" />
            {sources.map((s) => (
              <th key={s} className="p-1.5 text-center font-medium text-crece-muted whitespace-nowrap">
                {sourceLabel(s).split(' ')[0]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sources.map((rowSrc) => (
            <tr key={rowSrc}>
              <td className="p-1.5 font-medium text-crece-ink dark:text-zinc-200 whitespace-nowrap">
                {sourceLabel(rowSrc)}
              </td>
              {sources.map((colSrc) => {
                const v = matrix[rowSrc]?.[colSrc] ?? 0
                return (
                  <td
                    key={colSrc}
                    className={`p-1.5 text-center tabular-nums border border-white/20 ${jaccardCellClass(v)}`}
                    title={`${sourceLabel(rowSrc)} × ${sourceLabel(colSrc)}`}
                  >
                    {rowSrc === colSrc ? '—' : (Number(v) * 100).toFixed(0) + '%'}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function BrandsTable({ rows }) {
  if (!rows?.length) {
    return <p className="text-sm text-crece-muted">Sin marcas extraídas.</p>
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm border-collapse">
        <thead>
          <tr className="text-left text-xs text-crece-muted border-b border-gray-200 dark:border-white/10">
            <th className="py-1.5 pr-2">#</th>
            <th className="py-1.5 pr-2">Marca</th>
            <th className="py-1.5 pr-2">Dominio</th>
            <th className="py-1.5 pr-2">Key</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={`${r.key}-${i}`} className="border-b border-gray-100 dark:border-white/5">
              <td className="py-1.5 pr-2 text-crece-muted">{r.position ?? i + 1}</td>
              <td className="py-1.5 pr-2 font-medium">{r.brand}</td>
              <td className="py-1.5 pr-2 text-crece-muted">{r.domain || '—'}</td>
              <td className="py-1.5 pr-2 font-mono text-xs text-crece-muted">{r.key}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function PromptResultPanel({ pr, defaultOpen }) {
  const [open, setOpen] = useState(defaultOpen)
  const [tab, setTab] = useState('llm')

  return (
    <div className="rounded-xl border border-gray-200/80 dark:border-white/10 overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-start justify-between gap-3 px-4 py-3 text-left bg-gray-50/60 dark:bg-zinc-800/40 hover:bg-gray-50 dark:hover:bg-zinc-800/60"
      >
        <span className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{pr.prompt}</span>
        <span className="text-crece-muted shrink-0">{open ? '▾' : '▸'}</span>
      </button>
      {open ? (
        <div className="p-4 space-y-4 border-t border-gray-200 dark:border-white/10">
          <div className="flex flex-wrap gap-2">
            {[
              ['llm', 'Respuestas LLM'],
              ['brands', 'Marcas extraídas'],
              ['overlap', 'Overlap'],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold border ${
                  tab === id
                    ? 'border-sky-300 bg-sky-50 text-sky-900 dark:border-emerald-500/40 dark:bg-emerald-950/40 dark:text-emerald-100'
                    : 'border-gray-200 dark:border-white/10 text-crece-muted'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {tab === 'llm' ? (
            <div className="space-y-4">
              {DISPLAY_SOURCES.map((prov) => {
                const entry = pr.raw?.llm_responses?.[prov] || {}
                return (
                  <div key={prov} className="space-y-2">
                    <div className="flex items-center gap-2">
                      <LlmProviderIcon provider={prov} size="sm" />
                      <span className="text-sm font-semibold">{sourceLabel(prov)}</span>
                      <span
                        className={`text-xs font-medium ${entry.success ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-700 dark:text-red-400'}`}
                      >
                        {entry.success ? 'OK' : 'Error'}
                      </span>
                      {entry.source_count ? (
                        <span className="text-xs text-crece-muted">{entry.source_count} fuentes</span>
                      ) : null}
                    </div>
                    {entry.error ? (
                      <p className="text-xs text-red-600 dark:text-red-400">{entry.error}</p>
                    ) : null}
                    <pre className="text-xs whitespace-pre-wrap break-words rounded-lg bg-gray-50 dark:bg-zinc-900/80 p-3 border border-gray-200 dark:border-white/10 max-h-80 overflow-y-auto font-sans">
                      {entry.text || '(sin texto)'}
                    </pre>
                    {(entry.sources || []).length ? (
                      <ul className="text-xs space-y-1 text-crece-muted">
                        {entry.sources.slice(0, 8).map((s, i) => (
                          <li key={i}>
                            <a
                              href={s.url || s.link}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-sky-800 underline dark:text-emerald-400"
                            >
                              {s.label || s.url || s.link}
                            </a>
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                )
              })}
            </div>
          ) : null}

          {tab === 'brands' ? (
            <div className="grid grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-4">
              {DISPLAY_SOURCES.map((src) => (
                <div key={src} className="space-y-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-crece-muted">
                    {sourceLabel(src)}
                  </h4>
                  <BrandsTable rows={pr.brands_by_source?.[src] || []} />
                </div>
              ))}
            </div>
          ) : null}

          {tab === 'overlap' ? (
            <div className="space-y-3">
              {Object.entries(pr.overlap_pairs || {})
                .filter(([pairKey]) => {
                  const [a, b] = pairKey.split('__')
                  return DISPLAY_SOURCES.includes(a) && DISPLAY_SOURCES.includes(b)
                })
                .map(([pairKey, pair]) => {
                const [a, b] = pairKey.split('__')
                return (
                  <div
                    key={pairKey}
                    className="rounded-lg border border-gray-200 dark:border-white/10 p-3 space-y-2"
                  >
                    <p className="text-sm font-semibold">
                      {sourceLabel(a)} ↔ {sourceLabel(b)}{' '}
                      <span className="text-crece-muted font-normal">
                        (Jaccard {(Number(pair.jaccard) * 100).toFixed(0)}%)
                      </span>
                    </p>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-2 text-xs">
                      <div>
                        <p className="font-semibold text-emerald-700 dark:text-emerald-400 mb-1">Intersección</p>
                        <ul className="list-disc pl-4">
                          {(pair.intersection || []).map((x) => (
                            <li key={x.key}>{x.brand}</li>
                          ))}
                          {!(pair.intersection || []).length ? <li className="list-none text-crece-muted">—</li> : null}
                        </ul>
                      </div>
                      <div>
                        <p className="font-semibold mb-1">Solo {sourceLabel(a)}</p>
                        <ul className="list-disc pl-4">
                          {(pair.only_a || []).map((x) => (
                            <li key={x.key}>{x.brand}</li>
                          ))}
                          {!(pair.only_a || []).length ? <li className="list-none text-crece-muted">—</li> : null}
                        </ul>
                      </div>
                      <div>
                        <p className="font-semibold mb-1">Solo {sourceLabel(b)}</p>
                        <ul className="list-disc pl-4">
                          {(pair.only_b || []).map((x) => (
                            <li key={x.key}>{x.brand}</li>
                          ))}
                          {!(pair.only_b || []).length ? <li className="list-none text-crece-muted">—</li> : null}
                        </ul>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

export default function AdminBrandOverlapPanel() {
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
    adminBrandOverlapList({ limit: 40 })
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
      pollFailRef.current = 0
      pollRef.current = setInterval(async () => {
        try {
          const data = await adminBrandOverlapStatus(jobId)
          pollFailRef.current = 0
          setJob(data)
          if (data.status === 'completed' || data.status === 'failed') {
            stopPoll()
            refreshHistory()
            if (data.status === 'failed' && data.error) setError(data.error)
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
      const data = await adminBrandOverlapStatus(jobId)
      setJob(data)
      if (Array.isArray(data.prompts) && data.prompts.length) {
        setPromptText(data.prompts.join('\n'))
      }
      if (data.country_iso) setCountryIso(data.country_iso)
      if (data.status === 'running' || data.status === 'queued') pollJob(jobId)
    } catch (e) {
      setError(e.message || 'No se pudo cargar el análisis')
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
      const data = await adminBrandOverlapStart({ countryIso, prompts: lines })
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
  const globalSummary = summary?.global
  const stats = summary?.stats
  const canExport = job?.status === 'completed' && summary

  const download = (kind, builder) => {
    if (!canExport) return
    const csv = builder(job, summary)
    if (csv.split('\n').length < 2) {
      setError(`No hay datos para exportar (${kind}).`)
      return
    }
    setError('')
    downloadCsvFile(exportFilename(job, kind), csv)
  }

  return (
    <section className="crece-card p-4 sm:p-6 space-y-4">
      <div>
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          Overlap marcas entre LLMs
        </h2>
        <p className="text-sm text-crece-muted mt-1">
          Compará marcas recomendadas por ChatGPT, Google AI Overview, Gemini y Perplexity (Cloro).
          Extracción de marcas vía OpenAI; resultados crudos visibles y exportables en CSV para validación
          manual.
        </p>
      </div>

      <div className="rounded-xl border border-gray-200/80 dark:border-white/10 bg-gray-50/50 dark:bg-zinc-800/30 p-3 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-crece-muted">Análisis guardados</h3>
          <button
            type="button"
            onClick={refreshHistory}
            disabled={historyLoading || jobBusy}
            className="text-xs font-medium text-sky-800 hover:underline dark:text-emerald-400 disabled:opacity-50"
          >
            Actualizar lista
          </button>
        </div>
        {historyError ? <p className="text-sm text-amber-700 dark:text-amber-300">{historyError}</p> : null}
        {historyLoading ? (
          <p className="text-sm text-crece-muted">Cargando historial…</p>
        ) : savedJobs.length === 0 ? (
          <p className="text-sm text-crece-muted">Aún no hay corridas guardadas.</p>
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
                      <span className="font-medium">{j.prompt_count} prompts</span>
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
            {lines.length}/{MAX_PROMPTS} prompt{lines.length === 1 ? '' : 's'} · ~{taskEstimate} llamadas
            Cloro + OpenAI
          </p>
        </div>
      </div>

      <div>
        <label className="text-xs font-semibold text-crece-muted uppercase tracking-wide block mb-1.5">
          Prompts (uno por línea, máx. {MAX_PROMPTS})
        </label>
        <textarea
          className="w-full min-h-[160px] rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm font-mono dark:bg-zinc-900 dark:border-white/15"
          placeholder={`mejor crm para pymes argentina\nsoftware contable recomendado\n...`}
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
          className="inline-flex items-center justify-center rounded-xl bg-crece-mint px-5 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-50"
        >
          {starting ? 'Encolando…' : 'Analizar overlap'}
        </button>
        {job?.status ? (
          <span className="text-sm text-crece-muted">
            Estado: <strong className="text-crece-ink dark:text-zinc-200">{job.status}</strong>
            {progressText ? (
              <>
                {' '}
                · <span className="text-crece-muted">{progressText}</span>
              </>
            ) : null}
          </span>
        ) : null}
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}

      {stats ? (
        <p className="text-xs text-crece-muted">
          Cloro OK {stats.cloro_tasks_success}/{stats.cloro_tasks_total} · {stats.elapsed_sec}s
        </p>
      ) : null}

      {canExport ? (
        <div className="flex flex-wrap gap-2 pt-2 border-t border-gray-200 dark:border-white/10">
          <button
            type="button"
            onClick={() => download('brands', buildBrandsCsv)}
            className="rounded-xl border border-gray-200 bg-white px-3 py-2 text-xs font-semibold dark:border-white/15 dark:bg-zinc-900"
          >
            CSV marcas
          </button>
          <button
            type="button"
            onClick={() => download('llm-responses', buildLlmResponsesCsv)}
            className="rounded-xl border border-gray-200 bg-white px-3 py-2 text-xs font-semibold dark:border-white/15 dark:bg-zinc-900"
          >
            CSV respuestas LLM
          </button>
          <button
            type="button"
            onClick={() => download('overlap', buildOverlapCsv)}
            className="rounded-xl border border-gray-200 bg-white px-3 py-2 text-xs font-semibold dark:border-white/15 dark:bg-zinc-900"
          >
            CSV overlap
          </button>
        </div>
      ) : null}

      {globalSummary ? (
        <div className="space-y-4 pt-2 border-t border-gray-200 dark:border-white/10">
          <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">Resumen agregado</h3>
          <JaccardMatrix matrix={globalSummary.jaccard_matrix} />
        </div>
      ) : null}

      {(summary?.prompt_results || []).length ? (
        <div className="space-y-3 pt-2 border-t border-gray-200 dark:border-white/10">
          <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
            Validación por prompt
          </h3>
          {(summary.prompt_results || []).map((pr, idx) => (
            <PromptResultPanel key={pr.prompt || idx} pr={pr} defaultOpen={idx === 0} />
          ))}
        </div>
      ) : null}
    </section>
  )
}

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  adminAdLibraryCaptureDelete,
  adminAdLibraryCaptureList,
  adminAdLibraryCapturePreview,
  adminAdLibraryCaptureStart,
  adminAdLibraryCaptureStatus,
  adminAdLibraryPrompts,
} from '../../api.js'
import { countryFlagEmoji } from '../../countriesData.js'
import { fieldClass, formatDate, secondaryButtonClass } from './utils.js'

const POLL_MS = 4000
const SAMPLE_SIZES = [50, 200, 500]

function formatEta(job) {
  const done = Number(job?.progress?.done || 0)
  const total = Number(job?.progress?.total || job?.task_count || 0)
  if (!done || !job?.started_at || done >= total) return ''
  const elapsedSec = (Date.now() - new Date(job.started_at).getTime()) / 1000
  if (!Number.isFinite(elapsedSec) || elapsedSec <= 0) return ''
  const remainingSec = (elapsedSec / done) * (total - done)
  if (remainingSec < 90) return `~${Math.max(1, Math.round(remainingSec))}s restantes`
  return `~${Math.max(1, Math.round(remainingSec / 60))} min restantes`
}

function capturedAdsLabel(source) {
  if (!source || source.recovered_after_orphan) return ''
  if (source.ads_new == null && source.ads_known == null) return ''
  const fresh = Number(source.ads_new || 0)
  const known = Number(source.ads_known || 0)
  const ads = fresh + known
  const base = ads === 1 ? '1 anuncio capturado' : `${ads} anuncios capturados`
  if (fresh && known) return `${base} (${fresh} nuevos, ${known} ya conocidos)`
  if (known && !fresh) return `${base} (ya conocidos)`
  return base
}

function historyMeta(row) {
  const ads = capturedAdsLabel(row)
  if (row.status === 'queued' || row.status === 'running') {
    if (row.progress_total) {
      return `${row.status} · ${row.progress_done || 0}/${row.progress_total} (${row.progress_pct ?? 0}%)`
    }
    return `${row.status} · sin avance`
  }
  if (row.status === 'failed') {
    const fail = row.error || 'failed'
    return ads ? `failed · ${ads} · ${fail}` : (row.error ? `failed · ${row.error}` : 'failed')
  }
  const partial = row.error ? ` · ${row.error}` : ''
  if (row.fill_rate_pct == null) {
    const base = ads ? `${row.status} · ${ads}` : row.status
    return `${base}${partial}`
  }
  return ads
    ? `${row.status} · ${ads} · fill ${row.fill_rate_pct}%${partial}`
    : `${row.status} · fill ${row.fill_rate_pct}%${partial}`
}

function Progress({ job }) {
  const running = job?.status === 'queued' || job?.status === 'running'
  const total = Number(job?.progress?.total || job?.task_count || 0)
  if (!running || total <= 0) return null
  const done = Number(job?.progress?.done || 0)
  const pct = Number(job?.progress?.pct ?? 0)
  const remaining = Math.max(0, total - done)
  const eta = formatEta(job)
  return (
    <section className="crece-card space-y-3 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wide text-crece-muted">Progreso</p>
          <p className="mt-1 text-lg font-bold tabular-nums text-crece-ink dark:text-zinc-100">
            {done} / {total} tareas
          </p>
        </div>
        <p className="text-sm font-semibold tabular-nums text-crece-muted">
          {pct}%{remaining ? ` · faltan ${remaining}` : ''}{eta ? ` · ${eta}` : ''}
        </p>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-gray-100 dark:bg-zinc-800">
        <div className="h-full rounded-full bg-crece-mint transition-[width]" style={{ width: `${Math.min(100, pct)}%` }} />
      </div>
      <p className="text-sm text-crece-muted">
        OK {job?.progress?.ok || 0} · fallidas {job?.progress?.failed || 0} · con anuncios {job?.progress?.with_ads || 0}
      </p>
    </section>
  )
}

function failureReasons(runs) {
  const counts = new Map()
  for (const run of runs || []) {
    if (!run || run.success) continue
    const raw = String(run.error || 'sin detalle')
    const label = /INTERNAL_SERVER_ERROR|Task failed after max retries/i.test(raw)
      ? 'Cloro no pudo completar la tarea'
      : raw
    counts.set(label, (counts.get(label) || 0) + 1)
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1])
}

function outcomeSentence(summary) {
  const ads = capturedAdsLabel(summary)
  if (!ads) return ''
  const parts = [ads]
  if (summary.runs_with_ads != null && summary.runs_ok != null) {
    const withAds = Number(summary.runs_with_ads || 0)
    const ok = Number(summary.runs_ok || 0)
    parts.push(
      withAds === 1
        ? `1 de ${ok} corridas ok devolvió anuncios`
        : `${withAds} de ${ok} corridas ok devolvieron anuncios`,
    )
  }
  const failed = Number(summary.runs_failed || 0)
  if (failed === 1) parts.push('1 corrida falló')
  else if (failed > 1) parts.push(`${failed} corridas fallaron`)
  return `${parts.join('. ')}.`
}

function Summary({ job }) {
  const summary = job?.summary
  if (!summary) return null
  const outcome = outcomeSentence(summary)
  const reasons = failureReasons(summary.runs)
  return (
    <section className="crece-card space-y-4 p-4 sm:p-6">
      {outcome ? (
        <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{outcome}</p>
      ) : null}
      {reasons.length ? (
        <ul className="space-y-1 text-sm text-crece-muted">
          {reasons.map(([label, count]) => (
            <li key={label}>{count} · {label}</li>
          ))}
        </ul>
      ) : null}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ['Fill rate', `${summary.fill_rate_pct ?? 0}%`],
          ['OK / fallidas', `${summary.runs_ok ?? 0} / ${summary.runs_failed ?? 0}`],
          ['Creativos nuevos', summary.ads_new ?? 0],
          ['Ya conocidos', summary.ads_known ?? 0],
          ['Anunciantes nuevos', summary.advertisers_new ?? 0],
          ['Impresiones nuevas', summary.impressions_new ?? 0],
          [
            job?.engine === 'dataforseo' || summary.dfs_cost_usd != null ? 'Costo DFS' : 'Créditos',
            summary.dfs_cost_usd != null
              ? `USD ${Number(summary.dfs_cost_usd).toFixed(3)}`
              : (summary.credits_consumed ?? job.actual_credits ?? '—'),
          ],
          ['Tiempo', `${summary.elapsed_sec ?? 0}s`],
        ].map(([label, value]) => (
          <div key={label} className="rounded-xl bg-gray-50 p-3 dark:bg-zinc-800/60">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-crece-muted">{label}</p>
            <p className="mt-1 text-lg font-bold tabular-nums text-crece-ink dark:text-zinc-100">{value}</p>
          </div>
        ))}
      </div>
      <div className="overflow-x-auto">
        <h3 className="mb-2 text-sm font-bold">Fill rate por categoría</h3>
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-crece-muted"><tr><th className="py-2">Categoría</th><th>Fill rate</th><th>Con ads</th><th>OK</th><th>Fallidas</th><th>Cards</th></tr></thead>
          <tbody>
            {Object.entries(summary.fill_rate_by_category || {}).map(([category, row]) => (
              <tr key={category} className="border-t border-gray-100 dark:border-white/10">
                <td className="py-2 font-medium">{category}</td><td>{row.fill_rate_pct}%</td>
                <td>{row.runs_with_ads}</td><td>{row.runs_ok}</td><td>{row.runs_failed}</td><td>{row.cards}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

export default function CaptureView({ engine = 'cloro' }) {
  const isDfs = engine === 'dataforseo'
  const [prompts, setPrompts] = useState([])
  const [history, setHistory] = useState([])
  const [country, setCountry] = useState('')
  const [mode, setMode] = useState('all')
  const [category, setCategory] = useState('')
  const [block, setBlock] = useState('consumo')
  const [manualIds, setManualIds] = useState(() => new Set())
  const [repetitions, setRepetitions] = useState(1)
  const [sampleSize, setSampleSize] = useState('50')
  const [conversationSize, setConversationSize] = useState('1')
  const [preview, setPreview] = useState(null)
  const [job, setJob] = useState(null)
  const [loading, setLoading] = useState(true)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState('')
  const pollRef = useRef(null)

  const countries = useMemo(() => [...new Set(prompts.map((p) => p.country))].sort(), [prompts])
  const countryPrompts = useMemo(() => prompts.filter((p) => p.country === country && p.activo), [prompts, country])
  const categories = useMemo(() => [...new Set(countryPrompts.map((p) => p.categoria))].sort(), [countryPrompts])

  const refreshHistory = useCallback(() => {
    adminAdLibraryCaptureList({ limit: 40, engine })
      .then((data) => setHistory(data?.jobs || []))
      .catch((e) => setError(e.message || 'No se pudo cargar el historial'))
  }, [engine])

  const stopPoll = useCallback(() => {
    if (pollRef.current) clearInterval(pollRef.current)
    pollRef.current = null
  }, [])

  const pollJob = useCallback((jobId) => {
    stopPoll()
    pollRef.current = setInterval(async () => {
      try {
        const data = await adminAdLibraryCaptureStatus(jobId)
        setJob(data)
        setError('')
        refreshHistory()
        if (data.status === 'completed' || data.status === 'failed') {
          stopPoll()
        }
      } catch (e) {
        setError(e.message || 'No se pudo actualizar la corrida. Sigue en curso si el servidor no se cayó.')
      }
    }, POLL_MS)
  }, [refreshHistory, stopPoll])

  useEffect(() => {
    Promise.all([adminAdLibraryPrompts({ activeOnly: false }), adminAdLibraryCaptureList({ limit: 40, engine })])
      .then(([promptData, historyData]) => {
        const rows = promptData?.prompts || []
        const jobs = historyData?.jobs || []
        setPrompts(rows)
        setHistory(jobs)
        setCountry((current) => current || [...new Set(rows.map((p) => p.country))].sort()[0] || '')
        const active = jobs.find((item) => item.status === 'queued' || item.status === 'running')
        if (active?.job_id) {
          adminAdLibraryCaptureStatus(active.job_id)
            .then((data) => {
              setJob(data)
              if (data.status === 'queued' || data.status === 'running') pollJob(data.job_id)
            })
            .catch((e) => setError(e.message || 'No se pudo reabrir la corrida'))
        }
      })
      .catch((e) => setError(e.message || 'No se pudo cargar Capturas'))
      .finally(() => setLoading(false))
    return () => stopPoll()
  }, [engine, stopPoll])

  useEffect(() => {
    if (categories.length && !categories.includes(category)) setCategory(categories[0])
  }, [categories, category])

  const request = useMemo(() => ({
    countryIso: country,
    engine,
    repetitions: Number(repetitions),
    setMode: mode,
    sampleSize: sampleSize ? Number(sampleSize) : undefined,
    promptsPerConversation: isDfs ? 1 : Number(conversationSize),
    categories: mode === 'category' && category ? [category] : undefined,
    block: mode === 'block' ? block : undefined,
    promptIds: mode === 'manual' ? [...manualIds].sort() : undefined,
  }), [country, engine, repetitions, mode, sampleSize, conversationSize, isDfs, category, block, manualIds])

  useEffect(() => {
    if (!country || (mode === 'manual' && manualIds.size === 0)) {
      setPreview(null)
      return undefined
    }
    const timeout = setTimeout(() => {
      adminAdLibraryCapturePreview(request)
        .then(setPreview)
        .catch((e) => {
          setPreview(null)
          setError(e.message || 'No se pudo estimar la corrida')
        })
    }, 250)
    return () => clearTimeout(timeout)
  }, [request, country, mode, manualIds.size])

  const loadJob = async (jobId) => {
    setError('')
    stopPoll()
    try {
      const data = await adminAdLibraryCaptureStatus(jobId)
      setJob(data)
      if (data.status === 'queued' || data.status === 'running') pollJob(jobId)
    } catch (e) {
      setError(e.message || 'No se pudo reabrir la corrida')
    }
  }

  const start = async () => {
    if (!preview || starting) return
    setStarting(true)
    setError('')
    try {
      const data = await adminAdLibraryCaptureStart(request)
      setJob(data)
      pollJob(data.job_id)
      refreshHistory()
    } catch (e) {
      setError(e.message || 'No se pudo iniciar la captura')
    } finally {
      setStarting(false)
    }
  }

  const removeJob = async (row) => {
    if (row.status === 'queued' || row.status === 'running') {
      setError('No se puede borrar una captura en curso')
      return
    }
    if (!window.confirm(`¿Borrar la captura de ${row.country_iso}? Los anuncios guardados se quedan en la biblioteca.`)) {
      return
    }
    setError('')
    try {
      await adminAdLibraryCaptureDelete(row.job_id)
      if (job?.job_id === row.job_id) setJob(null)
      refreshHistory()
    } catch (e) {
      setError(e.message || 'No se pudo borrar la captura')
    }
  }

  const busy = job?.status === 'queued' || job?.status === 'running'
  const adsLine = capturedAdsLabel(job?.summary)

  if (loading) return <p className="text-sm text-crece-muted">Cargando capturas…</p>

  return (
    <div className="space-y-5">
      <section className="crece-card space-y-4 p-4 sm:p-6">
        <div>
          <h2 className="font-bold text-crece-ink dark:text-zinc-100">
            {isDfs ? 'Captura v2 (DataForSEO)' : 'Nueva captura'}
          </h2>
          <p className="mt-1 text-sm text-crece-muted">
            {isDfs
              ? 'ChatGPT LLM Scraper de DataForSEO. is_rendered indica si el anuncio se mostró. Cada tarea cuesta ~USD 0.004. Los anuncios entran en la misma biblioteca.'
              : '50, 200 y 500 son la cantidad de prompts que se analizan. Salen del catálogo del país, rotando de rubro, también los que no están en los 50 activos. Cada tarea consume 10 créditos Cloro.'}
          </p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label>
            <span className="mb-1 block text-xs font-semibold text-crece-muted">País</span>
            <select value={country} onChange={(e) => { setCountry(e.target.value); setManualIds(new Set()) }} disabled={busy} className={fieldClass}>
              {countries.map((item) => <option key={item} value={item}>{countryFlagEmoji(item)} {item}</option>)}
            </select>
          </label>
          <label>
            <span className="mb-1 block text-xs font-semibold text-crece-muted">Set</span>
            <select value={mode} onChange={(e) => setMode(e.target.value)} disabled={busy} className={fieldClass}>
              <option value="all">Todos los activos</option>
              <option value="category">Por categoría</option>
              <option value="block">Por bloque</option>
              <option value="manual">Selección manual</option>
            </select>
          </label>
          {mode === 'category' ? (
            <label>
              <span className="mb-1 block text-xs font-semibold text-crece-muted">Categoría</span>
              <select value={category} onChange={(e) => setCategory(e.target.value)} disabled={busy} className={fieldClass}>
                {categories.map((item) => <option key={item} value={item}>{item}</option>)}
              </select>
            </label>
          ) : null}
          {mode === 'block' ? (
            <label>
              <span className="mb-1 block text-xs font-semibold text-crece-muted">Bloque</span>
              <select value={block} onChange={(e) => setBlock(e.target.value)} disabled={busy} className={fieldClass}>
                <option value="consumo">Consumo</option><option value="b2b">B2B</option>
              </select>
            </label>
          ) : null}
          <label>
            <span className="mb-1 block text-xs font-semibold text-crece-muted">Cuántos prompts</span>
            <select value={sampleSize} onChange={(e) => setSampleSize(e.target.value)} disabled={busy} className={fieldClass}>
              {SAMPLE_SIZES.map((size) => (
                <option key={size} value={String(size)}>{size} prompts</option>
              ))}
              <option value="">Todos los del set</option>
            </select>
          </label>
          {isDfs ? null : (
            <label>
              <span className="mb-1 block text-xs font-semibold text-crece-muted">Conversación</span>
              <select value={conversationSize} onChange={(e) => setConversationSize(e.target.value)} disabled={busy} className={fieldClass}>
                <option value="1">1 prompt + follow-up</option>
                <option value="3">3 prompts mezclados</option>
              </select>
            </label>
          )}
          <label>
            <span className="mb-1 block text-xs font-semibold text-crece-muted">Repeticiones</span>
            <input type="number" min="1" max="10" value={repetitions} onChange={(e) => setRepetitions(e.target.value)} disabled={busy} className={fieldClass} />
          </label>
        </div>

        {mode === 'manual' ? (
          <div className="max-h-72 overflow-y-auto rounded-xl border border-gray-200 p-3 dark:border-white/10">
            <div className="grid gap-2 sm:grid-cols-2">
              {countryPrompts.map((prompt) => (
                <label key={prompt.prompt_id} className="flex items-start gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={manualIds.has(prompt.prompt_id)}
                    onChange={() => setManualIds((current) => {
                      const next = new Set(current)
                      if (next.has(prompt.prompt_id)) next.delete(prompt.prompt_id)
                      else next.add(prompt.prompt_id)
                      return next
                    })}
                  />
                  <span><strong>{prompt.prompt_id}</strong> · {prompt.prompt_text}</span>
                </label>
              ))}
            </div>
          </div>
        ) : null}

        <div className="flex flex-wrap items-center gap-3">
          <button type="button" onClick={() => void start()} disabled={!preview || starting || busy} className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40">
            {starting || busy ? 'Ejecutando…' : 'Lanzar captura'}
          </button>
          {preview ? (
            <span className="text-sm font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
              {preview.prompts_per_conversation === 3
                ? `${preview.prompt_count} prompts en ${preview.conversation_count} conversaciones × ${preview.repetitions} = ${preview.task_count} tareas`
                : `${preview.prompt_count} prompts × ${preview.repetitions} = ${preview.task_count} tareas`}
              {isDfs
                ? ` · ~USD ${Number(preview.estimated_usd ?? 0).toFixed(3)}`
                : ` · ${preview.estimated_credits} créditos`}
              {preview.categories?.length ? ` · ${preview.categories.length} rubros` : ''}
              {preview.note ? ` · ${preview.note}` : ''}
            </span>
          ) : null}
        </div>
        {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}
      </section>

      <section className="crece-card p-4 sm:p-6">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="font-bold text-crece-ink dark:text-zinc-100">Historial</h2>
          <button type="button" onClick={refreshHistory} className={secondaryButtonClass}>Actualizar</button>
        </div>
        <div className="space-y-2">
          {history.map((row) => (
            <div key={row.job_id} className="flex items-stretch gap-2">
              <button type="button" onClick={() => void loadJob(row.job_id)} className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2 rounded-xl border border-gray-200 p-3 text-left text-sm hover:bg-gray-50 dark:border-white/10 dark:hover:bg-zinc-900">
                <span>
                  <strong>{row.country_iso}</strong>
                  {' · '}
                  {row.prompts_per_conversation === 3
                    ? `${row.prompt_count} prompts en ${row.conversation_count || row.task_count} conversaciones × ${row.repetitions}`
                    : `${row.prompt_count} prompts × ${row.repetitions}`}
                </span>
                <span className="text-crece-muted">
                  {historyMeta(row)}
                  {' · '}
                  {formatDate(row.finished_at || row.created_at, true)}
                </span>
              </button>
              <button
                type="button"
                onClick={() => void removeJob(row)}
                disabled={row.status === 'queued' || row.status === 'running'}
                className="rounded-xl border border-red-200 px-3 text-xs font-semibold text-red-700 hover:bg-red-50 disabled:opacity-40 dark:border-red-500/30 dark:text-red-300 dark:hover:bg-red-950/30"
              >
                Borrar
              </button>
            </div>
          ))}
          {!history.length ? <p className="text-sm text-crece-muted">Todavía no hay corridas.</p> : null}
        </div>
      </section>

      {job ? (
        <div className="space-y-3">
          <p className="text-sm font-semibold text-crece-muted">
            Corrida {job.job_id} · {job.status}
            {adsLine ? ` · ${adsLine}` : ''}
            {job.error ? ` · ${job.error}` : ''}
          </p>
          <Progress job={job} />
          <Summary job={job} />
        </div>
      ) : null}
    </div>
  )
}

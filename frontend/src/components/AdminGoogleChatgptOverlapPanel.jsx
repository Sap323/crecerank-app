import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  adminGcoBrandStability,
  adminGcoDiscard,
  adminGcoExport,
  adminGcoExtractBrands,
  adminGcoExtractSerpMentions,
  adminGcoList,
  adminGcoPostProcess,
  adminGcoPreview,
  adminGcoRecomputeMetrics,
  adminGcoResume,
  adminGcoRetryWeakSerps,
  adminGcoSetBrandDictionary,
  adminGcoStart,
  adminGcoStatus,
} from '../api'

const POLL_MS = 3000
const SAMPLE_CSV = `pair_id,categoria,tipo,prompt_es,piloto
1,crm,recomendacion,Mejores CRM para startups en España,1
2,crm,recomendacion,Qué CRM recomiendas para un equipo de ventas de 10 personas,0
3,seo,comparacion,Mejores herramientas de SEO técnico en 2026,1`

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

function pct(v) {
  if (v == null || Number.isNaN(Number(v))) return '—'
  return `${Number(v).toFixed(1)}%`
}

function parseDictText(text) {
  const out = {}
  const lines = String(text || '')
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
  for (const line of lines) {
    const sep = line.includes('→') ? '→' : line.includes('->') ? '->' : null
    if (!sep) continue
    const parts = line.split(sep).map((p) => p.trim()).filter(Boolean)
    if (parts.length < 2) continue
    const alias = parts[0]
    const canonical = parts[1]
    const domain = parts.length >= 3 ? parts[2].replace(/^https?:\/\//i, '').replace(/^www\./i, '').split('/')[0] : ''
    if (!alias || !canonical) continue
    out[alias] = { canonical, domain: domain || '' }
  }
  return out
}

export default function AdminGoogleChatgptOverlapPanel() {
  const [csvText, setCsvText] = useState('')
  const [experimentLabel, setExperimentLabel] = useState('exp5')
  const [wave, setWave] = useState(1)
  const [pilotOnly, setPilotOnly] = useState(true)
  const [dictText, setDictText] = useState(
    'HubSpot CRM → HubSpot → hubspot.com\nSalesforce Sales Cloud → Salesforce → salesforce.com\nPipedrive → Pipedrive',
  )
  const [dictVersion, setDictVersion] = useState('v0')
  const [preview, setPreview] = useState(null)
  const [job, setJob] = useState(null)
  const [savedJobs, setSavedJobs] = useState([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [postBusy, setPostBusy] = useState('')
  const [stability, setStability] = useState(null)
  const pollRef = useRef(null)

  const labelValid = experimentLabel.trim().length > 0
  const jobBusy = job && (job.status === 'running' || job.status === 'queued')
  const progress = job?.progress || {}
  const metrics = job?.summary?.metrics?.by_pair || []
  const canExport =
    (job?.status === 'completed' || job?.status === 'incomplete') &&
    Number(progress.pending || 0) === 0 &&
    Number(progress.total || 0) > 0
  const canResume =
    job &&
    job.status !== 'discarded' &&
    (job.status === 'interrupted' || job.status === 'failed' || job.status === 'incomplete') &&
    !jobBusy
  const canPostProcess =
    job &&
    job.status !== 'discarded' &&
    ['completed', 'interrupted', 'failed', 'incomplete'].includes(job.status)
  const canDiscard =
    job &&
    !jobBusy &&
    ['completed', 'interrupted', 'failed', 'incomplete'].includes(job.status)

  const stopPoll = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
  }, [])

  const refreshHistory = useCallback(() => {
    setHistoryLoading(true)
    setHistoryError('')
    adminGcoList({ limit: 40 })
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
      const tick = () => {
        adminGcoStatus(jobId)
          .then((data) => {
            setJob(data)
            if (
              data?.status === 'completed' ||
              data?.status === 'failed' ||
              data?.status === 'interrupted' ||
              data?.status === 'incomplete'
            ) {
              stopPoll()
              refreshHistory()
            }
          })
          .catch(() => {})
      }
      tick()
      pollRef.current = setInterval(tick, POLL_MS)
    },
    [refreshHistory, stopPoll],
  )

  useEffect(() => {
    refreshHistory()
    return () => stopPoll()
  }, [refreshHistory, stopPoll])

  const runPreview = async () => {
    setError('')
    setBusy(true)
    setPreview(null)
    try {
      const data = await adminGcoPreview({
        csvText,
        experimentLabel,
        wave,
        pilotOnly,
      })
      setPreview(data)
    } catch (e) {
      setError(e.message || 'Error en preview')
    } finally {
      setBusy(false)
    }
  }

  const runStart = async () => {
    setError('')
    setBusy(true)
    try {
      const data = await adminGcoStart({
        csvText,
        experimentLabel,
        wave,
        pilotOnly,
        brandDictionary: parseDictText(dictText),
        brandDictionaryVersion: dictVersion,
      })
      setJob(data)
      setPreview(null)
      pollJob(data.job_id)
      refreshHistory()
    } catch (e) {
      setError(e.message || 'Error al iniciar')
    } finally {
      setBusy(false)
    }
  }

  const loadJob = async (jobId) => {
    setError('')
    try {
      const data = await adminGcoStatus(jobId)
      setJob(data)
      if (data?.status === 'running' || data?.status === 'queued') pollJob(jobId)
      else stopPoll()
    } catch (e) {
      setError(e.message || 'No se pudo cargar el job')
    }
  }

  const onResume = async () => {
    if (!job?.job_id) return
    setBusy(true)
    setError('')
    try {
      const data = await adminGcoResume(job.job_id)
      setJob(data)
      pollJob(data.job_id)
    } catch (e) {
      setError(e.message || 'No se pudo reanudar')
    } finally {
      setBusy(false)
    }
  }

  const onDiscard = async () => {
    if (!job?.job_id) return
    const reason = window.prompt(
      'Motivo del descarte (ej: SERPs de otra noche + ChatGPT fallido por concurrencia):',
    )
    if (reason == null) return
    if (!String(reason).trim()) {
      setError('Indicá un motivo para descartar el job.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const data = await adminGcoDiscard(job.job_id, String(reason).trim())
      setJob(data)
      refreshHistory()
    } catch (e) {
      setError(e.message || 'No se pudo descartar')
    } finally {
      setBusy(false)
    }
  }

  const onExport = async () => {
    if (!job?.job_id) return
    setError('')
    try {
      const { blob, filename } = await adminGcoExport(job.job_id)
      downloadBlob(filename, blob)
    } catch (e) {
      setError(e.message || 'Export falló')
    }
  }

  const runPost = async (kind) => {
    if (!job?.job_id) return
    setPostBusy(kind)
    setError('')
    try {
      if (kind === 'dict') {
        const data = await adminGcoSetBrandDictionary(job.job_id, {
          brandDictionary: parseDictText(dictText),
          brandDictionaryVersion: dictVersion,
        })
        setJob(data)
      } else if (kind === 'brands') {
        const data = await adminGcoExtractBrands(job.job_id)
        setJob(data)
      } else if (kind === 'serp') {
        const data = await adminGcoExtractSerpMentions(job.job_id)
        setJob(data)
      } else if (kind === 'metrics') {
        const data = await adminGcoRecomputeMetrics(job.job_id)
        setJob(data)
      } else if (kind === 'retrySerp') {
        const data = await adminGcoRetryWeakSerps(job.job_id)
        setJob(data)
        refreshHistory()
      } else if (kind === 'postAll') {
        const data = await adminGcoPostProcess(job.job_id)
        setJob(data)
      }
    } catch (e) {
      setError(e.message || 'Post-proceso falló')
    } finally {
      setPostBusy('')
    }
  }

  const siblingWaveJobs = useMemo(() => {
    if (!job?.intentions_hash) return []
    return savedJobs.filter(
      (j) =>
        j.intentions_hash === job.intentions_hash &&
        j.experiment_label === job.experiment_label &&
        j.status === 'completed',
    )
  }, [job, savedJobs])

  const onStability = async () => {
    const ids = siblingWaveJobs.map((j) => j.job_id).slice(0, 3)
    if (ids.length < 2) {
      setError('Hacen falta ≥2 oleadas completed con el mismo hash/label.')
      return
    }
    setPostBusy('stability')
    setError('')
    try {
      const data = await adminGcoBrandStability(ids)
      setStability(data)
    } catch (e) {
      setError(e.message || 'Estabilidad falló')
    } finally {
      setPostBusy('')
    }
  }

  return (
    <section className="crece-card p-4 sm:p-6 space-y-4">
      <div>
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          Overlap Google vs ChatGPT (Exp. 5)
        </h2>
        <p className="mt-1 text-sm text-crece-muted">
          Captura SERP orgánico ES (DataForSEO, top 100 + AIO) y ChatGPT vía Cloro (search siempre on,
          sesión limpia). Una job = una oleada. Export determinista de 5 CSVs. Post-proceso de marcas
          re-ejecutable sin repetir corridas.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="block text-sm">
          <span className="font-medium text-crece-ink dark:text-zinc-100">experiment_label</span>
          <input
            className="mt-1 w-full rounded-lg border border-black/15 dark:border-white/15 bg-white/80 dark:bg-zinc-900/80 px-3 py-2"
            value={experimentLabel}
            onChange={(e) => setExperimentLabel(e.target.value)}
            placeholder="exp5"
          />
        </label>
        <label className="block text-sm">
          <span className="font-medium text-crece-ink dark:text-zinc-100">Oleada</span>
          <select
            className="mt-1 w-full rounded-lg border border-black/15 dark:border-white/15 bg-white/80 dark:bg-zinc-900/80 px-3 py-2"
            value={wave}
            onChange={(e) => setWave(Number(e.target.value))}
          >
            <option value={1}>Wave 1</option>
            <option value={2}>Wave 2</option>
            <option value={3}>Wave 3</option>
          </select>
        </label>
        <label className="flex items-end gap-2 text-sm pb-2">
          <input
            type="checkbox"
            checked={pilotOnly}
            onChange={(e) => setPilotOnly(e.target.checked)}
          />
          <span className="font-medium text-crece-ink dark:text-zinc-100">Solo piloto</span>
        </label>
        <label className="block text-sm">
          <span className="font-medium text-crece-ink dark:text-zinc-100">Dict versión</span>
          <input
            className="mt-1 w-full rounded-lg border border-black/15 dark:border-white/15 bg-white/80 dark:bg-zinc-900/80 px-3 py-2"
            value={dictVersion}
            onChange={(e) => setDictVersion(e.target.value)}
          />
        </label>
      </div>

      <label className="block text-sm">
        <span className="font-medium text-crece-ink dark:text-zinc-100">
          CSV intenciones (`pair_id,categoria,tipo,prompt_es[,piloto]`)
        </span>
        <textarea
          className="mt-1 w-full min-h-[140px] rounded-lg border border-black/15 dark:border-white/15 bg-white/80 dark:bg-zinc-900/80 px-3 py-2 font-mono text-xs"
          value={csvText}
          onChange={(e) => setCsvText(e.target.value)}
          placeholder={SAMPLE_CSV}
        />
        <button
          type="button"
          className="mt-1 text-xs text-crece-muted underline"
          onClick={() => setCsvText(SAMPLE_CSV)}
        >
          Cargar ejemplo
        </button>
      </label>

      <label className="block text-sm">
        <span className="font-medium text-crece-ink dark:text-zinc-100">
          Diccionario de marcas (`alias → canónico → dominio`, dominio opcional)
        </span>
        <textarea
          className="mt-1 w-full min-h-[72px] rounded-lg border border-black/15 dark:border-white/15 bg-white/80 dark:bg-zinc-900/80 px-3 py-2 font-mono text-xs"
          value={dictText}
          onChange={(e) => setDictText(e.target.value)}
          placeholder="HubSpot CRM → HubSpot → hubspot.com"
        />
        <p className="mt-1 text-xs text-crece-muted">
          Sin dominio: sirve para normalizar menciones, pero queda fuera del matching marca↔SERP
          (camino directo).
        </p>
      </label>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={busy || !labelValid || !csvText.trim()}
          onClick={runPreview}
          className="rounded-xl border border-black/20 dark:border-white/25 bg-white/80 dark:bg-zinc-900/80 px-4 py-2 text-sm font-semibold disabled:opacity-50"
        >
          Preview
        </button>
        <button
          type="button"
          disabled={busy || !labelValid || !csvText.trim() || jobBusy}
          onClick={runStart}
          className="rounded-xl bg-crece-ink text-white dark:bg-zinc-100 dark:text-zinc-900 px-4 py-2 text-sm font-semibold disabled:opacity-50"
        >
          Iniciar oleada
        </button>
        {canResume ? (
          <button
            type="button"
            disabled={busy}
            onClick={onResume}
            title="Continúa lo pendiente: SERP no intentados/failed + ChatGPT. Los SERP ok no se recapturan."
            className="rounded-xl border border-amber-500/40 px-4 py-2 text-sm font-semibold text-amber-800 dark:text-amber-200"
          >
            Reanudar pendiente
          </button>
        ) : null}
        {canDiscard ? (
          <button
            type="button"
            disabled={busy}
            onClick={onDiscard}
            title="Marca el job como descartado (no exportable). Usá el job completo de la oleada."
            className="rounded-xl border border-red-500/40 px-4 py-2 text-sm font-semibold text-red-700 dark:text-red-300"
          >
            Descartar job
          </button>
        ) : null}
        {canExport ? (
          <button
            type="button"
            onClick={onExport}
            className="rounded-xl border border-black/20 dark:border-white/25 px-4 py-2 text-sm font-semibold"
          >
            Export ZIP (5 CSV)
          </button>
        ) : null}
      </div>

      {error ? (
        <p className="text-sm text-red-600 dark:text-red-400" role="alert">
          {error}
        </p>
      ) : null}

      {preview ? (
        <div className="rounded-xl border border-black/10 dark:border-white/10 p-3 text-sm space-y-1">
          <p>
            <strong>{preview.pair_count}</strong> intenciones ·{' '}
            <strong>{preview.task_count}</strong> tareas (SERP+ChatGPT) · hash{' '}
            <code className="text-xs">{String(preview.intentions_hash || '').slice(0, 12)}…</code>
          </p>
          <p className="text-crece-muted">
            ETA {formatEta(preview.estimate?.eta_sec_estimate)} · créditos Cloro ~{' '}
            {preview.estimate?.credits_estimate} (~${preview.estimate?.usd_estimate})
          </p>
        </div>
      ) : null}

      {job ? (
        <div className="rounded-xl border border-black/10 dark:border-white/10 p-3 space-y-3 text-sm">
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            <span>
              Job <code className="text-xs">{String(job.job_id).slice(0, 8)}</code>
            </span>
            <span>status: <strong>{job.status}</strong></span>
            <span>wave {job.wave}</span>
            <span>
              {progress.done || 0}/{progress.total || 0} (ok {progress.completed || 0} · fail{' '}
              {progress.failed || 0})
            </span>
            {job.intentions_hash ? (
              <span className="text-crece-muted">
                hash {String(job.intentions_hash).slice(0, 12)}…
              </span>
            ) : null}
          </div>
          {job.error ? <p className="text-amber-700 dark:text-amber-300">{job.error}</p> : null}
          {job.warning ? (
            <p className="text-amber-700 dark:text-amber-300" role="status">
              {job.warning}
            </p>
          ) : null}
          {job.deadline_exceeded ? (
            <p className="text-amber-700 dark:text-amber-300" role="status">
              deadline_exceeded=true · primera captura {job.first_capture_at || '—'} · última{' '}
              {job.last_capture_at || '—'}
            </p>
          ) : null}
          {job.status === 'discarded' ? (
            <p className="text-red-700 dark:text-red-300" role="status">
              Descartado{job.discarded_at ? ` (${job.discarded_at})` : ''}: {job.discard_reason || '—'}
            </p>
          ) : null}

          {canPostProcess ? (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={Boolean(postBusy)}
                onClick={() => runPost('retrySerp')}
                className="rounded-lg border border-amber-500/40 px-3 py-1.5 text-xs font-semibold text-amber-800 dark:text-amber-200 disabled:opacity-50"
              >
                {postBusy === 'retrySerp' ? '…' : 'Reintentar SERPs débiles'}
              </button>
              <button
                type="button"
                disabled={Boolean(postBusy)}
                onClick={() => runPost('postAll')}
                className="rounded-lg border border-black/15 px-3 py-1.5 text-xs font-semibold disabled:opacity-50"
              >
                {postBusy === 'postAll' ? '…' : 'Post-proceso (marcas + SERP)'}
              </button>
              <button
                type="button"
                disabled={Boolean(postBusy)}
                onClick={() => runPost('dict')}
                className="rounded-lg border border-black/15 px-3 py-1.5 text-xs font-semibold disabled:opacity-50"
              >
                {postBusy === 'dict' ? '…' : 'Guardar diccionario'}
              </button>
              <button
                type="button"
                disabled={Boolean(postBusy)}
                onClick={() => runPost('brands')}
                className="rounded-lg border border-black/15 px-3 py-1.5 text-xs font-semibold disabled:opacity-50"
              >
                {postBusy === 'brands' ? '…' : 'Extraer marcas ChatGPT'}
              </button>
              <button
                type="button"
                disabled={Boolean(postBusy)}
                onClick={() => runPost('serp')}
                className="rounded-lg border border-black/15 px-3 py-1.5 text-xs font-semibold disabled:opacity-50"
              >
                {postBusy === 'serp' ? '…' : 'Mentions top 10 SERP'}
              </button>
              <button
                type="button"
                disabled={Boolean(postBusy)}
                onClick={() => runPost('metrics')}
                className="rounded-lg border border-black/15 px-3 py-1.5 text-xs font-semibold disabled:opacity-50"
              >
                {postBusy === 'metrics' ? '…' : 'Recalcular métricas'}
              </button>
              <button
                type="button"
                disabled={Boolean(postBusy)}
                onClick={onStability}
                className="rounded-lg border border-black/15 px-3 py-1.5 text-xs font-semibold disabled:opacity-50"
              >
                {postBusy === 'stability' ? '…' : 'Estabilidad entre oleadas'}
              </button>
            </div>
          ) : null}

          {metrics.length ? (
            <div className="overflow-x-auto">
              <table className="min-w-full text-xs">
                <thead>
                  <tr className="text-left text-crece-muted">
                    <th className="pr-3 py-1">pair</th>
                    <th className="pr-3 py-1">cit≤10</th>
                    <th className="pr-3 py-1">cit≤100</th>
                    <th className="pr-3 py-1">dom≤10</th>
                    <th className="pr-3 py-1">no enc.</th>
                    <th className="pr-3 py-1">directo</th>
                    <th className="pr-3 py-1">indirecto</th>
                    <th className="pr-3 py-1">sin dom.</th>
                    <th className="pr-3 py-1">AIO</th>
                  </tr>
                </thead>
                <tbody>
                  {metrics.map((m) => (
                    <tr key={m.pair_id} className="border-t border-black/5 dark:border-white/5">
                      <td className="pr-3 py-1">{m.pair_id}</td>
                      <td className="pr-3 py-1">{pct(m.citations_in_top10_pct)}</td>
                      <td className="pr-3 py-1">{pct(m.citations_in_top100_pct)}</td>
                      <td className="pr-3 py-1">{pct(m.citations_domain_in_top10_pct)}</td>
                      <td className="pr-3 py-1">{pct(m.citations_no_encontrado_pct)}</td>
                      <td className="pr-3 py-1">{pct(m.camino_directo_pct)}</td>
                      <td className="pr-3 py-1">{pct(m.camino_indirecto_pct)}</td>
                      <td className="pr-3 py-1">{m.brands_sin_dominio_count || 0}</td>
                      <td className="pr-3 py-1">{m.aio_shown ? 'sí' : 'no'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          {Array.isArray(job?.summary?.brands_sin_dominio) && job.summary.brands_sin_dominio.length ? (
            <p className="text-xs text-amber-700 dark:text-amber-300">
              Sin dominio asignado: {job.summary.brands_sin_dominio.join(', ')}
            </p>
          ) : Array.isArray(job?.summary?.metrics?.brands_sin_dominio) &&
            job.summary.metrics.brands_sin_dominio.length ? (
            <p className="text-xs text-amber-700 dark:text-amber-300">
              Sin dominio asignado: {job.summary.metrics.brands_sin_dominio.join(', ')}
            </p>
          ) : null}

          {stability?.by_pair?.length ? (
            <div className="text-xs space-y-1">
              <p className="font-medium">
                Estabilidad marcas (Jaccard) · waves {Array.isArray(stability.waves) ? stability.waves.join(',') : '—'}
              </p>
              <ul className="max-h-40 overflow-y-auto space-y-0.5">
                {stability.by_pair.slice(0, 40).map((r) => (
                  <li key={r.pair_id}>
                    pair {r.pair_id}: jaccard {r.jaccard ?? '—'} (∩{r.intersection_count}/∪{r.union_count})
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">Historial</h3>
          <button type="button" className="text-xs underline text-crece-muted" onClick={refreshHistory}>
            Actualizar
          </button>
        </div>
        {historyLoading ? <p className="text-xs text-crece-muted">Cargando…</p> : null}
        {historyError ? <p className="text-xs text-red-600">{historyError}</p> : null}
        <ul className="space-y-1 text-xs">
          {savedJobs.map((j) => (
            <li key={j.job_id}>
              <button
                type="button"
                className="text-left hover:underline"
                onClick={() => loadJob(j.job_id)}
              >
                {j.experiment_label} · w{j.wave} · {j.status}
                {j.deadline_exceeded ? ' · deadline!' : ''}
                {j.status === 'discarded' ? ` · ${String(j.discard_reason || '').slice(0, 40)}` : ''} ·{' '}
                {j.pair_count} pares · {formatJobWhen(j.finished_at || j.created_at)}
                {j.pilot_only ? ' · piloto' : ''}
              </button>
            </li>
          ))}
          {!historyLoading && !savedJobs.length ? (
            <li className="text-crece-muted">Sin oleadas todavía.</li>
          ) : null}
        </ul>
      </div>
    </section>
  )
}

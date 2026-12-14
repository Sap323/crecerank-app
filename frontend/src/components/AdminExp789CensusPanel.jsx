import { useCallback, useEffect, useRef, useState } from 'react'
import {
  adminExp789BuildCensus,
  adminExp789CensusJob,
  adminExp789DownloadPrompts,
  adminExp789DownloadSitios,
  adminExp789FreezeCensus,
  adminExp789FreezePrompts,
  adminExp789ImportPrompts,
  adminExp789Overview,
  adminExp789PromptTemplate,
  adminExp789MeasureStatus,
  adminExp789RunStatus,
  adminExp789DownloadSpeed,
  adminExp789SecondSource,
  adminExp789SpeedStatus,
  adminExp789StartMeasure,
  adminExp789StartProbe,
  adminExp789StartRun,
  adminExp789StartSpeed,
} from '../api'

const POLL_MS = 3000
const TERMINAL = ['completed', 'failed', 'interrupted']
const ESTADO_LABEL = {
  hecho: 'Hecho',
  falta: 'Falta',
  en_curso: 'En curso',
  cortada: 'Cortada',
}

function formatWhen(iso) {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('es-UY', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function readFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('No se pudo leer el archivo'))
    reader.readAsText(file)
  })
}

export default function AdminExp789CensusPanel() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [celdaId, setCeldaId] = useState('montevideo-clinicas-dentales')
  const [secondCsv, setSecondCsv] = useState('')
  const [promptCsv, setPromptCsv] = useState('')
  const [runInfo, setRunInfo] = useState(null)
  const [measureInfo, setMeasureInfo] = useState(null)
  const [speedInfo, setSpeedInfo] = useState(null)
  const pollRef = useRef(null)
  const runPollRef = useRef(null)

  const load = useCallback(() => {
    return adminExp789Overview()
      .then((payload) => {
        setData(payload)
        if (payload?.piloto_celda_id) {
          setCeldaId((current) => current || payload.piloto_celda_id)
        }
      })
      .catch((e) => setError(e.message || 'No se pudo cargar el censo'))
  }, [])

  const stopPoll = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
  }, [])

  const pollJob = useCallback(
    (jobId) => {
      stopPoll()
      pollRef.current = setInterval(async () => {
        try {
          const job = await adminExp789CensusJob(jobId)
          setData((prev) => (prev ? { ...prev, job } : prev))
          if (['completed', 'failed', 'interrupted'].includes(job.status)) {
            stopPoll()
            load()
          }
        } catch (e) {
          setError(e.message || 'No se pudo consultar el barrido')
          stopPoll()
        }
      }, POLL_MS)
    },
    [load, stopPoll],
  )

  useEffect(() => {
    load()
    return () => stopPoll()
  }, [load, stopPoll])

  useEffect(() => {
    if (data?.job?.status === 'running' || data?.job?.status === 'queued') {
      pollJob(data.job.job_id)
    }
    return () => stopPoll()
  }, [data?.job?.job_id, data?.job?.status, pollJob, stopPoll])

  const refreshRun = useCallback(() => {
    if (!celdaId) return Promise.resolve()
    return adminExp789RunStatus(celdaId)
      .then((payload) => {
        const next = payload?.run || null
        setRunInfo(next)
        if (TERMINAL.includes(next?.status)) load()
      })
      .catch(() => setRunInfo(null))
  }, [celdaId, load])

  const refreshMeasure = useCallback(() => {
    if (!celdaId) return Promise.resolve()
    return adminExp789MeasureStatus(celdaId)
      .then((payload) => {
        const next = payload?.medicion || null
        setMeasureInfo(next)
        if (TERMINAL.includes(next?.status)) load()
      })
      .catch(() => setMeasureInfo(null))
  }, [celdaId, load])

  const refreshSpeed = useCallback(() => {
    if (!celdaId) return Promise.resolve()
    return adminExp789SpeedStatus(celdaId)
      .then((payload) => {
        const next = payload?.velocidad || null
        setSpeedInfo(next)
        if (TERMINAL.includes(next?.status)) load()
      })
      .catch(() => setSpeedInfo(null))
  }, [celdaId, load])

  useEffect(() => {
    refreshRun()
    refreshMeasure()
    refreshSpeed()
  }, [refreshRun, refreshMeasure, refreshSpeed])

  useEffect(() => {
    if (speedInfo?.status !== 'running' && speedInfo?.status !== 'queued') return undefined
    const timer = setInterval(() => {
      refreshSpeed()
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [refreshSpeed, speedInfo?.status])

  useEffect(() => {
    if (measureInfo?.status !== 'running' && measureInfo?.status !== 'queued') return undefined
    const timer = setInterval(() => {
      refreshMeasure()
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [refreshMeasure, measureInfo?.status])

  useEffect(() => {
    if (runInfo?.status !== 'running' && runInfo?.status !== 'queued') return undefined
    runPollRef.current = setInterval(() => {
      refreshRun()
    }, POLL_MS)
    return () => {
      if (runPollRef.current) clearInterval(runPollRef.current)
    }
  }, [refreshRun, runInfo?.status])

  const run = async (action) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await action()
      if (result?.job_id) pollJob(result.job_id)
      await load()
      return result
    } catch (e) {
      setError(e.message || 'No se pudo completar la acción')
      return null
    } finally {
      setBusy(false)
    }
  }

  const censoHash = data?.censo?.sha256 || ''
  const promptsHash = data?.prompts?.sha256 || ''
  const cells = Array.isArray(data?.celdas) ? data.celdas : []
  const selected = cells.find((cell) => cell.celda_id === celdaId)
  const readyToRun = Boolean(selected?.censo_sha256 && selected?.prompts_sha256)
  const readyToMeasure = Boolean(selected?.censo_sha256)
  const conWeb = Math.max(0, Number(selected?.empresas || 0) - Number(selected?.sin_web || 0))
  const job = data?.job
  const progress = job?.progress || {}

  return (
    <section className="crece-card p-4 sm:p-6 space-y-4">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          Experimentos 7, 8 y 9 — censo y prompts
        </h2>
        <p className="text-sm text-crece-muted leading-relaxed">
          Seis celdas (Valencia y Montevideo × clínicas dentales, medicina estética y despachos de
          abogados). El piloto es una celda de Montevideo. Places arma el censo; la segunda fuente
          se importa por CSV antes de congelar. El hash no incluye las altas posteriores.
        </p>
      </div>

      <div className="rounded-xl border border-gray-200 bg-gray-50/80 px-4 py-3 dark:border-white/10 dark:bg-zinc-800/50 space-y-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted">Hash sha256 del censo</p>
        <code
          data-testid="exp789-censo-hash"
          className="block break-all font-mono text-sm text-crece-ink dark:text-zinc-100"
        >
          {censoHash || 'Sin congelar'}
        </code>
        <p className="text-xs text-crece-muted">
          {data?.censo?.empresas ?? 0} empresas en análisis · {data?.censo?.altas ?? 0} altas posteriores fuera
          del hash
          {data?.censo?.frozen_at ? ` · congelado ${data.censo.frozen_at}` : ''}
        </p>
        <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted pt-1">Hash sha256 de prompts</p>
        <code
          data-testid="exp789-prompts-hash"
          className="block break-all font-mono text-sm text-crece-ink dark:text-zinc-100"
        >
          {promptsHash || 'Sin congelar'}
        </code>
      </div>

      {data && data.places_configurado === false ? (
        <p className="text-sm text-amber-700 dark:text-amber-300">
          Falta GOOGLE_PLACES_API_KEY. El barrido no arranca sin Places.
        </p>
      ) : null}

      {job ? (
        <p className="text-xs text-crece-muted">
          Barrido {job.celda_id}: {job.status}
          {progress.grid_total
            ? ` · ${progress.grid_done || 0}/${progress.grid_total} cuadrículas · ${progress.queries || 0} consultas`
            : ''}
          {job.error ? ` · ${job.error}` : ''}
        </p>
      ) : null}

      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm text-crece-ink dark:text-zinc-100 space-y-1">
          <span className="block text-xs text-crece-muted">Celda</span>
          <select
            value={celdaId}
            onChange={(e) => setCeldaId(e.target.value)}
            className="rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
          >
            {cells.length === 0 ? <option value={celdaId}>{celdaId}</option> : null}
            {cells.map((cell) => (
              <option key={cell.celda_id} value={cell.celda_id}>
                {cell.es_piloto ? 'Piloto · ' : ''}
                {cell.ciudad} · {cell.sector_label}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          disabled={busy || !celdaId}
          onClick={() => run(() => adminExp789BuildCensus({ celdaId }))}
          className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
        >
          Construir censo
        </button>
        <button
          type="button"
          disabled={busy || !celdaId}
          onClick={() =>
            run(async () => {
              const result = await adminExp789FreezeCensus({ celdaId })
              if (result?.censo?.sha256) setNotice(`Censo congelado: ${result.censo.sha256}`)
              return result
            })
          }
          className="rounded-xl border border-black/20 px-4 py-2.5 text-sm font-semibold dark:border-white/25"
        >
          Congelar censo
        </button>
      </div>

      {selected?.checklist?.items ? (
        <div
          data-testid="exp789-checklist"
          className="rounded-xl border border-gray-200 px-4 py-3 space-y-2 dark:border-white/10"
        >
          <div className="flex items-baseline justify-between gap-3">
            <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">Checklist de esta celda</p>
            <p className="text-xs text-crece-muted">
              {selected.checklist.hechas}/{selected.checklist.total} hechas
            </p>
          </div>
          <ul className="space-y-1">
            {selected.checklist.items.map((item) => (
              <li key={item.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 border-t border-gray-100 py-1.5 dark:border-white/10">
                <span className="w-16 shrink-0 text-xs font-semibold text-crece-ink dark:text-zinc-100">
                  {ESTADO_LABEL[item.estado] || item.estado}
                </span>
                <span className="min-w-0 flex-1 text-sm text-crece-ink dark:text-zinc-100">{item.label}</span>
                <span className="text-xs text-crece-muted">
                  {[formatWhen(item.cuando), item.detalle].filter(Boolean).join(' · ')}
                </span>
              </li>
            ))}
          </ul>
          {cells.some((cell) => cell.celda_id !== celdaId && cell.checklist) ? (
            <p className="text-xs text-crece-muted">
              {cells
                .filter((cell) => cell.celda_id !== celdaId && cell.checklist)
                .map((cell) => `${cell.ciudad} · ${cell.sector_label} ${cell.checklist.hechas}/${cell.checklist.total}`)
                .join(' · ')}
            </p>
          ) : null}
        </div>
      ) : null}

      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-crece-muted">
            <tr>
              <th className="py-2 pr-3 font-medium">Celda</th>
              <th className="py-2 pr-3 font-medium">Empresas</th>
              <th className="py-2 pr-3 font-medium">Sin web</th>
              <th className="py-2 pr-3 font-medium">Cerradas</th>
              <th className="py-2 pr-3 font-medium">Solape</th>
              <th className="py-2 pr-3 font-medium">Altas</th>
              <th className="py-2 font-medium">Hash celda</th>
            </tr>
          </thead>
          <tbody>
            {cells.map((cell) => (
              <tr key={cell.celda_id} className="border-t border-gray-100 dark:border-white/10">
                <td className="py-2 pr-3">
                  <span className="font-medium text-crece-ink dark:text-zinc-100">
                    {cell.ciudad} · {cell.sector_label}
                  </span>
                  {cell.es_piloto ? (
                    <span
                      data-testid="exp789-pilot"
                      className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800 dark:bg-amber-900/40 dark:text-amber-200"
                    >
                      Piloto
                    </span>
                  ) : null}
                  <span className="block text-xs text-crece-muted">
                    Polígono GeoJSON · {cell.vertices} vértices · {cell.terminos?.join(' · ')}
                  </span>
                </td>
                <td className="py-2 pr-3 tabular-nums">{cell.empresas}</td>
                <td className="py-2 pr-3 tabular-nums">{cell.sin_web}</td>
                <td className="py-2 pr-3 tabular-nums">{cell.cerradas}</td>
                <td className="py-2 pr-3 text-xs tabular-nums">
                  ambas {cell.solapamiento?.ambas ?? 0} · Places {cell.solapamiento?.solo_places ?? 0} · 2ª{' '}
                  {cell.solapamiento?.solo_segunda ?? 0}
                </td>
                <td className="py-2 pr-3 tabular-nums">{cell.altas}</td>
                <td className="py-2 font-mono text-xs break-all">{cell.censo_sha256 || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-2">
          <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">Segunda fuente</p>
          <p className="text-xs text-crece-muted">
            CSV con nombre, telefono, direccion y web. Importala antes de congelar: después, lo nuevo va a altas
            y no cambia el hash.
          </p>
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={async (e) => {
              const file = e.target.files?.[0]
              if (file) setSecondCsv(await readFile(file))
            }}
            className="block text-xs"
          />
          <textarea
            value={secondCsv}
            onChange={(e) => setSecondCsv(e.target.value)}
            rows={4}
            placeholder="nombre,telefono,direccion,web"
            className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 font-mono text-xs dark:border-white/10 dark:bg-zinc-900"
          />
          <button
            type="button"
            disabled={busy || !secondCsv.trim() || !celdaId}
            onClick={() =>
              run(async () => {
                const result = await adminExp789SecondSource({ celdaId, csvText: secondCsv })
                if (result) setNotice(`Segunda fuente: ${result.filas} filas`)
                return result
              })
            }
            className="rounded-xl border border-black/20 px-4 py-2 text-sm font-semibold dark:border-white/25 disabled:opacity-40"
          >
            Importar segunda fuente
          </button>
        </div>
        <div className="space-y-2">
          <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">Prompts (30 por celda)</p>
          <p className="text-xs text-crece-muted">
            Columnas: prompt_id, celda_id, tipo, persona, prompt_es. El hash se calcula al congelar, antes de
            cualquier corrida.
          </p>
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={async (e) => {
              const file = e.target.files?.[0]
              if (file) setPromptCsv(await readFile(file))
            }}
            className="block text-xs"
          />
          <textarea
            value={promptCsv}
            onChange={(e) => setPromptCsv(e.target.value)}
            rows={4}
            placeholder="prompt_id,celda_id,tipo,persona,prompt_es"
            className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 font-mono text-xs dark:border-white/10 dark:bg-zinc-900"
          />
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy || !celdaId}
              onClick={() =>
                run(async () => {
                  const result = await adminExp789PromptTemplate(celdaId)
                  if (result?.csv) setPromptCsv(result.csv)
                  if (result) setNotice(`Prompts de esta celda pegados: ${result.prompts}`)
                  return null
                })
              }
              className="rounded-xl border border-black/20 px-4 py-2 text-sm font-semibold dark:border-white/25 disabled:opacity-40"
            >
              Pegar prompts de este rubro
            </button>
            <button
              type="button"
              disabled={busy || !promptCsv.trim()}
              onClick={() =>
                run(async () => {
                  const result = await adminExp789ImportPrompts({ csvText: promptCsv })
                  if (result) setNotice(`Prompts importados: ${result.prompts}`)
                  return result
                })
              }
              className="rounded-xl border border-black/20 px-4 py-2 text-sm font-semibold dark:border-white/25 disabled:opacity-40"
            >
              Importar prompts
            </button>
            <button
              type="button"
              disabled={busy || !celdaId}
              onClick={() =>
                run(async () => {
                  const result = await adminExp789FreezePrompts({ celdaId })
                  if (result?.prompts?.sha256) setNotice(`Prompts congelados: ${result.prompts.sha256}`)
                  return result
                })
              }
              className="rounded-xl border border-black/20 px-4 py-2 text-sm font-semibold dark:border-white/25 disabled:opacity-40"
            >
              Congelar prompts
            </button>
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-gray-200 px-4 py-3 space-y-3 dark:border-white/10">
        <div className="space-y-1">
          <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">Medir sitios</p>
          <p className="text-xs text-crece-muted leading-relaxed">
            No usa IA. El costo de API es 0: el servidor descarga cada web de esta celda
            ({conWeb} con web, {selected?.sin_web || 0} sin web). Las que no tienen web se marcan
            cohorte D y no se descargan. Sale todo por la misma IP y corre en el servidor:
            podés cerrar la pestaña. En el piloto son unas 380 webs y tarda un rato.
          </p>
        </div>
        <button
          type="button"
          disabled={busy || !readyToMeasure || measureInfo?.status === 'running' || measureInfo?.status === 'queued'}
          onClick={() =>
            run(async () => {
              const result = await adminExp789StartMeasure({ celdaId })
              setMeasureInfo(result)
              return result
            })
          }
          className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
        >
          Medir sitios
        </button>
        <button
          type="button"
          disabled={busy || measureInfo?.status !== 'completed'}
          onClick={() =>
            run(async () => {
              await adminExp789DownloadSitios(celdaId)
              return null
            })
          }
          className="rounded-xl border border-black/20 px-4 py-2.5 text-sm font-semibold dark:border-white/25 disabled:opacity-40"
        >
          Descargar resultados
        </button>
        {measureInfo ? (
          <p className="text-sm text-crece-ink dark:text-zinc-100">
            Ronda {measureInfo.measurement_round || 1} · {measureInfo.status}
            {measureInfo.progress?.total
              ? ` · ${measureInfo.progress.done || 0}/${measureInfo.progress.total}`
              : ''}
            {measureInfo.cohortes
              ? ` · ${Object.entries(measureInfo.cohortes)
                  .map(([key, value]) => `${key} ${value}`)
                  .join(' · ')}`
              : ''}
          </p>
        ) : null}
        {measureInfo?.error ? <p className="text-xs text-red-600 dark:text-red-400">{measureInfo.error}</p> : null}
      </div>

      <div className="rounded-xl border border-gray-200 px-4 py-3 space-y-3 dark:border-white/10">
        <div className="space-y-1">
          <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">Medir velocidad</p>
          <p className="text-xs text-crece-muted leading-relaxed">
            Experimento 8. No usa IA. Para cada web mide PageSpeed móvil (puntaje, LCP, TBT, CLS),
            CrUX si Google tiene datos, y 5 tiempos de respuesta con navegador más 5 con GPTBot.
            Si CrUX no cubre el sitio, queda vacío. El timeout queda anotado, no se rellena.
            Con una medición por celda alcanza.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy || !readyToMeasure || speedInfo?.status === 'running' || speedInfo?.status === 'queued'}
            onClick={() =>
              run(async () => {
                const result = await adminExp789StartSpeed({ celdaId })
                setSpeedInfo(result)
                return result
              })
            }
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
          >
            Medir velocidad
          </button>
          <button
            type="button"
            disabled={busy || speedInfo?.status !== 'completed'}
            onClick={() =>
              run(async () => {
                await adminExp789DownloadSpeed(celdaId)
                return null
              })
            }
            className="rounded-xl border border-black/20 px-4 py-2.5 text-sm font-semibold dark:border-white/25 disabled:opacity-40"
          >
            Descargar velocidad
          </button>
        </div>
        {speedInfo ? (
          <p className="text-sm text-crece-ink dark:text-zinc-100">
            {speedInfo.franja || speedInfo.progress?.franja || ''} · {speedInfo.status}
            {speedInfo.progress?.total
              ? ` · ${speedInfo.progress.done || 0}/${speedInfo.progress.total}`
              : ''}
          </p>
        ) : null}
        {speedInfo?.error ? <p className="text-xs text-red-600 dark:text-red-400">{speedInfo.error}</p> : null}
      </div>

      <div className="rounded-xl border border-gray-200 px-4 py-3 space-y-3 dark:border-white/10">
        <div className="space-y-1">
          <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">Probar un prompt</p>
          <p className="text-xs text-crece-muted leading-relaxed">
            Pregunta el primer prompt de esta celda a ChatGPT, AI Overview y Gemini.
            Son 3 llamadas. Guarda si nombraron a una empresa del censo, en qué puesto quedó
            y qué links citaron.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={busy || !readyToRun || runInfo?.status === 'running' || runInfo?.status === 'queued'}
          onClick={() =>
            run(async () => {
              const result = await adminExp789StartProbe({ celdaId })
              setRunInfo(result)
              return result
            })
          }
          className="rounded-xl border border-black/20 px-4 py-2.5 text-sm font-semibold dark:border-white/25 disabled:opacity-40"
        >
          Probar un prompt
        </button>
        <button
          type="button"
          disabled={busy || !readyToRun || runInfo?.status === 'running' || runInfo?.status === 'queued'}
          onClick={() =>
            run(async () => {
              const result = await adminExp789StartRun({ celdaId })
              setRunInfo(result)
              return result
            })
          }
          className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
        >
          Correr los 30 prompts
        </button>
        <button
          type="button"
          disabled={busy || runInfo?.status !== 'completed'}
          onClick={() =>
            run(async () => {
              await adminExp789DownloadPrompts(celdaId)
              return null
            })
          }
          className="rounded-xl border border-black/20 px-4 py-2.5 text-sm font-semibold dark:border-white/25 disabled:opacity-40"
        >
          Descargar prompts
        </button>
        </div>
        <p className="text-xs text-crece-muted leading-relaxed">
          Correr los 30 hace 90 llamadas de esta celda: cada prompt, una vez, a los tres motores.
          Es la primera oleada, no las tres. Empezá por Montevideo · Clínicas dentales.
        </p>
        {runInfo ? (
          <div className="space-y-2 text-sm">
            <p className="text-crece-ink dark:text-zinc-100">
              {runInfo.status}
              {runInfo.progress?.total
                ? ` · ${runInfo.progress.done || 0}/${runInfo.progress.total}`
                : ''}
              {runInfo.progress?.failed ? ` · ${runInfo.progress.failed} fallos` : ''}
            </p>
            {Array.isArray(runInfo.detalle) && runInfo.detalle.length > 0 ? (
              <ul className="text-xs text-crece-ink dark:text-zinc-100 space-y-1">
                {runInfo.detalle.map((item) => (
                  <li key={`${item.provider}-${item.prompt_id}`}>
                    {item.provider}: {item.citas || 0} citas
                    {(item.menciones || []).length
                      ? ` · ${item.menciones
                          .map((hit) => `${hit.posicion_en_respuesta}. ${hit.nombre}`)
                          .join(', ')}`
                      : ' · sin menciones del censo'}
                  </li>
                ))}
              </ul>
            ) : null}
            {Array.isArray(runInfo.motores) && runInfo.motores.length > 0 ? (
              <ul className="text-xs text-crece-muted space-y-1">
                {runInfo.motores.map((item) => (
                  <li key={item.id}>
                    {item.label}: {item.con_mencion || 0} prompts con mención · {item.menciones || 0} empresas
                  </li>
                ))}
              </ul>
            ) : null}
            {Array.isArray(runInfo.top_empresas) && runInfo.top_empresas.length > 0 ? (
              <ul className="text-xs text-crece-ink dark:text-zinc-100 space-y-1">
                {runInfo.top_empresas.map((item) => (
                  <li key={item.nombre}>
                    {item.nombre} · {item.menciones}
                  </li>
                ))}
              </ul>
            ) : null}
            {runInfo.error ? <p className="text-xs text-red-600 dark:text-red-400">{runInfo.error}</p> : null}
          </div>
        ) : null}
      </div>

      {notice ? <p className="text-sm text-crece-ink dark:text-zinc-100 break-all">{notice}</p> : null}
      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}
    </section>
  )
}

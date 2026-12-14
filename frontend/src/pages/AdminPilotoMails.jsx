import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  adminCaminoCredibilityTestMail,
  adminPilotoBatchAdminAction,
  adminPilotoBatchDismiss,
  adminPilotoMail1Preview,
  adminPilotoMail1Send,
  adminPilotoMailBrands,
  adminPilotoMailMetrics,
  adminPilotoMailSendDetail,
} from '../api'
import { controlAppliedMail } from '../components/caminoGeo/pilotoSimulacion.js'

function fmtDate(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short' })
  } catch {
    return String(iso)
  }
}

function fmtNum(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  return Number.isFinite(v) ? v.toLocaleString('es-AR') : '—'
}

function fmtPct(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  return Number.isFinite(v) ? `${v.toLocaleString('es-AR')}%` : '—'
}

function connDots(c) {
  const bits = [
    c?.web ? 'Web ✓' : 'Web ✗',
    c?.ga4 ? 'GA4 ✓' : 'GA4 ✗',
    c?.gsc ? 'GSC ✓' : 'GSC ✗',
  ]
  return bits.join(' · ')
}

function engagementBadge(row) {
  if (row?.clicked_at || (row?.click_count || 0) > 0) {
    return { label: 'Clic', className: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200' }
  }
  if (row?.opened_at || (row?.open_count || 0) > 0) {
    return { label: 'Abierto', className: 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-200' }
  }
  if (row?.delivered_at || row?.last_event === 'delivered') {
    return { label: 'Entregado', className: 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200' }
  }
  if (row?.status === 'failed') {
    return { label: 'Falló', className: 'bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200' }
  }
  return { label: row?.last_event || row?.status || 'Enviado', className: 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200' }
}

export default function AdminPilotoMails() {
  const [brands, setBrands] = useState([])
  const [readyCount, setReadyCount] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState('')
  const [preview, setPreview] = useState(null)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [sendTo, setSendTo] = useState('owner')
  const [sendBusy, setSendBusy] = useState(false)
  const [sendResult, setSendResult] = useState(null)
  const [metrics, setMetrics] = useState(null)
  const [openSendId, setOpenSendId] = useState('')
  const [sendDetail, setSendDetail] = useState(null)
  const [sendDetailBusy, setSendDetailBusy] = useState(false)
  const [sendDetailError, setSendDetailError] = useState('')
  const [actionBusy, setActionBusy] = useState('')
  const [appliedSend, setAppliedSend] = useState({})

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [list, met] = await Promise.all([
        adminPilotoMailBrands({ limit: 300 }),
        adminPilotoMailMetrics({ days: 30 }),
      ])
      setBrands(Array.isArray(list?.brands) ? list.brands : [])
      setReadyCount(Number(list?.ready_count) || 0)
      setMetrics(met || null)
    } catch (e) {
      setError(e.message || 'No se pudo cargar la cola')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const selected = useMemo(
    () => brands.find((b) => b.brand_id === selectedId) || null,
    [brands, selectedId],
  )

  const openPreview = async (brandId) => {
    setSelectedId(brandId)
    setPreview(null)
    setSendResult(null)
    setPreviewBusy(true)
    setError('')
    try {
      setPreview(await adminPilotoMail1Preview(brandId))
    } catch (e) {
      setError(e.message || 'No se pudo armar el preview')
    } finally {
      setPreviewBusy(false)
    }
  }

  const sendMail = async () => {
    if (!selectedId) return
    setSendBusy(true)
    setSendResult(null)
    setError('')
    try {
      const result = await adminPilotoMail1Send({ brandId: selectedId, to: sendTo, force: true })
      setSendResult(result)
      await load()
    } catch (e) {
      setError(e.message || 'No se pudo enviar')
    } finally {
      setSendBusy(false)
    }
  }

  const openSendDetail = async (sendId) => {
    if (!sendId) return
    if (openSendId === sendId) {
      setOpenSendId('')
      setSendDetail(null)
      setSendDetailError('')
      return
    }
    setOpenSendId(sendId)
    setSendDetail(null)
    setSendDetailError('')
    setSendDetailBusy(true)
    try {
      setSendDetail(await adminPilotoMailSendDetail(sendId))
    } catch (e) {
      setSendDetailError(e.message || 'No se pudo cargar el envío')
    } finally {
      setSendDetailBusy(false)
    }
  }

  const totals = metrics?.totals || {}
  const byClient = Array.isArray(metrics?.by_client) ? metrics.by_client : []
  const pilotoSends = Array.isArray(metrics?.piloto_sends) ? metrics.piloto_sends : []
  const approvals = metrics?.approvals || null
  const approvalTotals = approvals?.totals || {}
  // 1 fila por email/cliente (el backend ya deduplica al lote más completo/reciente).
  const approvalRows = Array.isArray(approvals?.by_client) && approvals.by_client.length
    ? approvals.by_client
    : Array.isArray(approvals?.rows)
      ? approvals.rows
      : Array.isArray(approvals?.by_brand)
        ? approvals.by_brand
        : []

  const runAdminAction = async (batchId, itemId, action) => {
    const key = `${batchId}:${itemId}:${action}`
    setActionBusy(key)
    setError('')
    try {
      await adminPilotoBatchAdminAction(batchId, { itemId, action })
      await load()
    } catch (e) {
      setError(e.message || 'No se pudo actualizar la acción')
    } finally {
      setActionBusy('')
    }
  }

  const sendAppliedMail = async (row, audience) => {
    const mail = controlAppliedMail(row.brand_name, row.brand_host, row.items)
    if (!row.brand_id || !mail?.points?.length) return
    setAppliedSend((prev) => ({ ...prev, [row.batch_id]: { status: 'sending', error: '', to: '', audience } }))
    setError('')
    try {
      const result = await adminCaminoCredibilityTestMail({
        brandId: row.brand_id,
        toEmail: '',
        pageUrl: mail.points.find((point) => point.url)?.url || '',
        mailKind: 'aplicado',
        audience,
        items: mail.points.map((point) => ({
          id: point.id,
          title: point.title,
          result: point.how,
          links: point.url ? [point.url] : [],
        })),
      })
      setAppliedSend((prev) => ({
        ...prev,
        [row.batch_id]: {
          status: 'sent',
          error: '',
          to: result?.to || '',
          audience: result?.audience || audience,
        },
      }))
    } catch (e) {
      setAppliedSend((prev) => ({
        ...prev,
        [row.batch_id]: { status: 'failed', error: e.message || 'No se pudo enviar el correo', to: '', audience },
      }))
    }
  }

  const dismissBatch = async (batchId) => {
    const key = `dismiss:${batchId}`
    setActionBusy(key)
    setError('')
    try {
      await adminPilotoBatchDismiss(batchId)
      await load()
    } catch (e) {
      setError(e.message || 'No se pudo descartar el lote')
    } finally {
      setActionBusy('')
    }
  }

  return (
    <div className="space-y-5">
      <section className="crece-card p-4 sm:p-6 space-y-2">
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          Mails del piloto
        </h2>
        <p className="text-sm text-crece-muted leading-relaxed">
          Cola de Mail 1 (solo plan <strong>Profesional</strong>) y historial de todos los mails del piloto:
          Mail 1, auditoría/prioridad y credibilidad enviados desde la simulación.
        </p>
        <div className="flex flex-wrap gap-3 text-sm">
          <span className="rounded-full bg-emerald-50 px-3 py-1 font-semibold text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-200">
            Listos: {readyCount}
          </span>
          <span className="rounded-full bg-zinc-100 px-3 py-1 font-semibold text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200">
            En cola: {brands.length}
          </span>
          <span className="rounded-full bg-zinc-100 px-3 py-1 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200">
            Enviados 30d: {fmtNum(totals.sent)} · Abiertos: {fmtNum(totals.opened)} · Clics: {fmtNum(totals.clicked)}
          </span>
          <span className="rounded-full bg-sky-50 px-3 py-1 font-semibold text-sky-900 dark:bg-sky-900/30 dark:text-sky-200">
            Aprobaron para CreceRank: {fmtNum(approvalTotals.brands_with_piloto)}
          </span>
          <span className="rounded-full bg-amber-50 px-3 py-1 font-semibold text-amber-900 dark:bg-amber-900/30 dark:text-amber-100">
            Pendientes de elegir: {fmtNum(approvalTotals.clients_pending ?? approvalTotals.pending)}
          </span>
          <button
            type="button"
            className="rounded-full border border-gray-200 px-3 py-1 text-sm font-semibold dark:border-white/10"
            onClick={load}
            disabled={loading}
          >
            Actualizar
          </button>
        </div>
        {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}
      </section>

      {!loading && metrics ? (
        <section className="crece-card overflow-hidden">
          <div className="border-b border-gray-100 px-4 py-3 dark:border-white/10">
            <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
              Control: elegidos por el cliente
            </h3>
            <p className="text-xs text-crece-muted mt-0.5">
              El cliente elige en CreceRank. Acá marcás hecha o saltada cada acción del piloto (no se aplica sola).
            </p>
            <div className="mt-2 flex flex-wrap gap-2 text-xs">
              <span className="rounded-full bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-200">
                Confirmados: {fmtNum(approvalTotals.clients_confirmed ?? approvalTotals.confirmed)}
              </span>
              <span className="rounded-full bg-sky-50 px-2.5 py-1 font-semibold text-sky-900 dark:bg-sky-900/30 dark:text-sky-200">
                Con acciones para CreceRank: {fmtNum(approvalTotals.brands_with_piloto)}
              </span>
              <span className="rounded-full bg-zinc-100 px-2.5 py-1 font-semibold text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200">
                Acciones CreceRank: {fmtNum(approvalTotals.piloto_actions)}
              </span>
              <span className="rounded-full bg-amber-50 px-2.5 py-1 font-semibold text-amber-900 dark:bg-amber-900/30 dark:text-amber-100">
                Pendientes: {fmtNum(approvalTotals.clients_pending ?? approvalTotals.pending)}
              </span>
            </div>
          </div>
          {approvalRows.length ? (
            <ul className="divide-y divide-gray-100 dark:divide-white/10">
              {approvalRows.map((row) => {
                const confirmed = row.status === 'confirmed'
                const pending = row.status === 'pending'
                const items = Array.isArray(row.items) ? row.items : []
                const pilotoItems = items.filter((it) => it.choice === 'piloto')
                const selfItems = items.filter((it) => it.choice === 'self' || it.owner_only)
                const todoN = pilotoItems.filter((it) => (it.admin_action || 'todo') === 'todo').length
                const appliedMail = confirmed
                  ? controlAppliedMail(row.brand_name, row.brand_host, row.items)
                  : null
                const appliedState = appliedSend[row.batch_id] || {}
                const appliedBusy = appliedState.status === 'sending'
                return (
                  <li key={row.batch_id || `${row.brand_id}-${row.created_at}`} className="px-4 py-3 space-y-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-semibold text-sm text-crece-ink dark:text-zinc-100">
                          {row.brand_name || '—'}
                        </p>
                        <p className="text-xs text-crece-muted">
                          {row.to_email || '—'}
                          {row.mail_label ? ` · ${row.mail_label}` : ''}
                          {row.audience === 'operator' ? ' · prueba operador' : ''}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        {confirmed ? (
                          <span className="rounded-full bg-emerald-100 px-2 py-0.5 font-semibold text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200">
                            Cliente confirmó
                          </span>
                        ) : pending ? (
                          <span className="rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-900 dark:bg-amber-900/40 dark:text-amber-100">
                            Esperando elección
                          </span>
                        ) : (
                          <span className="rounded-full bg-zinc-100 px-2 py-0.5 font-semibold text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200">
                            {row.status || '—'}
                          </span>
                        )}
                        {confirmed && todoN > 0 ? (
                          <span className="rounded-full bg-sky-100 px-2 py-0.5 font-semibold text-sky-900 dark:bg-sky-900/40 dark:text-sky-100">
                            {todoN} por aplicar
                          </span>
                        ) : null}
                        <span className="text-crece-muted">
                          {confirmed ? fmtDate(row.confirmed_at) : fmtDate(row.created_at)}
                        </span>
                        {pending ? (
                          <button
                            type="button"
                            className="rounded-full border border-amber-200 px-2 py-0.5 font-semibold text-amber-900 disabled:opacity-50 dark:border-amber-800 dark:text-amber-100"
                            disabled={actionBusy === `dismiss:${row.batch_id}`}
                            onClick={() => dismissBatch(row.batch_id)}
                          >
                            Descartar
                          </button>
                        ) : null}
                      </div>
                    </div>

                    {confirmed ? (
                      <div className="space-y-2">
                        {pilotoItems.length ? (
                          <div className="rounded-xl border border-sky-100 bg-sky-50/60 px-3 py-2 dark:border-sky-900/40 dark:bg-sky-950/20">
                            <p className="text-xs font-semibold text-sky-900 dark:text-sky-100 mb-2">
                              CreceRank / piloto ({pilotoItems.length})
                            </p>
                            <ul className="space-y-2">
                              {pilotoItems.map((it) => {
                                const state = it.admin_action || 'todo'
                                const busyDone = actionBusy === `${row.batch_id}:${it.id}:done`
                                const busySkip = actionBusy === `${row.batch_id}:${it.id}:skip`
                                const busyTodo = actionBusy === `${row.batch_id}:${it.id}:todo`
                                return (
                                  <li key={it.id} className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                    <span className="text-crece-ink dark:text-zinc-200 min-w-0">
                                      · {it.title}
                                      {state === 'done' ? (
                                        <span className="ml-2 rounded-full bg-emerald-100 px-1.5 py-0.5 font-semibold text-emerald-800">Hecha</span>
                                      ) : state === 'skip' ? (
                                        <span className="ml-2 rounded-full bg-zinc-200 px-1.5 py-0.5 font-semibold text-zinc-700">Saltada</span>
                                      ) : (
                                        <span className="ml-2 rounded-full bg-amber-100 px-1.5 py-0.5 font-semibold text-amber-900">Por hacer</span>
                                      )}
                                    </span>
                                    <span className="flex flex-wrap gap-1">
                                      {state !== 'done' ? (
                                        <button
                                          type="button"
                                          className="rounded-full bg-emerald-600 px-2 py-0.5 font-semibold text-white disabled:opacity-50"
                                          disabled={Boolean(actionBusy)}
                                          onClick={() => runAdminAction(row.batch_id, it.id, 'done')}
                                        >
                                          {busyDone ? '…' : 'Hecha'}
                                        </button>
                                      ) : null}
                                      {state !== 'skip' ? (
                                        <button
                                          type="button"
                                          className="rounded-full border border-zinc-300 px-2 py-0.5 font-semibold text-zinc-700 disabled:opacity-50 dark:border-white/20 dark:text-zinc-200"
                                          disabled={Boolean(actionBusy)}
                                          onClick={() => runAdminAction(row.batch_id, it.id, 'skip')}
                                        >
                                          {busySkip ? '…' : 'Saltar'}
                                        </button>
                                      ) : null}
                                      {state !== 'todo' ? (
                                        <button
                                          type="button"
                                          className="rounded-full border border-sky-200 px-2 py-0.5 font-semibold text-sky-900 disabled:opacity-50 dark:border-sky-800 dark:text-sky-100"
                                          disabled={Boolean(actionBusy)}
                                          onClick={() => runAdminAction(row.batch_id, it.id, 'todo')}
                                        >
                                          {busyTodo ? '…' : 'Reabrir'}
                                        </button>
                                      ) : null}
                                    </span>
                                  </li>
                                )
                              })}
                            </ul>
                          </div>
                        ) : (
                          <p className="text-xs text-crece-muted">El cliente no dejó ninguna acción al piloto.</p>
                        )}
                        {selfItems.length ? (
                          <div className="rounded-xl border border-zinc-100 bg-zinc-50/80 px-3 py-2 dark:border-white/10 dark:bg-zinc-900/40">
                            <p className="text-xs font-semibold text-zinc-800 dark:text-zinc-100 mb-1">
                              El cliente hace ({selfItems.length})
                            </p>
                            <ul className="space-y-0.5 text-xs text-crece-ink dark:text-zinc-200">
                              {selfItems.map((it) => (
                                <li key={it.id}>· {it.title}{it.owner_only ? ' (solo cliente)' : ''}</li>
                              ))}
                            </ul>
                          </div>
                        ) : null}
                        {appliedMail ? (
                          <div className="rounded-xl border border-gray-200 bg-white px-3 py-3 dark:border-white/10 dark:bg-zinc-950">
                            <p className="text-center text-[11px] font-bold uppercase tracking-widest text-zinc-500">
                              Correo para el cliente · ya publicado
                            </p>
                            <p className="mt-2 text-center text-base font-extrabold text-crece-ink dark:text-zinc-100">
                              Hola, soy el piloto automático
                            </p>
                            <p className="mt-2 text-center text-sm leading-relaxed text-crece-ink dark:text-zinc-200">
                              Ya quedaron publicadas en el sitio de <strong>{row.brand_name}</strong> las mejoras que aprobaste.
                              Puedes revisarlas ahora, sin iniciar sesión. Lo que no está en esta lista no cambió,
                              incluida la página de inicio.
                            </p>
                            <p className="mt-3 text-xs font-bold uppercase tracking-wide text-zinc-500">
                              Ya está en el sitio
                            </p>
                            <ol className="mt-2 space-y-2">
                              {appliedMail.points.map((point, index) => (
                                <li key={point.id || point.title} className="rounded-xl border border-zinc-100 bg-zinc-50 px-3 py-2 text-left dark:border-white/10 dark:bg-zinc-900/50">
                                  <p className="text-xs font-bold text-crece-ink dark:text-zinc-100">
                                    {index + 1}. {point.title}
                                  </p>
                                  {point.how ? (
                                    <p className="mt-1 text-xs leading-relaxed text-zinc-600 dark:text-zinc-300">{point.how}</p>
                                  ) : null}
                                  {point.url ? (
                                    <a href={point.url} target="_blank" rel="noreferrer" className="mt-1 block text-xs text-sky-800 underline break-all dark:text-sky-200">
                                      Para revisarlo: {point.url}
                                    </a>
                                  ) : null}
                                </li>
                              ))}
                            </ol>
                            <p className="mt-3 text-center text-sm text-crece-ink dark:text-zinc-200">
                              Si quieres un cambio, responde este correo.
                            </p>
                            <p className="mt-1 text-center text-[11px] text-crece-muted">
                              Asunto: {appliedMail.subject}
                            </p>
                            {appliedState.status === 'sent' ? (
                              <p className="mt-2 text-center text-xs text-emerald-800 dark:text-emerald-200">
                                Correo enviado{appliedState.to ? ` a ${appliedState.to}` : ''}.
                                {appliedState.audience === 'client'
                                  ? ' El cliente ya lo tiene.'
                                  : ' Fue una prueba a tu correo. El cliente todavía no lo recibe.'}
                              </p>
                            ) : null}
                            {appliedState.status === 'failed' ? (
                              <p className="mt-2 text-center text-xs text-red-600 dark:text-red-400">{appliedState.error}</p>
                            ) : null}
                            <div className="mt-3 flex flex-wrap justify-center gap-2">
                              <button
                                type="button"
                                className="rounded-full border border-zinc-300 px-3 py-1 text-xs font-semibold text-zinc-700 disabled:opacity-50 dark:border-white/20 dark:text-zinc-200"
                                disabled={appliedBusy}
                                onClick={() => sendAppliedMail(row, 'operator')}
                              >
                                {appliedBusy && appliedState.audience !== 'client' ? 'Enviando prueba…' : 'Enviar mail de prueba (a ti)'}
                              </button>
                              <button
                                type="button"
                                className="rounded-full bg-emerald-600 px-3 py-1 text-xs font-semibold text-white disabled:opacity-50"
                                disabled={appliedBusy}
                                onClick={() => sendAppliedMail(row, 'client')}
                              >
                                {appliedBusy && appliedState.audience === 'client' ? 'Enviando al cliente…' : 'Enviar a las personas vinculadas'}
                              </button>
                            </div>
                          </div>
                        ) : null}
                      </div>
                    ) : pending ? (
                      <div className="space-y-2 text-xs">
                        <p className="text-crece-muted">
                          Todavía no eligió. Podés descartar el lote si fue una prueba.
                        </p>
                        {Array.isArray(row.proposed_actions) && row.proposed_actions.length ? (
                          <div className="rounded-xl border border-amber-100 bg-amber-50/70 px-3 py-2 dark:border-amber-900/40 dark:bg-amber-950/20">
                            <p className="font-semibold text-amber-900 dark:text-amber-100 mb-1">
                              Propuestas enviadas ({fmtNum(row.proposed_count || row.proposed_actions.length)})
                            </p>
                            <ul className="space-y-0.5 text-crece-ink dark:text-zinc-200">
                              {row.proposed_actions.map((title) => (
                                <li key={title}>· {title}</li>
                              ))}
                            </ul>
                          </div>
                        ) : null}
                      </div>
                    ) : null}
                  </li>
                )
              })}
            </ul>
          ) : (
            <p className="px-4 py-3 text-sm text-crece-muted">
              Todavía no hay propuestas de acciones (mails de auditoría/credibilidad con lote).
            </p>
          )}
        </section>
      ) : null}

      {byClient.length || pilotoSends.length ? (
        <section className="crece-card overflow-hidden space-y-0">
          <div className="border-b border-gray-100 px-4 py-3 dark:border-white/10">
            <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
              Apertura y clic por cliente
            </h3>
            <p className="text-xs text-crece-muted mt-0.5">
              Últimos 30 días · Mail 1, auditoría y credibilidad (datos de Resend)
            </p>
          </div>
          {byClient.length ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-sm">
                <thead className="border-b border-gray-100 text-xs uppercase tracking-wide text-crece-muted dark:border-white/10">
                  <tr>
                    <th className="px-4 py-2">Cliente</th>
                    <th className="px-3 py-2">Mail</th>
                    <th className="px-3 py-2">Aprobación</th>
                    <th className="px-3 py-2 text-right">Enviados</th>
                    <th className="px-3 py-2 text-right">Abiertos</th>
                    <th className="px-3 py-2 text-right">Apertura</th>
                    <th className="px-3 py-2 text-right">Clics</th>
                    <th className="px-3 py-2 text-right">Clic</th>
                    <th className="px-3 py-2 text-right">CTOR</th>
                  </tr>
                </thead>
                <tbody>
                  {byClient.map((row) => {
                    const approvalLabel =
                      row.approval_status === 'confirmed'
                        ? (row.piloto_actions_count || 0) > 0
                          ? `${row.piloto_actions_count} CreceRank`
                          : 'Solo cliente'
                        : row.approval_status === 'pending'
                          ? (row.proposed_actions_count || 0) > 0
                            ? `${row.proposed_actions_count} sin elegir`
                            : 'Sin confirmar'
                          : '—'
                    const approvalClass =
                      row.approval_status === 'confirmed' && (row.piloto_actions_count || 0) > 0
                        ? 'bg-sky-100 text-sky-900 dark:bg-sky-900/40 dark:text-sky-100'
                        : row.approval_status === 'confirmed'
                          ? 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200'
                          : row.approval_status === 'pending'
                            ? 'bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-100'
                            : 'bg-zinc-50 text-zinc-500 dark:bg-zinc-900 dark:text-zinc-400'
                    return (
                    <tr
                      key={row.to_email || row.brand_id || 'client'}
                      className="border-b border-gray-50 dark:border-white/5 last:border-0"
                    >
                      <td className="px-4 py-2.5">
                        <strong className="text-crece-ink dark:text-zinc-100">{row.brand_name || '—'}</strong>
                        <div className="text-xs text-crece-muted">{row.to_email || '—'}</div>
                      </td>
                      <td className="px-3 py-2.5 text-crece-muted">{row.mail_label || 'Mail 1'}</td>
                      <td className="px-3 py-2.5">
                        <span className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ${approvalClass}`}>
                          {approvalLabel}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">{fmtNum(row.sent)}</td>
                      <td className="px-3 py-2.5 text-right tabular-nums">{fmtNum(row.opened)}</td>
                      <td className="px-3 py-2.5 text-right tabular-nums font-semibold">{fmtPct(row.open_rate)}</td>
                      <td className="px-3 py-2.5 text-right tabular-nums">{fmtNum(row.clicked)}</td>
                      <td className="px-3 py-2.5 text-right tabular-nums font-semibold">{fmtPct(row.click_rate)}</td>
                      <td className="px-3 py-2.5 text-right tabular-nums" title="Clics sobre abiertos">
                        {fmtPct(row.ctor)}
                      </td>
                    </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="px-4 py-3 text-sm text-crece-muted">
              Todavía no hay entregas con tracking de Resend para armar la tabla.
            </p>
          )}

          <div className="border-t border-gray-100 px-4 py-3 dark:border-white/10">
            <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">Últimos envíos (control)</h3>
            <p className="text-xs text-crece-muted mt-0.5">Toca un envío para ver el mail y el detalle de apertura/clic.</p>
          </div>
          {pilotoSends.length ? (
            <ul className="divide-y divide-gray-100 dark:divide-white/10">
              {pilotoSends.slice(0, 20).map((s) => {
                const badge = engagementBadge(s)
                const open = openSendId === s.id
                return (
                  <li key={s.id}>
                    <button
                      type="button"
                      onClick={() => openSendDetail(s.id)}
                      className={`flex w-full flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-left text-sm hover:bg-gray-50 dark:hover:bg-zinc-800/40 ${
                        open ? 'bg-emerald-50/70 dark:bg-emerald-950/20' : ''
                      }`}
                    >
                      <span className="min-w-0">
                        <strong className="text-crece-ink dark:text-zinc-100">{s.brand_name || s.to_email}</strong>
                        <span className="text-crece-muted">
                          {' '}
                          · {s.to_email} · {s.mail_label || 'Mail'} · {s.subject}
                        </span>
                      </span>
                      <span className="flex flex-wrap items-center gap-2 text-xs text-crece-muted">
                        <span className={`rounded-full px-2 py-0.5 font-semibold ${badge.className}`}>
                          {badge.label}
                        </span>
                        {s.delivery_ok === false ? (
                          <span className="rounded-full bg-red-100 px-2 py-0.5 font-semibold text-red-800 dark:bg-red-900/40 dark:text-red-200">
                            Envío dudoso
                          </span>
                        ) : null}
                        {s.brand_match === false ? (
                          <span className="rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-900 dark:bg-amber-900/40 dark:text-amber-200">
                            Marca ≠ asunto
                          </span>
                        ) : null}
                        {s.has_html ? (
                          <span className="rounded-full bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-200">
                            HTML
                          </span>
                        ) : (
                          <span className="rounded-full bg-zinc-100 px-2 py-0.5 font-semibold text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300">
                            Sin HTML
                          </span>
                        )}
                        <span>
                          {fmtNum(s.open_count)} apert. · {fmtNum(s.click_count)} clic
                        </span>
                        <span>{fmtDate(s.sent_at)}</span>
                      </span>
                    </button>
                    {open ? (
                      <div className="border-t border-gray-100 bg-zinc-50/80 px-4 py-4 dark:border-white/10 dark:bg-zinc-900/40">
                        {sendDetailBusy ? (
                          <p className="text-sm text-crece-muted">Cargando envío…</p>
                        ) : sendDetailError ? (
                          <p className="text-sm text-red-600 dark:text-red-400">{sendDetailError}</p>
                        ) : sendDetail ? (
                          <div className="grid gap-4 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
                            <div className="space-y-3 text-sm">
                              <div>
                                <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted">Cliente</p>
                                <p className="font-semibold text-crece-ink dark:text-zinc-100">
                                  {sendDetail.brand_name}
                                </p>
                                <p className="text-crece-muted">{sendDetail.to_email}</p>
                                <p className="text-xs text-crece-muted mt-1">
                                  {sendDetail.mail_label || 'Mail'}
                                  {sendDetail.brand_match === false ? ' · el asunto no menciona esta marca' : ' · asunto coincide con la marca'}
                                  {sendDetail.delivery_ok === false ? ' · entrega no confirmada' : ' · entrega OK'}
                                  {sendDetail.has_html || sendDetail.html ? ' · HTML disponible' : ' · sin HTML guardado'}
                                </p>
                              </div>
                              <div>
                                <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted">Asunto</p>
                                <p>{sendDetail.subject}</p>
                              </div>
                              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                                <div className="rounded-xl border border-gray-200 bg-white px-3 py-2 dark:border-white/10 dark:bg-zinc-950">
                                  <p className="text-[11px] uppercase text-crece-muted">Estado</p>
                                  <p className="font-semibold">{sendDetail.last_event || sendDetail.status || '—'}</p>
                                </div>
                                <div className="rounded-xl border border-gray-200 bg-white px-3 py-2 dark:border-white/10 dark:bg-zinc-950">
                                  <p className="text-[11px] uppercase text-crece-muted">Aperturas</p>
                                  <p className="font-semibold tabular-nums">{fmtNum(sendDetail.open_count)}</p>
                                  <p className="text-[11px] text-crece-muted">{fmtDate(sendDetail.opened_at)}</p>
                                </div>
                                <div className="rounded-xl border border-gray-200 bg-white px-3 py-2 dark:border-white/10 dark:bg-zinc-950">
                                  <p className="text-[11px] uppercase text-crece-muted">Clics</p>
                                  <p className="font-semibold tabular-nums">{fmtNum(sendDetail.click_count)}</p>
                                  <p className="text-[11px] text-crece-muted">{fmtDate(sendDetail.clicked_at)}</p>
                                </div>
                              </div>
                              {Array.isArray(sendDetail.links) && sendDetail.links.length ? (
                                <div>
                                  <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">
                                    Enlaces con clic
                                  </p>
                                  <ul className="space-y-1 text-xs break-all">
                                    {sendDetail.links.map((link) => (
                                      <li key={link}>
                                        <a href={link} target="_blank" rel="noreferrer" className="text-emerald-700 dark:text-emerald-300">
                                          {link}
                                        </a>
                                      </li>
                                    ))}
                                  </ul>
                                </div>
                              ) : null}
                              {Array.isArray(sendDetail.events) && sendDetail.events.length ? (
                                <div>
                                  <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">
                                    Eventos
                                  </p>
                                  <ul className="max-h-40 space-y-1 overflow-y-auto text-xs text-crece-muted">
                                    {[...sendDetail.events].reverse().map((ev, idx) => (
                                      <li key={`${ev.type || 'ev'}-${ev.at || idx}`}>
                                        <strong className="text-crece-ink dark:text-zinc-200">{ev.type || 'evento'}</strong>
                                        {' · '}
                                        {fmtDate(ev.at)}
                                        {ev.link ? ` · ${ev.link}` : ''}
                                      </li>
                                    ))}
                                  </ul>
                                </div>
                              ) : null}
                              {sendDetail.html_source === 'rebuild' ? (
                                <p className="text-[11px] text-amber-700 dark:text-amber-300">
                                  HTML reconstruido desde el lote guardado (el envío original no tenía cuerpo en el panel).
                                </p>
                              ) : null}
                              {sendDetail.html_source === 'missing' || (!sendDetail.html && !sendDetail.has_html) ? (
                                <p className="text-[11px] text-amber-700 dark:text-amber-300">
                                  No hay cuerpo HTML para este envío. Los nuevos envíos desde la simulación sí lo guardan.
                                </p>
                              ) : null}
                            </div>
                            <div className="overflow-hidden rounded-xl border border-gray-200 bg-white dark:border-white/10">
                              {sendDetail.html ? (
                                <iframe
                                  title={`Mail ${sendDetail.id}`}
                                  className="h-[min(32rem,60vh)] w-full bg-white"
                                  srcDoc={sendDetail.html}
                                  sandbox=""
                                />
                              ) : (
                                <p className="p-4 text-sm text-crece-muted">Sin HTML para este envío.</p>
                              )}
                            </div>
                          </div>
                        ) : null}
                      </div>
                    ) : null}
                  </li>
                )
              })}
            </ul>
          ) : (
            <p className="px-4 py-3 text-sm text-crece-muted">Todavía no hay envíos registrados.</p>
          )}
        </section>
      ) : null}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <section className="crece-card overflow-hidden">
          <div className="border-b border-gray-100 px-4 py-3 dark:border-white/10">
            <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">Cola Profesional</h3>
          </div>
          {loading ? (
            <p className="p-4 text-sm text-crece-muted">Cargando…</p>
          ) : brands.length === 0 ? (
            <p className="p-4 text-sm text-crece-muted">No hay usuarios con plan Profesional.</p>
          ) : (
            <ul className="max-h-[min(36rem,70vh)] divide-y divide-gray-100 overflow-y-auto dark:divide-white/10">
              {brands.map((row) => {
                const on = row.brand_id === selectedId
                return (
                  <li key={row.brand_id}>
                    <button
                      type="button"
                      onClick={() => openPreview(row.brand_id)}
                      className={`flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-gray-50 dark:hover:bg-zinc-800/50 ${
                        on ? 'bg-emerald-50/80 dark:bg-emerald-950/20' : ''
                      }`}
                    >
                      <span className="flex flex-wrap items-center gap-2">
                        <strong className="text-sm text-crece-ink dark:text-zinc-100">{row.brand_name}</strong>
                        {row.ready ? (
                          <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-bold uppercase text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200">
                            Listo
                          </span>
                        ) : (
                          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-bold uppercase text-amber-900 dark:bg-amber-900/40 dark:text-amber-100">
                            Falta
                          </span>
                        )}
                        {row.mail1_sent_at ? (
                          <span className="text-[11px] text-crece-muted">Enviado {fmtDate(row.mail1_sent_at)}</span>
                        ) : null}
                      </span>
                      <span className="text-xs text-crece-muted">
                        {(row.access_emails && row.access_emails.length
                          ? row.access_emails
                          : [row.owner_email]
                        )
                          .filter(Boolean)
                          .join(', ')}
                      </span>
                      <span className="text-xs text-crece-muted">
                        {connDots(row.connections)}
                        {row.visibility_pct != null ? ` · Vis ${row.visibility_pct}%` : ''}
                      </span>
                      {!row.ready && row.blockers?.length ? (
                        <span className="text-[11px] text-amber-700 dark:text-amber-300">
                          {row.blockers.join(', ')}
                        </span>
                      ) : null}
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </section>

        <section className="crece-card p-4 sm:p-5 space-y-4">
          <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">Mail 1 · Preview y envío</h3>
          {!selectedId ? (
            <p className="text-sm text-crece-muted">Elige una marca de la cola.</p>
          ) : previewBusy ? (
            <p className="text-sm text-crece-muted">Armando preview…</p>
          ) : preview ? (
            <>
              <div className="space-y-1 text-sm">
                <p>
                  <strong>{preview.brand_name}</strong>
                </p>
                <p className="text-crece-muted">{preview.subject}</p>
                <p>
                  Visibilidad en IA {preview.audit?.overall}/100 ({preview.audit?.rating})
                  {preview.visibility_pct != null ? ` · Vis ${preview.visibility_pct}%` : ''}
                  {preview.gsc_impressions != null ? ` · Imp. GSC ${fmtNum(preview.gsc_impressions)}` : ''}
                </p>
                {!preview.gate?.eligible ? (
                  <p className="text-amber-700 dark:text-amber-300 text-xs">
                    Aún no está listo para enviar: {(preview.gate?.blockers || []).join(', ') || 'revisa conexiones'}
                  </p>
                ) : null}
              </div>
              <div className="flex flex-wrap items-end gap-3">
                <label className="text-xs font-semibold uppercase tracking-wide text-crece-muted">
                  Destino
                  <select
                    className="mt-1 block h-10 min-w-[200px] rounded-xl border border-gray-200 bg-white px-3 text-sm dark:border-white/10 dark:bg-zinc-900"
                    value={sendTo}
                    onChange={(e) => setSendTo(e.target.value)}
                  >
                    <option value="owner">
                      Personas con acceso (
                      {(selected?.access_emails && selected.access_emails.length
                        ? selected.access_emails
                        : [selected?.owner_email]
                      )
                        .filter(Boolean)
                        .join(', ') || '—'}
                      )
                    </option>
                    <option value="me">A mí (admin)</option>
                  </select>
                </label>
                <button
                  type="button"
                  className="h-10 rounded-full bg-crece-mint px-4 text-sm font-bold text-zinc-950 disabled:opacity-50"
                  disabled={sendBusy || !preview.gate?.eligible}
                  onClick={sendMail}
                >
                  {sendBusy ? 'Enviando…' : selected?.mail1_sent_at ? 'Reenviar Mail 1' : 'Enviar Mail 1'}
                </button>
              </div>
              {sendResult ? (
                <p className={`text-sm ${sendResult.ok ? 'text-emerald-700 dark:text-emerald-300' : 'text-red-600'}`}>
                  {sendResult.ok
                    ? `Enviado a ${sendResult.to}`
                    : `Falló: ${sendResult.error || 'Resend'}`}
                </p>
              ) : null}
              <div className="overflow-hidden rounded-xl border border-gray-200 dark:border-white/10">
                <iframe
                  title="Preview Mail 1"
                  className="h-[min(28rem,55vh)] w-full bg-white"
                  srcDoc={preview.html || ''}
                  sandbox=""
                />
              </div>
            </>
          ) : (
            <p className="text-sm text-crece-muted">Sin preview.</p>
          )}
        </section>
      </div>

    </div>
  )
}

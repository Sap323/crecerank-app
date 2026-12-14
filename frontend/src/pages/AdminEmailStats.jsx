import { useCallback, useEffect, useState } from 'react'
import { adminEmailStats, adminEmailStatsSync, adminUpcomingEmailPreview } from '../api'

const DAY_OPTIONS = [7, 14, 30, 90]

const TEMPLATE_LABELS = {
  geo_digest: 'Digest GEO',
  geo_digest_unreachable: 'Digest: sitio inaccesible',
  scan_ready_success: 'Análisis listo',
  scan_ready_error: 'Análisis con error',
  signup_magic_link: 'Registro (enlace mágico)',
  brand_share_invite: 'Invitación a marca',
  brand_share_accepted: 'Invitación aceptada',
  no_brand_nudge_never_started: 'Sin marca: nunca arrancó',
  no_brand_nudge_setup_abandoned: 'Sin marca: setup a medias',
  trial_winback_ending_tomorrow: 'Prueba: vence mañana',
  trial_winback_expired_d2: 'Prueba: 2 días vencida',
  trial_winback_expired_d14: 'Prueba: 14 días vencida',
  founder_intro: 'Agenda del fundador',
}

const CAMPAIGN_LABELS = {
  no_brand_nudge: 'Sin marca',
  trial_winback: 'Prueba',
  geo_digest: 'Digest GEO',
  founder_intro: 'Agenda del fundador',
}

const PAGE_SIZE = 20

const TOPIC_LABELS = {
  technical: 'Base técnica',
  measurement: 'Medición',
  credibility: 'Credibilidad',
  ugc: 'Dónde comentar',
  content: 'Contenido',
  directories: 'Directorios',
  competitors: 'Competidores',
  all: 'Combinado',
}

const EVENT_LABELS = {
  sent: 'Enviado',
  delivery_delayed: 'Demorado',
  delivered: 'Entregado',
  opened: 'Abierto',
  clicked: 'Clic',
  bounced: 'Rebotó',
  complained: 'Spam',
  failed: 'Falló',
}

function templateLabel(id) {
  if (!id) return '—'
  if (TEMPLATE_LABELS[id]) return TEMPLATE_LABELS[id]
  return String(id).replace(/_/g, ' ')
}

function calAgendaNote(row) {
  if (!row || (row.template !== 'founder_intro' && row.campaign !== 'founder_intro')) return null
  if (row.cal_booked === true) return 'Con agenda en Cal.com'
  if (row.cal_booked === false) return 'Sin agenda en Cal.com'
  return null
}

function pct(v) {
  return v === null || v === undefined ? '—' : `${Number(v).toFixed(1)}%`
}

function fmtDay(isoDate) {
  if (!isoDate) return '—'
  try {
    const [y, m, d] = String(isoDate).split('-').map(Number)
    return new Date(y, m - 1, d).toLocaleDateString('es-ES', { weekday: 'short', day: '2-digit', month: 'short' })
  } catch {
    return isoDate
  }
}

function fmtDate(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('es-ES', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
  } catch {
    return iso
  }
}

function eventClass(ev) {
  if (ev === 'clicked') return 'bg-emerald-500/15 text-emerald-800 dark:text-emerald-300'
  if (ev === 'opened') return 'bg-sky-500/15 text-sky-800 dark:text-sky-300'
  if (ev === 'delivered') return 'bg-zinc-500/15 text-zinc-700 dark:text-zinc-300'
  if (ev === 'bounced' || ev === 'complained' || ev === 'failed') return 'bg-red-500/15 text-red-700 dark:text-red-300'
  return 'bg-amber-500/15 text-amber-800 dark:text-amber-300'
}

function EmailPreviewModal({ preview, loading, error, onClose }) {
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-[220] flex items-center justify-center p-4 bg-black/45 backdrop-blur-[2px]"
      role="presentation"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="upcoming-email-preview-title"
        className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-black/10 bg-white shadow-2xl dark:border-white/12 dark:bg-zinc-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-black/10 px-4 py-3 dark:border-white/10">
          <div className="min-w-0">
            <h2 id="upcoming-email-preview-title" className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
              Preview del mail
            </h2>
            <p className="text-[11px] text-crece-muted mt-0.5">Así se vería. No se envía al abrirlo.</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-black/10 px-2 py-1 text-xs font-semibold text-crece-ink dark:border-white/15 dark:text-zinc-100"
          >
            Cerrar
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-auto px-4 py-3">
          {loading ? <p className="text-sm text-crece-muted">Cargando preview…</p> : null}
          {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}
          {preview ? (
            <>
              <p className="text-xs text-crece-muted mb-1">
                Para <span className="font-semibold text-crece-ink dark:text-zinc-100">{preview.to_email}</span>
                {preview.name ? ` · ${preview.name}` : ''}
              </p>
              <p className="text-sm mb-3">
                <span className="text-crece-muted">Asunto:</span>{' '}
                <span className="font-semibold text-crece-ink dark:text-zinc-100">{preview.subject}</span>
              </p>
              <iframe
                title="email-preview"
                srcDoc={preview.html}
                sandbox=""
                className="h-[min(70vh,720px)] w-full rounded-xl border border-gray-200 bg-white dark:border-white/10"
              />
            </>
          ) : null}
        </div>
      </div>
    </div>
  )
}

function Kpi({ label, value, hint }) {
  return (
    <div className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 px-4 py-3">
      <p className="text-[11px] uppercase tracking-wide text-crece-muted">{label}</p>
      <p className="text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">{value}</p>
      {hint ? <p className="text-[11px] text-crece-muted mt-0.5">{hint}</p> : null}
    </div>
  )
}

function RatesTable({ rows, keyField, labels, title, emptyText }) {
  return (
    <div className="mb-6">
      <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100 mb-2">{title}</h3>
      {!rows?.length ? (
        <p className="text-xs text-crece-muted">{emptyText}</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900">
          <table className="w-full text-left text-sm min-w-[720px]">
            <thead className="border-b border-black/10 dark:border-white/10 text-xs uppercase tracking-wide text-crece-muted">
              <tr>
                <th className="px-3 py-2">{keyField === 'topic' ? 'Tema' : 'Plantilla'}</th>
                <th className="px-3 py-2 text-right">Enviados</th>
                <th className="px-3 py-2 text-right">Entregados</th>
                <th className="px-3 py-2 text-right">Abiertos</th>
                <th className="px-3 py-2 text-right">Tasa apertura</th>
                <th className="px-3 py-2 text-right">Clics</th>
                <th className="px-3 py-2 text-right">Tasa clic</th>
                <th className="px-3 py-2 text-right">CTOR</th>
                <th className="px-3 py-2 text-right">Rebotes</th>
                <th className="px-3 py-2 text-right">Spam</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r[keyField]} className="border-b border-black/5 dark:border-white/5 last:border-0">
                  <td className="px-3 py-2 font-medium text-crece-ink dark:text-zinc-100">
                    {labels[r[keyField]] || templateLabel(r[keyField])}
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.sent}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.delivered}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.opened}</td>
                  <td className="px-3 py-2 text-right tabular-nums font-semibold">{pct(r.open_rate)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.clicked}</td>
                  <td className="px-3 py-2 text-right tabular-nums font-semibold">{pct(r.click_rate)}</td>
                  <td className="px-3 py-2 text-right tabular-nums" title="Clics sobre abiertos">
                    {pct(r.ctor)}
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.bounced}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.complained}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default function AdminEmailStats() {
  const [days, setDays] = useState(30)
  const [template, setTemplate] = useState('')
  const [includeTests, setIncludeTests] = useState(false)
  const [page, setPage] = useState(0)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [syncBusy, setSyncBusy] = useState(false)
  const [syncMsg, setSyncMsg] = useState('')
  const [previewRow, setPreviewRow] = useState(null)
  const [preview, setPreview] = useState(null)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [previewErr, setPreviewErr] = useState('')

  const openPreview = useCallback(async (row) => {
    setPreviewRow(row)
    setPreview(null)
    setPreviewErr('')
    setPreviewBusy(true)
    try {
      const d = await adminUpcomingEmailPreview({
        toEmail: row.to_email,
        template: row.template,
        sendOn: row.send_on,
        userId: row.user_id,
        ...(row.brand_id ? { brandId: row.brand_id } : {}),
        ...(row.topic ? { topic: row.topic } : {}),
      })
      setPreview(d)
    } catch (e) {
      setPreviewErr(e.message || 'No se pudo armar el preview')
    } finally {
      setPreviewBusy(false)
    }
  }, [])

  const closePreview = useCallback(() => {
    setPreviewRow(null)
    setPreview(null)
    setPreviewErr('')
    setPreviewBusy(false)
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const d = await adminEmailStats({
        days,
        template,
        includeTests,
        recentOffset: page * PAGE_SIZE,
        recentLimit: PAGE_SIZE,
      })
      setData(d)
    } catch (e) {
      setError(e.message || 'No se pudieron cargar las métricas')
    } finally {
      setLoading(false)
    }
  }, [days, template, includeTests, page])

  useEffect(() => {
    load()
  }, [load])

  const totals = data?.totals || {}

  return (
    <div data-testid="admin-email-stats">
      <p className="text-sm text-crece-muted mb-3">
        Métricas de los mails de producto: digest GEO, análisis listo, registro, prueba y setup a medias.
        No incluyen avisos internos, análisis con error, invitaciones a marca ni el mail de quien nunca arrancó el setup.
        Aperturas y clics llegan por el webhook de Resend; si no está
        configurado, usá <strong className="text-crece-ink dark:text-zinc-200">Sincronizar</strong> para leer el último evento
        por API.
      </p>
      {data && !data.webhook_configured ? (
        <p className="text-xs text-amber-800 dark:text-amber-200/90 bg-amber-500/15 rounded-lg px-3 py-2 mb-3">
          Webhook sin configurar: definí <code className="text-[11px]">RESEND_WEBHOOK_SECRET</code> en el backend y apuntá
          Resend a <code className="text-[11px]">https://crecerank.onrender.com/webhooks/resend</code> (no a app.crecerank.com:
          ahí vive el static site y el POST no llega). Eventos email.*. Activá “Open tracking” y “Click tracking” en el
          dominio de Resend.
        </p>
      ) : null}

      <div className="flex flex-wrap items-center gap-2 mb-4">
        <div className="inline-flex rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-0.5">
          {DAY_OPTIONS.map((d) => (
            <button
              key={d}
              type="button"
              onClick={() => {
                setPage(0)
                setDays(d)
              }}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${
                days === d ? 'bg-crece-mint text-zinc-950' : 'text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100'
              }`}
            >
              {d} días
            </button>
          ))}
        </div>
        <select
          value={template}
          onChange={(e) => {
            setPage(0)
            setTemplate(e.target.value)
          }}
          className="rounded-xl border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 px-3 py-1.5 text-sm text-crece-ink dark:text-zinc-100"
          aria-label="Plantilla"
        >
          <option value="">Todas las plantillas</option>
          {(data?.templates_available || []).map((t) => (
            <option key={t} value={t}>
              {templateLabel(t)}
            </option>
          ))}
        </select>
        <label className="inline-flex items-center gap-1.5 text-xs text-crece-muted">
          <input
            type="checkbox"
            checked={includeTests}
            onChange={(e) => {
              setPage(0)
              setIncludeTests(e.target.checked)
            }}
          />
          Incluir envíos de prueba
        </label>
        <button
          type="button"
          onClick={load}
          className="rounded-xl border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 px-3 py-1.5 text-sm font-semibold text-crece-ink dark:text-zinc-100"
        >
          Actualizar
        </button>
        <button
          type="button"
          disabled={syncBusy}
          onClick={async () => {
            setSyncBusy(true)
            setSyncMsg('')
            try {
              const r = await adminEmailStatsSync({ days: Math.min(days, 90) })
              setSyncMsg(
                r.error
                  ? r.error
                  : `Consultados ${r.checked} mails en Resend; ${r.updated} actualizados${r.errors?.length ? ` (${r.errors.length} errores)` : ''}.`,
              )
              load()
            } catch (e) {
              setSyncMsg(e.message || 'No se pudo sincronizar')
            } finally {
              setSyncBusy(false)
            }
          }}
          className="rounded-xl bg-crece-mint px-3 py-1.5 text-sm font-semibold text-zinc-950 disabled:opacity-50"
        >
          {syncBusy ? 'Sincronizando…' : 'Sincronizar con Resend'}
        </button>
        {syncMsg ? <span className="text-xs text-crece-muted">{syncMsg}</span> : null}
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400 mb-3">{error}</p> : null}
      {loading && !data ? <p className="text-sm text-crece-muted">Cargando…</p> : null}

      {data ? (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 mb-6">
            <Kpi label="Enviados" value={totals.sent ?? 0} />
            <Kpi label="Entregados" value={totals.delivered ?? 0} />
            <Kpi label="Tasa apertura" value={pct(totals.open_rate)} hint={`${totals.opened ?? 0} abiertos`} />
            <Kpi label="Tasa clic" value={pct(totals.click_rate)} hint={`${totals.clicked ?? 0} con clic`} />
            <Kpi label="CTOR" value={pct(totals.ctor)} hint="clics / abiertos" />
            <Kpi label="Rebotes" value={pct(totals.bounce_rate)} hint={`${totals.bounced ?? 0} rebotes · ${totals.complained ?? 0} spam`} />
          </div>

          <RatesTable
            rows={data.by_template}
            keyField="template"
            labels={TEMPLATE_LABELS}
            title="Por plantilla"
            emptyText="Todavía no hay mails registrados en este período."
          />
          <RatesTable
            rows={data.by_topic}
            keyField="topic"
            labels={TOPIC_LABELS}
            title="Digest GEO por tema"
            emptyText="Sin envíos del digest GEO en este período."
          />

          {data.top_links?.length ? (
            <div className="mb-6">
              <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100 mb-2">Links más clicados</h3>
              <ul className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 divide-y divide-black/5 dark:divide-white/5">
                {data.top_links.map((l) => (
                  <li key={l.link} className="flex items-center gap-3 px-3 py-2 text-xs">
                    <span className="tabular-nums font-semibold w-8 text-right">{l.clicks}</span>
                    <a href={l.link} target="_blank" rel="noreferrer" className="min-w-0">
                      <span className="block truncate font-medium text-crece-ink dark:text-zinc-100">{l.label || l.link}</span>
                      {l.label && l.label !== l.link ? (
                        <span className="block truncate text-crece-muted">{l.link}</span>
                      ) : null}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="mb-6">
            <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100 mb-1">Próximos mails a enviar</h3>
            <p className="text-xs text-crece-muted mb-2">
              Próximos 7 días: sin marca y prueba a las 11:00; digest GEO miércoles y viernes a las 10:00 (hora Uruguay).
              El digest solo aparece si el último análisis ya tiene un tema pendiente; el asunto es el de ese análisis.
              Haz clic para ver el mail.
            </p>
            {!data.upcoming?.length ? (
              <p className="text-xs text-crece-muted">No hay mails de campaña programados para los próximos 7 días.</p>
            ) : (
              <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900">
                <table className="w-full text-left text-xs min-w-[760px]">
                  <thead className="border-b border-black/10 dark:border-white/10 uppercase tracking-wide text-crece-muted">
                    <tr>
                      <th className="px-3 py-2">Fecha</th>
                      <th className="px-3 py-2">Hora</th>
                      <th className="px-3 py-2">Campaña</th>
                      <th className="px-3 py-2">Plantilla</th>
                      <th className="px-3 py-2">Para</th>
                      <th className="px-3 py-2">Asunto</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.upcoming.map((m) => (
                      <tr key={`${m.send_on}-${m.template}-${m.brand_id || ''}-${m.topic || ''}-${m.to_email}`} className="border-b border-black/5 dark:border-white/5 last:border-0">
                        <td className="px-3 py-1.5 whitespace-nowrap">{fmtDay(m.send_on)}</td>
                        <td className="px-3 py-1.5 whitespace-nowrap tabular-nums">{m.send_at || '11:00'}</td>
                        <td className="px-3 py-1.5 whitespace-nowrap">{CAMPAIGN_LABELS[m.campaign] || m.campaign}</td>
                        <td className="px-3 py-1.5 whitespace-nowrap">
                          {templateLabel(m.template)}
                          {m.topic ? <span className="text-crece-muted"> · {TOPIC_LABELS[m.topic] || m.topic}</span> : null}
                          {calAgendaNote(m) ? <div className="text-[11px] text-crece-muted">{calAgendaNote(m)}</div> : null}
                        </td>
                        <td className="px-3 py-1.5 whitespace-nowrap">
                          {m.to_email || '—'}
                          {m.name ? <span className="text-crece-muted"> · {m.name}</span> : null}
                          {m.brand_name ? <span className="text-crece-muted"> · {m.brand_name}</span> : null}
                        </td>
                        <td className="px-3 py-1.5 max-w-[320px]">
                          <button
                            type="button"
                            onClick={() => openPreview(m)}
                            className="max-w-full truncate text-left font-medium text-crece-mint-hover hover:underline"
                            title="Ver el mail que se va a enviar"
                          >
                            {m.subject || 'Ver mail'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {previewRow ? (
            <EmailPreviewModal
              preview={preview}
              loading={previewBusy}
              error={previewErr}
              onClose={closePreview}
            />
          ) : null}

          <div>
            <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100 mb-2">Últimos envíos</h3>
            {!data.recent?.length ? (
              <p className="text-xs text-crece-muted">Sin envíos.</p>
            ) : (
              <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900">
                <table className="w-full text-left text-xs min-w-[860px]">
                  <thead className="border-b border-black/10 dark:border-white/10 uppercase tracking-wide text-crece-muted">
                    <tr>
                      <th className="px-3 py-2">Enviado</th>
                      <th className="px-3 py-2">Para</th>
                      <th className="px-3 py-2">Plantilla / tema</th>
                      <th className="px-3 py-2">Asunto</th>
                      <th className="px-3 py-2">Estado</th>
                      <th className="px-3 py-2 text-right">Aperturas</th>
                      <th className="px-3 py-2 text-right">Clics</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent.map((m) => (
                      <tr key={m.id} className="border-b border-black/5 dark:border-white/5 last:border-0">
                        <td className="px-3 py-1.5 whitespace-nowrap tabular-nums">{fmtDate(m.sent_at)}</td>
                        <td className="px-3 py-1.5 whitespace-nowrap">{m.to_email || '—'}</td>
                        <td className="px-3 py-1.5 whitespace-nowrap">
                          {templateLabel(m.template)}
                          {m.topic ? <span className="text-crece-muted"> · {TOPIC_LABELS[m.topic] || m.topic}</span> : null}
                          {calAgendaNote(m) ? <div className="text-[11px] text-crece-muted">{calAgendaNote(m)}</div> : null}
                          {m.is_test ? <span className="ml-1 rounded bg-amber-500/15 px-1 text-[10px] text-amber-800 dark:text-amber-300">test</span> : null}
                        </td>
                        <td className="px-3 py-1.5 max-w-[280px] truncate" title={m.subject || ''}>
                          {m.subject || '—'}
                        </td>
                        <td className="px-3 py-1.5">
                          <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${eventClass(m.last_event)}`}>
                            {EVENT_LABELS[m.last_event] || m.last_event || '—'}
                          </span>
                        </td>
                        <td className="px-3 py-1.5 text-right tabular-nums">{m.open_count}</td>
                        <td className="px-3 py-1.5 text-right tabular-nums" title={(m.links || []).join('\n')}>
                          {m.click_count}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {(data.recent_total ?? 0) > PAGE_SIZE ? (
              <div className="flex flex-wrap items-center justify-between gap-2 mt-2">
                <p className="text-xs text-crece-muted">
                  {(data.recent_offset ?? page * PAGE_SIZE) + 1}–
                  {Math.min((data.recent_offset ?? page * PAGE_SIZE) + (data.recent?.length || 0), data.recent_total)} de{' '}
                  {data.recent_total}
                </p>
                <div className="inline-flex items-center gap-1">
                  <button
                    type="button"
                    disabled={page <= 0}
                    onClick={() => setPage((p) => Math.max(0, p - 1))}
                    className="rounded-lg border border-black/10 dark:border-white/15 px-2.5 py-1 text-xs font-semibold text-crece-ink dark:text-zinc-100 disabled:opacity-40"
                  >
                    Anterior
                  </button>
                  <span className="text-xs tabular-nums text-crece-muted px-1">
                    Página {page + 1} de {Math.ceil(data.recent_total / PAGE_SIZE)}
                  </span>
                  <button
                    type="button"
                    disabled={page + 1 >= Math.ceil(data.recent_total / PAGE_SIZE)}
                    onClick={() => setPage((p) => p + 1)}
                    className="rounded-lg border border-black/10 dark:border-white/15 px-2.5 py-1 text-xs font-semibold text-crece-ink dark:text-zinc-100 disabled:opacity-40"
                  >
                    Siguiente
                  </button>
                </div>
              </div>
            ) : null}
          </div>
        </>
      ) : null}
    </div>
  )
}

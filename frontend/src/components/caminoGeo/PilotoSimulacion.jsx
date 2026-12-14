import { useMemo, useState } from 'react'
import {
  adminCaminoCredibilityTestMail,
  adminCaminoGenerateArticle,
  adminCaminoGenerateArticleStatus,
  adminCaminoListadoOutreach,
  adminCmsWordpressDraft,
} from '../../api'
import WordpressConnect from './WordpressConnect.jsx'
import {
  EXEC_PILOTO,
  EXEC_SELF,
  OWNER_ONLY_NOTE,
  SIM_STAGES,
  applyLine,
  articleFromIdea,
  auditClientMailPreviewHtml,
  auditScoreboardHtml,
  buildSimulacion,
  clientMail,
  credibilityArticlePreviewHtml,
  defaultExecModes,
  formatOutreachMails,
  isOwnerOnly,
  mentionMailPreviewHtml,
  nothingToRun,
  phaseNote,
  phasesForJob,
  pickedOption,
  pickedOptions,
  scheduledConfirmCopy,
  selectedArePublished,
  selectedReviewItems,
  summarizeExecModes,
  taskLine,
  workBody,
} from './pilotoSimulacion.js'

function readyToLeavePick(job, choice, marks) {
  if (job.review) return selectedReviewItems(job, marks).length > 0
  if (job.multi) return Array.isArray(choice) && choice.length > 0
  if (job.choose) return Boolean(choice)
  return !job.empty
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function openJobCard(jobId, setOpenId) {
  setOpenId(jobId)
  // Evita que el expand empuje la vista hacia "Tus misiones" más abajo.
  requestAnimationFrame(() => {
    const el = document.getElementById(`cr-sim-job-${jobId}`)
    if (el) el.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  })
}

export default function PilotoSimulacion({ snapshot }) {
  const sim = useMemo(() => buildSimulacion(snapshot), [snapshot])
  const wpConnected = Boolean(snapshot?.wordpress?.connected)
  const [phase, setPhase] = useState({})
  const [choice, setChoice] = useState({})
  const [marks, setMarks] = useState({})
  const [ownerOnly, setOwnerOnly] = useState({})
  const [articleByOption, setArticleByOption] = useState({})
  const [outreachByJob, setOutreachByJob] = useState({})
  const [genState, setGenState] = useState({})
  const [wpDraft, setWpDraft] = useState({})
  const [mailSend, setMailSend] = useState({})
  const [execMode, setExecMode] = useState({})
  const [openId, setOpenId] = useState('')

  async function pushWordpressDraft(job, picked) {
    if (!sim.brandId || !picked?.workHtml) {
      throw new Error('Falta el HTML del artículo')
    }
    setWpDraft((prev) => ({ ...prev, [job.id]: { status: 'pushing', error: '', result: null } }))
    try {
      const result = await adminCmsWordpressDraft({
        brandId: sim.brandId,
        title: picked.headline || picked.label || picked.keyword || 'Borrador CreceRank',
        contentHtml: picked.workHtml,
        excerpt: picked.hint || '',
      })
      setWpDraft((prev) => ({ ...prev, [job.id]: { status: 'ready', error: '', result } }))
    } catch (err) {
      setWpDraft((prev) => ({
        ...prev,
        [job.id]: { status: 'failed', error: err?.message || 'No se pudo crear el borrador', result: null },
      }))
    }
  }

  function toggleMulti(jobId, optionId) {
    setChoice((prev) => {
      const current = Array.isArray(prev[jobId]) ? prev[jobId] : []
      const next = current.includes(optionId)
        ? current.filter((id) => id !== optionId)
        : [...current, optionId]
      return { ...prev, [jobId]: next }
    })
  }

  function toggleReviewItem(jobId, itemId, jobMarks) {
    const on = jobMarks[itemId] === 'open'
    setMarks((prev) => ({
      ...prev,
      [jobId]: { ...jobMarks, [itemId]: on ? undefined : 'open' },
    }))
  }

  function toggleOwnerOnly(jobId, itemId) {
    setOwnerOnly((prev) => {
      const current = prev[jobId] || {}
      return {
        ...prev,
        [jobId]: { ...current, [itemId]: !current[itemId] },
      }
    })
  }

  async function generateArticle(job, picked) {
    const optionId = picked?.id
    if (!optionId || !sim.brandId || !picked?.keyword) {
      throw new Error('Falta la marca o la keyword para generar')
    }
    if (articleByOption[optionId]?.workHtml) return articleByOption[optionId]
    setGenState((prev) => ({ ...prev, [job.id]: { status: 'generating', error: '' } }))
    const started = await adminCaminoGenerateArticle({
      brandId: sim.brandId,
      keyword: picked.keyword,
    })
    const jobId = started?.job_id
    if (!jobId) throw new Error('No se pudo iniciar la generación')
    for (let i = 0; i < 90; i += 1) {
      await sleep(2000)
      const status = await adminCaminoGenerateArticleStatus(jobId)
      if (status?.status === 'ready' && status.idea) {
        const built = articleFromIdea(status.idea, sim.host)
        const next = {
          workHtml: built.workHtml,
          work: built.work,
          note: built.note || `Artículo como en Contenido. No está publicado en ${sim.host}.`,
          author: built.author || status.idea.author || '',
          headline: status.idea.headline || picked.label,
        }
        setArticleByOption((prev) => ({ ...prev, [optionId]: next }))
        setGenState((prev) => ({ ...prev, [job.id]: { status: 'ready', error: '' } }))
        return next
      }
      if (status?.status === 'failed') {
        throw new Error(status.error || 'No se pudo generar el artículo')
      }
    }
    throw new Error('La generación tardó demasiado. Prueba de nuevo.')
  }

  async function generateOutreach(job, selected) {
    if (!sim.brandId || !selected?.length) throw new Error('Falta la marca o los listados')
    if (outreachByJob[job.id]) return outreachByJob[job.id]
    setGenState((prev) => ({ ...prev, [job.id]: { status: 'generating', error: '' } }))
    const payload = await adminCaminoListadoOutreach({
      brandId: sim.brandId,
      items: selected.map((row) => ({
        url: row.url,
        label: row.label,
        cites: row.citesN || 0,
      })),
    })
    const text = formatOutreachMails(payload?.mails)
    if (!text) throw new Error('No se pudieron armar los mails')
    setOutreachByJob((prev) => ({ ...prev, [job.id]: text }))
    setGenState((prev) => ({ ...prev, [job.id]: { status: 'ready', error: '' } }))
    return text
  }

  async function sendReviewMail(job, jobMarks, audience = 'operator') {
    const jobOwner = ownerOnly[job.id] || {}
    const items = selectedReviewItems(job, jobMarks, jobOwner)
    if (!sim.brandId || !items.length) throw new Error('Selecciona al menos un ítem')
    setMailSend((prev) => ({ ...prev, [job.id]: { status: 'sending', error: '', to: '', audience } }))
    try {
      const pageUrl = items.flatMap((item) => item.links || []).find((u) => String(u).startsWith('http')) || ''
      const result = await adminCaminoCredibilityTestMail({
        brandId: sim.brandId,
        pageUrl,
        mailKind: job.id === 'auditoria'
          ? (selectedArePublished(job, jobMarks) ? 'aplicado' : 'auditoria')
          : 'credibilidad',
        audience,
        audit: job.id === 'auditoria' ? job.audit : null,
        items: items.map((item) => ({
          id: item.id,
          title: item.title,
          result: item.published ? (item.reviewHow || item.result) : item.result,
          links: item.published && item.reviewUrl ? [item.reviewUrl] : item.links,
          severity: item.severity,
          owner_only: Boolean(item.owner_only),
        })),
      })
      setMailSend((prev) => ({
        ...prev,
        [job.id]: {
          status: 'sent',
          error: '',
          to: result?.to || '',
          audience: result?.audience || audience,
          approveUrl: result?.approve_url || '',
        },
      }))
      return result
    } catch (err) {
      setMailSend((prev) => ({
        ...prev,
        [job.id]: { status: 'failed', error: err?.message || 'No se pudo enviar el mail', to: '', audience },
      }))
      throw err
    }
  }

  async function sendMentionMail(job, audience = 'operator') {
    const mention = job?.mentionData
    if (!sim.brandId || !mention?.articleUrl) throw new Error('Esta marca no tiene una mención publicada')
    setMailSend((prev) => ({ ...prev, [job.id]: { status: 'sending', error: '', to: '', audience } }))
    try {
      const result = await adminCaminoCredibilityTestMail({
        brandId: sim.brandId,
        pageUrl: mention.articleUrl,
        mailKind: 'mencion',
        audience,
        items: [{
          id: 'mencion',
          title: mention.articleTitle,
          result: mention.clientResult,
          links: [mention.articleUrl],
        }],
      })
      setMailSend((prev) => ({
        ...prev,
        [job.id]: {
          status: 'sent',
          error: '',
          to: result?.to || '',
          audience: result?.audience || audience,
          approveUrl: result?.approve_url || mention.articleUrl,
        },
      }))
      return result
    } catch (err) {
      setMailSend((prev) => ({
        ...prev,
        [job.id]: { status: 'failed', error: err?.message || 'No se pudo enviar el mail', to: '', audience },
      }))
      throw err
    }
  }

  function ensureExecModes(job, jobMarks) {
    const items = selectedReviewItems(job, jobMarks, ownerOnly[job.id] || {})
    setExecMode((prev) => {
      const current = prev[job.id] || {}
      const next = { ...defaultExecModes(items), ...current }
      for (const item of items) {
        if (isOwnerOnly(item)) next[item.id] = EXEC_SELF
      }
      return { ...prev, [job.id]: next }
    })
  }

  function setItemExecMode(jobId, itemId, mode, item) {
    const nextMode = item && isOwnerOnly(item) ? EXEC_SELF : mode
    setExecMode((prev) => ({
      ...prev,
      [jobId]: { ...(prev[jobId] || {}), [itemId]: nextMode },
    }))
  }

  async function advance(job, picked, multiPicked, current, jobMarks, audience = 'operator') {
    const next = current + 1
    if (job.review && next === 3) {
      try {
        // Solo envía el mail; la pantalla "Elige qué hace el piloto" es del cliente
        // (vía el enlace del mail o "Simular: cliente abre CreceRank").
        await sendReviewMail(job, jobMarks, audience)
      } catch {
        /* error ya en mailSend */
      }
      return
    }
    if (job.review && next === 4) {
      ensureExecModes(job, jobMarks)
      setPhase((prev) => ({ ...prev, [job.id]: 4 }))
      return
    }
    if (job.id === 'articulo' && next === 1 && picked && !picked.workHtml && !articleByOption[picked.id]?.workHtml) {
      try {
        setPhase((prev) => ({ ...prev, [job.id]: 1 }))
        await generateArticle(job, picked)
      } catch (err) {
        setGenState((prev) => ({
          ...prev,
          [job.id]: { status: 'failed', error: err?.message || 'No se pudo generar el artículo' },
        }))
      }
      return
    }
    if (job.id === 'listados' && next === 1 && multiPicked?.length && !outreachByJob[job.id]) {
      try {
        setPhase((prev) => ({ ...prev, [job.id]: 1 }))
        await generateOutreach(job, multiPicked)
      } catch (err) {
        setGenState((prev) => ({
          ...prev,
          [job.id]: { status: 'failed', error: err?.message || 'No se pudieron armar los mails' },
        }))
      }
      return
    }
    setPhase((prev) => ({ ...prev, [job.id]: next }))
  }

  return (
    <section className="cr-sim" aria-label="Simulación de la semana">
      <div className="cr-sim-head">
        <div>
          <p className="cr-kicker">Solo para ti · {sim.name}</p>
          <h2>Simulación de esta semana</h2>
          <p>
            Selecciona qué quieres ejecutar en cada sección. CreceRank arma el entregable y un mail de prueba para el cliente.
            {wpConnected
              ? ' Con WordPress conectado, al aplicar un artículo se puede crear un borrador (no se publica en vivo).'
              : ` En esta prueba no se envía ni se publica en ${sim.host} hasta que conectes WordPress.`}
          </p>
        </div>
      </div>
      {sim.brandId ? <WordpressConnect brandId={sim.brandId} initial={snapshot?.wordpress} /> : null}
      <div className="cr-sim-list">
        {sim.jobs.map((job) => {
          const jobPhases = phasesForJob(job)
          const current = job.fixed ? jobPhases.length - 1 : phase[job.id] || 0
          const step = jobPhases[Math.min(current, jobPhases.length - 1)]
          const opened = openId === job.id
          const choiceValue = choice[job.id]
          const multiPicked = job.multi ? pickedOptions(job, choiceValue) : []
          const basePicked = pickedOption(job, choiceValue)
          const generated = basePicked ? articleByOption[basePicked.id] : null
          const picked = basePicked && generated
            ? {
              ...basePicked,
              workHtml: generated.workHtml || basePicked.workHtml,
              work: generated.workHtml ? '' : (generated.work || basePicked.work),
              note: generated.note || basePicked.note,
              hint: generated.author ? `Listo · ${generated.author}` : basePicked.hint,
              needsGenerate: !(generated.workHtml || basePicked.workHtml),
            }
            : basePicked
          const publishedDefaults = job.id === 'auditoria'
            ? Object.fromEntries((job.items || []).filter((item) => item.published).map((item) => [item.id, 'open']))
            : {}
          const jobMarks = { ...publishedDefaults, ...(marks[job.id] || {}) }
          const jobOwner = ownerOnly[job.id] || {}
          const reviewItems = job.review ? selectedReviewItems(job, jobMarks, jobOwner) : []
          const selectedCount = reviewItems.length
          const ready = readyToLeavePick(job, choiceValue, jobMarks)
          const idle = nothingToRun(job, jobMarks)
          const title = job.review
            ? (selectedCount ? `${selectedCount} seleccionado${selectedCount === 1 ? '' : 's'}` : job.title)
            : job.multi
              ? (multiPicked.length ? `${multiPicked.length} seleccionado${multiPicked.length === 1 ? '' : 's'}` : job.title)
              : (picked ? picked.label : job.title)
          const showOptions = !job.fixed && current === 0 && job.choose
          const showReview = !job.fixed && current === 0 && job.review
          const generating = genState[job.id]?.status === 'generating'
          const genError = genState[job.id]?.status === 'failed' ? genState[job.id].error : ''
          const mailState = mailSend[job.id]
          const mailing = mailState?.status === 'sending'
          const mailError = mailState?.status === 'failed' ? mailState.error : ''
          const mailOk = mailState?.status === 'sent'
          const outreachText = outreachByJob[job.id] || ''
          const jobExec = execMode[job.id] || defaultExecModes(reviewItems)
          const execSummary = summarizeExecModes(reviewItems, jobExec)
          const articlePreview = job.id === 'credibilidad' && job.review && current === 1 && !idle
            ? credibilityArticlePreviewHtml(job.items, jobMarks)
            : ''
          const auditMailPreview = job.id === 'auditoria' && job.review && current === 2 && !idle
            ? auditClientMailPreviewHtml(sim.name, job, jobMarks, jobOwner)
            : ''
          const mentionPreview = job.mention && !generating && !mailing
            ? mentionMailPreviewHtml(sim.name, job.mentionData)
            : ''
          const showClientChoose = job.review && current === 3 && !idle
          const showScheduled = job.review && current === 4 && !idle
          const artifact = job.fixed || idle || current <= 0 || generating || mailing || showClientChoose || showScheduled
            ? ''
            : current === 1
              ? (articlePreview ? '' : workBody(job, picked, jobMarks, outreachText, multiPicked))
              : current === 2
                ? (auditMailPreview
                  ? ''
                  : clientMail(sim.name, job, picked || (multiPicked[0] ? { label: `${multiPicked.length} ítems` } : null), jobMarks, multiPicked, jobOwner))
                : current === 3
                  ? (mailOk
                    ? `Mail enviado por Resend${mailState?.to ? ` a ${mailState.to}` : ''}${mailState?.audience === 'client' ? ' (cliente)' : ' (prueba a tu correo)'}. ${applyLine(job, picked)} El sitio todavía no cambió.`
                    : `${applyLine(job, picked)} En esta prueba no se aplicó.`)
                  : ''
          return (
            <article
              key={job.id}
              id={`cr-sim-job-${job.id}`}
              className={`cr-sim-card${opened ? ' open' : ''}`}
            >
              <button
                type="button"
                className="cr-sim-toggle"
                onClick={() => (opened ? setOpenId('') : openJobCard(job.id, setOpenId))}
              >
                <span>
                  <em>{job.kind}</em>
                  <strong>{title}</strong>
                </span>
                <span className="cr-pill">{job.fixed ? 'Ya en la cuenta' : generating || mailing ? 'Enviando…' : step.label}</span>
              </button>
              {opened ? (
                <div className="cr-sim-body">
                  {job.fixed ? <p className="cr-sim-note">Esto ya está conectado. La prueba no lo toca.</p> : (
                    <ol className="cr-sim-steps" aria-label="Etapas">
                      {SIM_STAGES.map((label, index) => (
                        <li key={label} className={index === step.stage ? 'on' : index < step.stage ? 'done' : ''}>{label}</li>
                      ))}
                    </ol>
                  )}
                  <p className="cr-sim-note">
                    {job.fixed
                      ? job.body
                      : generating
                        ? (job.id === 'listados'
                          ? 'CreceRank busca el contacto de cada listado y escribe un mail personalizado. Puede tardar un momento.'
                          : 'CreceRank está escribiendo el artículo con la misma lógica que Contenido. Puede tardar un minuto.')
                        : mailing
                          ? (mailState?.audience === 'client'
                            ? 'Enviando mail al cliente por Resend…'
                            : 'Enviando mail de prueba a tu correo por Resend…')
                          : phaseNote(current, sim.host, job, picked, jobMarks)}
                  </p>
                  {showOptions ? (
                    <div className="cr-sim-options">
                      {job.options.map((option) => {
                        const on = job.multi
                          ? Array.isArray(choiceValue) && choiceValue.includes(option.id)
                          : choiceValue === option.id
                        return (
                          <div key={option.id} className={`cr-sim-option${on ? ' on' : ''}`}>
                            <button
                              type="button"
                              aria-pressed={on}
                              onClick={() => {
                                if (job.multi) toggleMulti(job.id, option.id)
                                else setChoice((prev) => ({ ...prev, [job.id]: option.id }))
                              }}
                            >
                              <strong>{job.multi ? `${on ? '✓ ' : ''}${option.label}` : option.label}</strong>
                              <span>{option.hint}{option.cites ? ` · ${option.cites}` : ''}</span>
                            </button>
                            {option.url ? <a href={option.url} target="_blank" rel="noreferrer">{option.url}</a> : null}
                          </div>
                        )
                      })}
                    </div>
                  ) : null}
                  {!job.fixed && current === 0 && job.empty ? <p className="cr-sim-note">{job.empty}</p> : null}
                  {showReview && job.id === 'auditoria' && job.audit ? (
                    <div
                      className="cr-sim-audit-wrap"
                      dangerouslySetInnerHTML={{ __html: auditScoreboardHtml(job.audit) }}
                    />
                  ) : null}
                  {showReview ? (
                    <div className="cr-sim-reviews">
                      {job.items.map((item) => {
                        const on = jobMarks[item.id] === 'open'
                        const clientMust = Boolean(jobOwner[item.id])
                        const sev = item.severity
                          ? (item.severity === 'critical' ? 'Crítico' : item.severity === 'high' ? 'Alto' : item.severity === 'low' ? 'Bajo' : 'Medio')
                          : ''
                        return (
                          <div key={item.id} className={`cr-sim-review${on ? ' on' : ''}`}>
                            <strong>
                              {sev ? <span className={`cr-sim-sev cr-sim-sev-${item.severity}`}>{sev}</span> : null}
                              {clientMust ? <span className="cr-sim-sev" style={{ background: '#ffedd5', color: '#9a3412' }}>Lo hace el cliente</span> : null}
                              {item.title}
                            </strong>
                            <p className="cr-sim-note">
                              {clientMust
                                ? String(item.result || '').replace(OWNER_ONLY_NOTE, '').trim()
                                : item.result}
                            </p>
                            {clientMust ? (
                              <p className="cr-sim-note" style={{ color: '#9a3412' }}>{OWNER_ONLY_NOTE}</p>
                            ) : null}
                            {item.previewHtml ? (
                              <div
                                className="cr-sim-preview-inline"
                                dangerouslySetInnerHTML={{ __html: item.previewHtml }}
                              />
                            ) : null}
                            {item.links.length ? (
                              <ul className="cr-sim-links">
                                {item.links.map((url) => (
                                  <li key={url}><a href={url} target="_blank" rel="noreferrer">{url}</a></li>
                                ))}
                              </ul>
                            ) : null}
                            <div className="cr-sim-mark">
                              <button
                                type="button"
                                className={on ? 'on' : ''}
                                aria-pressed={on}
                                onClick={() => toggleReviewItem(job.id, item.id, jobMarks)}
                              >
                                {on ? '✓ Seleccionado' : 'Seleccionar'}
                              </button>
                              <label className={`cr-sim-owner-check${clientMust ? ' on' : ''}`}>
                                <input
                                  type="checkbox"
                                  checked={clientMust}
                                  onChange={() => toggleOwnerOnly(job.id, item.id)}
                                />
                                Lo tiene que hacer el cliente
                              </label>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  ) : null}
                  {generating || mailing ? (
                    <div className="cr-sim-generating" role="status">
                      <span className="cr-sim-spinner" aria-hidden="true" />
                      <p>
                        {mailing
                          ? (mailState?.audience === 'client'
                            ? 'Enviando mail al cliente con Resend…'
                            : 'Enviando mail de prueba con Resend…')
                          : job.id === 'listados'
                            ? 'Buscando contactos y armando mails…'
                            : 'Generando artículo… Jugando al teléfono descompuesto con LLMs'}
                      </p>
                    </div>
                  ) : null}
                  {genError ? <p className="cr-sim-error">{genError}</p> : null}
                  {mailError ? <p className="cr-sim-error">{mailError}</p> : null}
                  {mentionPreview ? (
                    <div className="cr-sim-mail-preview">
                      <div dangerouslySetInnerHTML={{ __html: mentionPreview }} />
                      {mailOk ? (
                        <p className="cr-sim-note" style={{ marginTop: 12 }}>
                          Mail enviado por Resend
                          {mailState?.to ? ` a ${mailState.to}` : ''}
                          {mailState?.audience === 'client'
                            ? '. El cliente lo ve en Accionables GEO, pestaña Piloto automático.'
                            : '. Esto fue una prueba a tu correo. El cliente todavía no lo ve.'}
                          {mailState?.approveUrl ? (
                            <>
                              {' '}
                              <a href={mailState.approveUrl} target="_blank" rel="noreferrer">
                                {mailState?.audience === 'client' ? 'Abrir en CreceRank' : 'Abrir el artículo'}
                              </a>
                            </>
                          ) : null}
                        </p>
                      ) : null}
                      <div className="cr-sim-actions" style={{ justifyContent: 'center', marginTop: 8 }}>
                        <button
                          type="button"
                          className="cr-ghost"
                          disabled={mailing}
                          onClick={() => sendMentionMail(job, 'operator')}
                        >
                          {mailing && mailState?.audience !== 'client'
                            ? 'Enviando prueba…'
                            : mailOk && mailState?.audience !== 'client'
                              ? 'Reenviar prueba (a ti)'
                              : 'Enviar mail de prueba (a ti)'}
                        </button>
                        <button
                          type="button"
                          className="cr-cta"
                          disabled={mailing}
                          onClick={() => sendMentionMail(job, 'client')}
                        >
                          {mailing && mailState?.audience === 'client'
                            ? 'Enviando al cliente…'
                            : mailOk && mailState?.audience === 'client'
                              ? 'Reenviar al cliente'
                              : 'Enviar al cliente'}
                        </button>
                      </div>
                    </div>
                  ) : null}
                  {!generating && !mailing && current === 1 && articlePreview ? (
                    <div className="cr-sim-article">
                      <p className="cr-sim-note">Vista HTML de cómo quedaría el artículo. Todavía no se publica.</p>
                      <div
                        className="cr-sim-article-body"
                        dangerouslySetInnerHTML={{ __html: articlePreview }}
                      />
                    </div>
                  ) : !generating && !mailing && current === 1 && picked?.workHtml ? (
                    <div className="cr-sim-article">
                      {picked.note ? <p className="cr-sim-note">{picked.note}</p> : null}
                      <div
                        className="cr-sim-article-body"
                        dangerouslySetInnerHTML={{ __html: picked.workHtml }}
                      />
                    </div>
                  ) : !generating && !mailing && current === 2 && auditMailPreview ? (
                    <div className="cr-sim-mail-preview">
                      <div dangerouslySetInnerHTML={{ __html: auditMailPreview }} />
                      {mailOk ? (
                        <p className="cr-sim-note" style={{ marginTop: 12 }}>
                          Mail enviado por Resend
                          {mailState?.to ? ` a ${mailState.to}` : ''}
                          {mailState?.audience === 'client' ? ' (cliente)' : ' (prueba a tu correo)'}.
                          {mailState?.approveUrl ? (
                            <>
                              {' '}
                              <a href={mailState.approveUrl} target="_blank" rel="noreferrer">
                                Abrir página de aprobación
                              </a>
                            </>
                          ) : null}
                        </p>
                      ) : null}
                      <div className="cr-sim-actions" style={{ justifyContent: 'center', marginTop: 8 }}>
                        <button
                          type="button"
                          className="cr-ghost"
                          onClick={() => {
                            ensureExecModes(job, jobMarks)
                            setPhase((prev) => ({ ...prev, [job.id]: 3 }))
                          }}
                        >
                          Simular: cliente abre CreceRank
                        </button>
                      </div>
                    </div>
                  ) : !generating && !mailing && current === 2 && job.review && mailOk ? (
                    <div className="cr-sim-mail-sent">
                      <p className="cr-sim-note">
                        Mail enviado por Resend
                        {mailState?.to ? ` a ${mailState.to}` : ''}
                        {mailState?.audience === 'client' ? ' (cliente)' : ' (prueba a tu correo)'}.
                        {mailState?.approveUrl ? (
                          <>
                            {' '}
                            <a href={mailState.approveUrl} target="_blank" rel="noreferrer">
                              Abrir página de aprobación
                            </a>
                          </>
                        ) : null}
                      </p>
                      <div className="cr-sim-actions" style={{ justifyContent: 'center', marginTop: 8 }}>
                        <button
                          type="button"
                          className="cr-ghost"
                          onClick={() => {
                            ensureExecModes(job, jobMarks)
                            setPhase((prev) => ({ ...prev, [job.id]: 3 }))
                          }}
                        >
                          Simular: cliente abre CreceRank
                        </button>
                      </div>
                    </div>
                  ) : !generating && !mailing && showClientChoose ? (
                    <div className="cr-sim-approve" aria-label="Aprobar acciones en CreceRank">
                      <p className="cr-kicker">CreceRank · Piloto automático</p>
                      <h3>Elige qué hace el piloto</h3>
                      <p className="cr-sim-note">
                        Marca qué acciones quieres que haga el piloto automático y cuáles prefieres hacer tú.
                        {reviewItems.some((item) => isOwnerOnly(item))
                          ? ' Las marcadas como “lo haces tú” no tienen opción del piloto.'
                          : ''}
                        {' '}Confirmar no aplica nada al instante.
                      </p>
                      {mailOk ? (
                        <p className="cr-sim-note">
                          Mail enviado{mailState?.to ? ` a ${mailState.to}` : ''}.
                          {mailState?.approveUrl ? (
                            <>
                              {' '}
                              <a href={mailState.approveUrl} target="_blank" rel="noreferrer">Abrir página real</a>
                            </>
                          ) : null}
                        </p>
                      ) : null}
                      <div className="cr-sim-approve-list">
                        {reviewItems.map((item) => {
                          const ownerOnly = isOwnerOnly(item)
                          const mode = ownerOnly || jobExec[item.id] === EXEC_SELF ? EXEC_SELF : EXEC_PILOTO
                          return (
                            <div key={item.id} className="cr-sim-approve-card">
                              <strong>{item.title}</strong>
                              <p className="cr-sim-note">
                                {ownerOnly
                                  ? String(item.result || '').replace(OWNER_ONLY_NOTE, '').trim()
                                  : item.result}
                              </p>
                              {ownerOnly ? (
                                <p className="cr-sim-note" style={{ marginTop: 10, padding: '10px 12px', borderRadius: 12, background: '#fff7ed', border: '1px solid #fdba74', color: '#9a3412' }}>
                                  <strong>Lo haces tú.</strong> {OWNER_ONLY_NOTE}
                                </p>
                              ) : (
                                <div className="cr-sim-approve-choice" role="radiogroup" aria-label={`Quién hace ${item.title}`}>
                                  <button
                                    type="button"
                                    className={mode === EXEC_PILOTO ? 'on' : ''}
                                    aria-pressed={mode === EXEC_PILOTO}
                                    onClick={() => setItemExecMode(job.id, item.id, EXEC_PILOTO, item)}
                                  >
                                    Que lo haga el piloto
                                  </button>
                                  <button
                                    type="button"
                                    className={mode === EXEC_SELF ? 'on' : ''}
                                    aria-pressed={mode === EXEC_SELF}
                                    onClick={() => setItemExecMode(job.id, item.id, EXEC_SELF, item)}
                                  >
                                    Lo hago yo
                                  </button>
                                </div>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    </div>
                  ) : !generating && !mailing && showScheduled ? (
                    <div className="cr-sim-approve cr-sim-approve-done">
                      <p className="cr-kicker">CreceRank · Piloto automático</p>
                      <h3>Listo, ya registramos tu elección</h3>
                      <p className="cr-sim-note">{scheduledConfirmCopy(sim.name, execSummary)}</p>
                      <div className="cr-sim-approve-summary">
                        <div>
                          <strong>El piloto hará</strong>
                          {execSummary.piloto.length ? (
                            <ul>{execSummary.piloto.map((t) => <li key={t}>{t}</li>)}</ul>
                          ) : (
                            <p className="cr-sim-note">Ninguna</p>
                          )}
                        </div>
                        <div>
                          <strong>Las haces tú</strong>
                          {execSummary.self.length ? (
                            <ul>{execSummary.self.map((t) => <li key={t}>{t}</li>)}</ul>
                          ) : (
                            <p className="cr-sim-note">Ninguna</p>
                          )}
                        </div>
                      </div>
                    </div>
                  ) : !generating && !mailing && artifact ? (
                    <pre>{artifact}</pre>
                  ) : null}
                  {job.id === 'articulo' && wpConnected && current >= 2 && picked?.workHtml ? (
                    <div className="cr-sim-actions" style={{ justifyContent: 'flex-start' }}>
                      <button
                        type="button"
                        className="cr-sim-run"
                        disabled={wpDraft[job.id]?.status === 'pushing'}
                        onClick={() => pushWordpressDraft(job, picked)}
                      >
                        {wpDraft[job.id]?.status === 'pushing'
                          ? 'Creando borrador…'
                          : wpDraft[job.id]?.result?.edit_url
                            ? 'Crear otro borrador en WordPress'
                            : 'Crear borrador en WordPress'}
                      </button>
                      {wpDraft[job.id]?.result?.edit_url ? (
                        <a href={wpDraft[job.id].result.edit_url} target="_blank" rel="noreferrer">
                          Abrir en WP
                        </a>
                      ) : null}
                      {wpDraft[job.id]?.error ? (
                        <p className="cr-sim-error">{wpDraft[job.id].error}</p>
                      ) : null}
                    </div>
                  ) : null}
                  {!job.fixed && current < jobPhases.length - 1 ? (
                    <div className="cr-sim-actions">
                      {current > 0 ? (
                        <button
                          type="button"
                          className="cr-ghost"
                          disabled={generating || mailing}
                          onClick={() => setPhase((prev) => ({ ...prev, [job.id]: current - 1 }))}
                        >
                          Volver
                        </button>
                      ) : null}
                      {idle && current >= 1 ? null : current === 2 && job.review ? (
                        <>
                          <button
                            type="button"
                            className="cr-ghost"
                            disabled={generating || mailing}
                            onClick={() => advance(job, picked, multiPicked, current, jobMarks, 'operator')}
                          >
                            {mailing && mailState?.audience !== 'client'
                              ? 'Enviando prueba…'
                              : mailError
                                ? 'Reintentar prueba (a ti)'
                                : mailOk && mailState?.audience !== 'client'
                                  ? 'Reenviar prueba (a ti)'
                                  : 'Enviar mail de prueba (a ti)'}
                          </button>
                          <button
                            type="button"
                            className="cr-cta"
                            disabled={generating || mailing}
                            onClick={() => advance(job, picked, multiPicked, current, jobMarks, 'client')}
                          >
                            {mailing && mailState?.audience === 'client'
                              ? 'Enviando al cliente…'
                              : mailOk && mailState?.audience === 'client'
                                ? 'Reenviar al cliente'
                                : 'Enviar al cliente'}
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          className="cr-cta"
                          disabled={(current === 0 && !ready) || generating || mailing}
                          onClick={() => {
                            if ((genError || mailError) && current === 1 && (job.id === 'articulo' || job.id === 'listados')) {
                              advance(job, picked, multiPicked, 0, jobMarks)
                              return
                            }
                            if (mailError && job.review && current === 2) {
                              advance(job, picked, multiPicked, 2, jobMarks, 'operator')
                              return
                            }
                            advance(job, picked, multiPicked, current, jobMarks)
                          }}
                        >
                          {generating || mailing
                            ? (mailing ? 'Enviando…' : 'Generando…')
                            : (genError || mailError) && current === 1 && (job.id === 'articulo' || job.id === 'listados')
                              ? 'Reintentar'
                              : mailError && job.review && current === 2
                                ? 'Reintentar envío Resend'
                                : current === 0 && !ready
                                  ? (job.review || job.multi ? 'Selecciona al menos uno' : step.waiting)
                                  : step.cta}
                        </button>
                      )}
                    </div>
                  ) : null}
                </div>
              ) : null}
            </article>
          )
        })}
      </div>
    </section>
  )
}

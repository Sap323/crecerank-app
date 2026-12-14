import { useCallback, useEffect, useState } from 'react'
import {
  adminAutopilotApply,
  adminAutopilotApproveRun,
  adminAutopilotDiscard,
  adminAutopilotProjects,
  adminAutopilotRunProposals,
  adminAutopilotSelect,
  adminAutopilotSendClientMail,
} from '../../api'

const TYPE_LABEL = {
  third_party_listing: 'Listados',
  authority_fix: 'Autoridad',
  entity_fix: 'Entidad',
  ugc_comment: 'Comentar en RRSS',
  social_text: 'Texto LinkedIn/Reddit',
  external_content: 'Video redes',
  technical_fix: 'Técnico',
  faq_block: 'FAQ',
  content_refresh: 'Refresh',
  new_page: 'Contenido sitio',
  own_data: 'Datos del cliente',
  insight: 'Insight',
}

const BLOCKS = [
  {
    id: 'propuesta',
    title: '1. Propuesta',
    statuses: ['suggested', 'candidate', 'selected', 'approved_to_run'],
  },
  {
    id: 'ejecucion',
    title: '2. Ejecución',
    statuses: ['in_progress', 'operator_review', 'waiting_brand_data'],
  },
  {
    id: 'cliente',
    title: '3. Cliente',
    statuses: ['waiting_client', 'client_approved', 'applied', 'measuring', 'done'],
  },
]

function latestArtifact(project) {
  const arts = Array.isArray(project?.artifacts) ? project.artifacts : []
  return arts.length ? arts[arts.length - 1] : null
}

function ProjectCard({ project, busy, onSelect, onApproveRun, onDiscard, onSendMail, onApply }) {
  const art = latestArtifact(project)
  const typeLabel = TYPE_LABEL[project.type] || project.type
  return (
    <article className="cr-sim-card open" style={{ marginBottom: '0.75rem' }}>
      <div className="cr-sim-body">
        <p className="cr-kicker">
          {project.code} · prioridad {project.priority_rank ?? '—'} · {typeLabel}
        </p>
        <h3 style={{ margin: '0.25rem 0' }}>{project.title}</h3>
        <p style={{ margin: '0.25rem 0', color: '#444' }}>{project.why_now}</p>
        <p className="cr-pill" style={{ display: 'inline-block' }}>{project.status}</p>
        {art?.content ? (
          <pre style={{ whiteSpace: 'pre-wrap', maxHeight: 220, overflow: 'auto', background: '#f6f6f6', padding: 12 }}>
            {String(art.content).slice(0, 2500)}
          </pre>
        ) : null}
        {project.measurement?.verdict ? (
          <p>Medición: {project.measurement.verdict}</p>
        ) : null}
        {project.measurement?.cms?.published ? (
          <p>
            WordPress borrador{' '}
            {project.measurement.cms.edit_url ? (
              <a href={project.measurement.cms.edit_url} target="_blank" rel="noreferrer">abrir</a>
            ) : (
              `#${project.measurement.cms.post_id || ''}`
            )}
          </p>
        ) : null}
        {project.measurement?.cms && !project.measurement.cms.published && project.measurement.cms.detail ? (
          <p style={{ color: '#6b7280', fontSize: 13 }}>CMS: {project.measurement.cms.detail}</p>
        ) : null}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 8 }}>
          {['suggested', 'candidate'].includes(project.status) ? (
            <>
              <button type="button" disabled={busy} onClick={() => onSelect(project)}>Elegir esta</button>
              <button type="button" disabled={busy} onClick={() => onDiscard(project)}>Descartar</button>
            </>
          ) : null}
          {project.status === 'selected' ? (
            <button type="button" disabled={busy} onClick={() => onApproveRun(project)}>
              Aprobar para que CreceRank lo haga
            </button>
          ) : null}
          {project.status === 'operator_review' ? (
            <button type="button" disabled={busy} onClick={() => onSendMail(project)}>
              Aprobar mail al cliente (dry-run)
            </button>
          ) : null}
          {project.status === 'waiting_client' ? (
            <button type="button" disabled={busy} onClick={() => onApply(project)}>
              Simular que el cliente aprueba
            </button>
          ) : null}
        </div>
      </div>
    </article>
  )
}

export default function AutopilotOperator({ snapshot }) {
  const brandId = snapshot?.brand_id
  const [projects, setProjects] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  const reload = useCallback(async () => {
    if (!brandId) return
    const data = await adminAutopilotProjects(brandId)
    setProjects(Array.isArray(data?.projects) ? data.projects : [])
  }, [brandId])

  useEffect(() => {
    reload().catch((err) => setError(err?.message || 'No se pudieron cargar proyectos'))
  }, [reload])

  async function runAction(fn) {
    setBusy(true)
    setError('')
    setInfo('')
    try {
      await fn()
      await reload()
    } catch (err) {
      setError(err?.message || 'Error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="cr-sim" aria-label="Piloto automático Autopilot">
      <div className="cr-sim-head">
        <div>
          <p className="cr-kicker">Solo para ti · {snapshot?.name || 'Marca'}</p>
          <h2>Piloto automático</h2>
          <p>
            CreceRank propone. Tú eliges y apruebas. CreceRank hace el trabajo. Tú revisas.
            Si apruebas, se arma el mail al cliente; si el cliente aprueba, se aplica.
            En esta consola el mail sale en dry-run salvo que cambies el flag en API.
          </p>
        </div>
        <button
          type="button"
          className="cr-sim-run"
          disabled={busy || !brandId}
          onClick={() => runAction(async () => {
            const res = await adminAutopilotRunProposals(brandId)
            setInfo(`Propuestas: ${res?.candidates ?? 0} (consideradas ${res?.candidates_considered ?? 0})`)
          })}
        >
          {busy ? 'Trabajando…' : 'CreceRank propone'}
        </button>
      </div>
      {!brandId ? (
        <p style={{ color: '#b00' }}>Falta la marca: volvé a elegirla arriba para poder proponer.</p>
      ) : null}
      {error ? <p style={{ color: '#b00' }}>{error}</p> : null}
      {info ? <p>{info}</p> : null}
      {BLOCKS.map((block) => {
        const rows = projects.filter((p) => block.statuses.includes(p.status))
        return (
          <div key={block.id} style={{ marginTop: '1.25rem' }}>
            <h3>{block.title}</h3>
            {!rows.length ? <p className="cr-sim-note">Nada en este bloque.</p> : null}
            {rows.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                busy={busy}
                onSelect={(p) => runAction(() => adminAutopilotSelect({ brandId, code: p.code }))}
                onApproveRun={(p) => runAction(() => adminAutopilotApproveRun({ brandId, code: p.code }))}
                onDiscard={(p) => runAction(() => adminAutopilotDiscard({ brandId, code: p.code, reason: 'operator' }))}
                onSendMail={(p) => runAction(async () => {
                  const res = await adminAutopilotSendClientMail({ brandId, code: p.code, dryRun: true })
                  setInfo(res?.view_url ? `Dry-run OK. Vista: ${res.view_url}` : 'Mail dry-run listo')
                })}
                onApply={(p) => runAction(() => adminAutopilotApply({ brandId, code: p.code }))}
              />
            ))}
          </div>
        )
      })}
      {projects.some((p) => p.status === 'discarded') ? (
        <details style={{ marginTop: '1rem' }}>
          <summary>Descartados</summary>
          {projects.filter((p) => p.status === 'discarded').map((p) => (
            <p key={p.id}>{p.code}: {p.title} — {p.discard_reason || ''}</p>
          ))}
        </details>
      ) : null}
    </section>
  )
}

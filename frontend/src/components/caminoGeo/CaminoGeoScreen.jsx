import { useEffect, useMemo, useReducer } from 'react'
import FaviconWithFallbacks from '../FaviconWithFallbacks.jsx'
import {
  IC,
  PLATFORMS,
  boardColumns,
  buildCatalog,
  caminoReducer,
  createInitialState,
  selectCamino,
} from './caminoLogic.js'
import PilotoSimulacion from './PilotoSimulacion.jsx'
import './caminoGeo.css'

const PRIVACY_POLICY_URL = 'https://crecerank.com/politicas-de-privacidad/'

function Icon({ d, size = 24, fill = 'none' }) {
  const filled = fill !== 'none'
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill={fill} stroke={filled ? 'none' : 'currentColor'} strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  )
}

function Orb({ item, onOpen }) {
  if (item.isDone) {
    const inner = (
      <>
        <Icon d={item.icon} size={34} />
        <span className="cr-checkbub"><Icon d={IC.check} size={14} /></span>
      </>
    )
    if (!item.canReview) return <div className="cr-orb done">{inner}</div>
    return (
      <button type="button" className="cr-orb done" onClick={() => onOpen(item.id)}>
        {inner}
      </button>
    )
  }
  if (item.isLocked) {
    return (
      <button type="button" className="cr-orb locked" onClick={() => onOpen(item.id)}>
        <Icon d={item.icon} size={34} />
        <span className="cr-lockbub"><Icon d={IC.lock} size={14} /></span>
      </button>
    )
  }
  return (
    <button type="button" className={`cr-orb avail${item.isRec ? ' rec' : ''}`} onClick={() => onOpen(item.id)}>
      <Icon d={item.icon} size={36} />
      {item.hasBadge ? <span className="cr-badge">{item.badge}</span> : null}
    </button>
  )
}

function Burst({ cel }) {
  if (!cel) return null
  const bits = Array.from({ length: 28 }, (_, i) => {
    const a = (i / 28) * Math.PI * 2
    const dist = 120 + (i % 5) * 36
    return {
      i,
      dx: `${Math.cos(a) * dist}px`,
      dy: `${Math.sin(a) * dist}px`,
      color: ['#2afeb7', '#023635', '#126f5c', '#b8ffe6'][i % 4],
    }
  })
  return (
    <div className="cr-burst" key={cel}>
      {bits.map((b) => (
        <i
          key={b.i}
          style={{
            width: b.i % 3 ? 10 : 14,
            height: b.i % 3 ? 10 : 5,
            borderRadius: b.i % 2 ? 999 : 2,
            background: b.color,
            '--dx': b.dx,
            '--dy': b.dy,
            animationDelay: `${(b.i % 4) * 40}ms`,
          }}
        />
      ))}
    </div>
  )
}

function Overlay({ children, onClose, style }) {
  return (
    <div
      className="cr-overlay"
      style={style}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      {children}
    </div>
  )
}

function Modal({ md, dispatch }) {
  if (!md) return null
  const close = () => dispatch({ type: 'close' })
  if (md.stage === 'play') {
    return (
      <Overlay onClose={close}>
        <div className="cr-modal play">
          <div className="cr-ring" style={{ width: 160, height: 160 }}>
            <svg viewBox="0 0 168 168" width="160" height="160">
              <circle cx="84" cy="84" r="70" fill="none" stroke="#e8fff6" strokeWidth="12" />
              <circle cx="84" cy="84" r="70" fill="none" stroke="#2afeb7" strokeWidth="12" strokeLinecap="round" strokeDasharray="439.8" strokeDashoffset={md.ringOffset} transform="rotate(-90 84 84)" />
            </svg>
          </div>
          <div>
            <div className="cr-eye" style={{ color: '#126f5c' }}>crecerank está trabajando</div>
            <div style={{ fontSize: 24, fontWeight: 800 }}>{md.step}…</div>
          </div>
          {md.list?.length && md.pendingLabel ? <CheckList md={md} /> : null}
          {md.dirs ? (
            <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 8, textAlign: 'left' }}>
              {md.bubbles.map((b) => (
                <div key={b.site} style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
                  <span className="cr-mark other">{b.mark}</span>
                  <div style={{ padding: '10px 14px', borderRadius: '16px 16px 16px 4px', background: '#e8fff6' }}>
                    <div style={{ fontSize: 12, fontWeight: 700, color: '#126f5c' }}>{b.site}</div>
                    <div>{b.text}</div>
                  </div>
                </div>
              ))}
            </div>
          ) : null}
          <span style={{ fontSize: 14, color: '#6b7280' }}>Solo toma unos segundos. Es una simulación.</span>
        </div>
      </Overlay>
    )
  }
  if (md.stage === 'win') {
    return (
      <Overlay onClose={close}>
        <div className="cr-modal win">
          <span className="cr-hero-ico" style={{ background: '#2afeb7', borderRadius: 999, width: 92, height: 92 }}>
            <Icon d={IC.check} size={50} />
          </span>
          <div>
            <div style={{ fontSize: 30, fontWeight: 800 }}>{md.winTitle}</div>
            <p style={{ margin: '6px 0 0', color: '#4b5563' }}>{md.winSub}</p>
          </div>
          {md.newReward ? (
            <div style={{ width: '100%', display: 'flex', gap: 14, padding: 16, borderRadius: 16, background: '#023635', color: '#fff', textAlign: 'left' }}>
              <span className="cr-hero-ico" style={{ width: 52, height: 52, borderRadius: 14, background: '#2afeb7' }}><Icon d={IC.gift} size={28} /></span>
              <div>
                <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', color: '#2afeb7' }}>Premio desbloqueado</div>
                <div style={{ fontWeight: 700 }}>{md.newReward}</div>
              </div>
            </div>
          ) : null}
          <button type="button" className="cr-cta" style={{ width: '100%', height: 58, fontSize: 18 }} onClick={() => dispatch({ type: 'winGo' })}>{md.winCta}</button>
        </div>
      </Overlay>
    )
  }
  const quiet = md.review || md.settled
  const actions = quiet ? null : (
    <>
      <div className={`cr-terms${md.terms ? ' on' : ''}`}>
        <button type="button" className="cr-terms-toggle" onClick={() => dispatch({ type: 'terms' })}>
          <span className={`cr-box${md.terms ? ' on' : ''}`}>{md.terms ? <Icon d={IC.check} size={11} /> : null}</span>
          <span>Acepto que CreceRank lo haga por mí.</span>
        </button>
        <a className="cr-policy" href={PRIVACY_POLICY_URL} target="_blank" rel="noreferrer">Política de privacidad</a>
      </div>
      <button type="button" className="cr-cta" style={{ height: md.wide ? 48 : 56, fontSize: md.wide ? 16 : 18 }} disabled={!md.canGo} onClick={() => dispatch({ type: 'go' })}>{md.cta}</button>
      {md.cta2 ? <button type="button" className="cr-textbtn" onClick={() => dispatch({ type: 'secondary' })}>{md.cta2}</button> : null}
    </>
  )
  return (
    <Overlay onClose={close}>
      <div className={`cr-modal${md.wide ? ' wide' : ''}`}>
        <div className="cr-modal-top">
          <span className="cr-eye">{md.eyebrow}</span>
          <button type="button" className="cr-x" onClick={close} aria-label="Cerrar"><Icon d={IC.close} size={18} /></button>
        </div>
        <div className="cr-modal-body">
          {md.wide && (md.list?.length || md.login || md.pick || (md.idea && md.chosen?.length)) ? (
            <ModalSide md={md} dispatch={dispatch} />
          ) : null}
          <div className="cr-modal-copy">
            <div className="cr-modal-headrow">
              <span className="cr-hero-ico"><Icon d={md.icon} size={md.wide ? 26 : 40} /></span>
              {md.wide ? <h3>{md.title}</h3> : null}
            </div>
            {md.wide ? null : <h3>{md.title}</h3>}
            <p>{md.line}</p>
            {md.wide ? actions : null}
          </div>
          {!md.wide && (md.list?.length || md.login || md.pick || (md.idea && md.chosen?.length)) ? (
            <ModalSide md={md} dispatch={dispatch} />
          ) : null}
        </div>
        {md.wide ? null : actions}
      </div>
    </Overlay>
  )
}

function ModalSide({ md, dispatch }) {
  return (
            <div className="cr-modal-side">
              {md.profile?.title ? (
                <div className="cr-profile">
                  <b>{md.profile.title}</b>
                  {[md.profile.category, md.profile.address].filter(Boolean).length ? (
                    <span>{[md.profile.category, md.profile.address].filter(Boolean).join(' · ')}</span>
                  ) : null}
                  {md.profile.rating != null ? <span>{md.profile.rating}/5{md.profile.votes ? ` · ${md.profile.votes} reseñas` : ''}</span> : null}
                </div>
              ) : null}
              {md.list?.length ? <CheckList md={md} dispatch={dispatch} /> : null}
              {md.login ? (
                <div className="cr-login">
                  <label className="cr-field">
                    ¿Con qué está hecha tu web?
                    <select value={md.platform} onChange={(e) => dispatch({ type: 'platform', name: e.target.value })}>
                      {PLATFORMS.map((name) => (
                        <option key={name} value={name}>{name}</option>
                      ))}
                    </select>
                  </label>
                  {md.unknownPlatform ? (
                    <a className="cr-wa" href={md.whatsappHref} target="_blank" rel="noopener noreferrer">
                      Hablar por WhatsApp
                    </a>
                  ) : (
                    <>
                  <label className="cr-field">
                    Link para entrar
                    <input
                      type="url"
                      name="cms-admin-url"
                      inputMode="url"
                      autoComplete="off"
                      placeholder="https://tusitio.com/wp-admin"
                      value={md.webUrl}
                      onChange={(e) => dispatch({ type: 'webField', field: 'webUrl', value: e.target.value })}
                    />
                  </label>
                  <label className="cr-field">
                    Usuario de un admin
                    <input
                      type="text"
                      name="cms-admin-user"
                      autoComplete="off"
                      value={md.webUser}
                      onChange={(e) => dispatch({ type: 'webField', field: 'webUser', value: e.target.value })}
                    />
                  </label>
                  <label className="cr-field">
                    Contraseña
                    <input
                      type="password"
                      name="cms-admin-pass"
                      autoComplete="new-password"
                      value={md.webPass}
                      onChange={(e) => dispatch({ type: 'webField', field: 'webPass', value: e.target.value })}
                    />
                  </label>
                    </>
                  )}
                </div>
              ) : null}
              {md.pick ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <b>Elige 2 de estas ideas</b>
                    <span className="cr-pill impact">{md.picked.length} de 2</span>
                  </div>
                  {md.ideas.map((idea) => (
                    <button key={idea.ix} type="button" className={`cr-idea${idea.on ? ' on' : ''}`} disabled={idea.full} onClick={() => dispatch({ type: 'toggleIdea', index: idea.ix })}>
                      <span className={`cr-box${idea.on ? ' on' : ''}`}>{idea.on ? <Icon d={IC.check} size={15} /> : null}</span>
                      <span>
                        <span style={{ display: 'block', fontSize: 11, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: '#126f5c' }}>{idea.type}</span>
                        <span style={{ display: 'block', fontSize: 15, fontWeight: 700 }}>{idea.title}</span>
                        {idea.why ? <span style={{ display: 'block', fontSize: 13, color: '#4b5563' }}>{idea.why}</span> : null}
                      </span>
                    </button>
                  ))}
                </div>
              ) : null}
              {md.idea && md.chosen?.length ? (
                <div style={{ padding: 18, borderRadius: 16, background: '#023635', color: '#fff' }}>
                  <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', color: '#2afeb7', marginBottom: 8 }}>Tus ideas elegidas</div>
                  {md.chosen.map((ch) => (
                    <div key={ch.title} style={{ marginTop: 8 }}>
                      <div style={{ fontSize: 12, opacity: 0.8 }}>{ch.type}</div>
                      <div style={{ fontSize: 17, fontWeight: 800 }}>{ch.title}</div>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
  )
}

function openDocEditor(index, title, value) {
  const key = `camino-doc-${index}`
  localStorage.setItem(key, JSON.stringify({ index, title, value }))
  const win = window.open(
    `/camino-doc.html?k=${encodeURIComponent(key)}&t=${Date.now()}`,
    key,
    'popup=yes,width=960,height=900',
  )
  return Boolean(win)
}

function CheckList({ md, dispatch }) {
  const all = md.fixedN === md.list.length && md.list.length > 0
  return (
    <div className="cr-list">
      {md.listTitle ? (
        <div className="hd" style={{ background: all ? '#e8fff6' : '#fffbeb', color: all ? '#126f5c' : '#92400e' }}>
          {md.stage === 'intro' ? md.listTitle : `${md.fixedN} de ${md.list.length} resueltos`}
        </div>
      ) : null}
      {md.list.map((li, i) => (
        <div className={`cr-li${li.title ? ' piece' : ''}`} key={li.editable ? `edit-${li.index}` : `${li.code || ''}-${i}`}>
          {li.doc || li.editable ? null : li.fixed || li.proposed ? <span className="cr-ready"><Icon d={IC.check} size={12} /></span> : <span style={{ width: 18, height: 18, borderRadius: 99, border: '2px solid #f59e0b', flex: 'none' }} />}
          {li.code ? <span className={`cr-code${li.fixed ? ' ok' : ''}`}>{li.code}</span> : null}
          {li.doc ? (
            <div className="cr-doc">
              <span className="cr-edit-title">{li.title}</span>
              <span className="cr-doc-preview">{String(li.text || '').replace(/\s+/g, ' ').trim()}</span>
              <button type="button" className="cr-doc-open" onClick={() => openDocEditor(li.index, li.title, li.text)}>Abrir editor</button>
            </div>
          ) : li.editable ? (
            <textarea
              className="cr-prompt-edit"
              rows={2}
              value={li.text}
              aria-label={`Prompt ${li.index + 1}`}
              onChange={(e) => dispatch({ type: 'editPrompt', index: li.index, value: e.target.value })}
            />
          ) : <span style={{ flex: 1 }}>{li.text}</span>}
          {li.pending ? <span className="cr-pill you">{md.pendingLabel}</span> : null}
          {li.working ? <span style={{ color: '#126f5c', fontSize: 12, fontWeight: 700 }}>En proceso</span> : null}
        </div>
      ))}
      {md.listMore ? <div style={{ padding: '10px 14px', borderTop: '1px solid rgb(0 0 0 / 0.05)', fontSize: 13, fontWeight: 600, color: '#126f5c' }}>{md.listMore}</div> : null}
    </div>
  )
}

export default function CaminoGeoScreen({ snapshot, testing = false }) {
  const catalog = useMemo(() => buildCatalog(snapshot), [snapshot])
  const [state, dispatch] = useReducer(
    (s, action) => (action.type === 'reset' ? createInitialState(action.snapshot) : caminoReducer(s, action, catalog)),
    snapshot,
    createInitialState,
  )
  const view = selectCamino(state, catalog)
  const week = useMemo(() => {
    const now = new Date()
    const onejan = new Date(now.getFullYear(), 0, 1)
    return Math.ceil(((now - onejan) / 86400000 + onejan.getDay() + 1) / 7)
  }, [])

  useEffect(() => {
    dispatch({ type: 'reset', snapshot })
  }, [snapshot])

  useEffect(() => {
    const id = setInterval(() => dispatch({ type: 'tick' }), 100)
    return () => clearInterval(id)
  }, [catalog])

  useEffect(() => {
    const onDoc = (event) => {
      if (event.origin && event.origin !== window.location.origin) return
      const data = event.data
      if (!data || data.type !== 'camino-doc' || typeof data.value !== 'string') return
      dispatch({ type: 'editPrompt', index: data.index, value: data.value })
    }
    let channel
    try {
      channel = new BroadcastChannel('camino-doc')
      channel.onmessage = onDoc
    } catch {
      channel = null
    }
    window.addEventListener('message', onDoc)
    return () => {
      window.removeEventListener('message', onDoc)
      channel?.close()
    }
  }, [])

  useEffect(() => {
    if (!state.analyzing) return undefined
    const id = setTimeout(() => dispatch({ type: 'finishAnalyze' }), 1600)
    return () => clearTimeout(id)
  }, [state.analyzing])

  useEffect(() => {
    if (view.cooldownReady && state.cooldownStart == null) dispatch({ type: 'startCooldown' })
  }, [view.cooldownReady, state.cooldownStart])

  return (
    <div className="cr-camino">
      <header className="cr-head">
        <div>
          <p className="cr-kicker">Semana {week} · {view.brandName}</p>
          <h1>Piloto automático</h1>
          <p className="cr-lede">Te sugerimos un orden, pero puedes empezar por donde quieras. El trabajo pesado lo hacemos nosotros.</p>
          <p className="cr-note">Datos de {view.brandName}. Esta prueba no envía nada al cliente y no publica en la cuenta.</p>
        </div>
        <div className="cr-chips">
          <div className="cr-chip"><Icon d={IC.flame} size={20} />{view.scanCount} análisis</div>
          <div className="cr-chip"><Icon d={IC.bolt} size={20} />{view.visLabel} %</div>
          <div className="cr-chip level">Nivel {view.level.n}</div>
        </div>
      </header>

      {testing ? <PilotoSimulacion snapshot={snapshot} /> : null}

      <div className={`cr-layout${view.isPath ? '' : ' is-board'}`}>
        <div className="cr-main">
          <div className="cr-row">
            <h2>Tus misiones</h2>
            <div className="cr-row-actions">
              {testing ? (
                <button type="button" className="cr-unlock" onClick={() => dispatch({ type: 'unlockAll' })} disabled={view.unlocked}>
                  {view.unlocked ? 'Todos habilitados' : 'Habilitar todos'}
                </button>
              ) : null}
            <div className="cr-tabs">
              <button type="button" className={view.isPath ? 'on' : ''} onClick={() => dispatch({ type: 'view', view: 'path' })}>Ruta</button>
              <button type="button" className={!view.isPath ? 'on' : ''} onClick={() => dispatch({ type: 'view', view: 'board' })}>Tablero</button>
            </div>
            </div>
          </div>

          {view.isPath ? (
            <div className="cr-path">
              {view.stages.map((st) => (
                <div key={st.n} className={`cr-stage${st.isVeiled ? ' veiled' : ''}`}>
                  <div className="cr-stage-body" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', width: '100%' }}>
                    <div className="cr-line" style={{ height: 28, background: st.anyDone ? '#2afeb7' : '#d4d7d3' }} />
                    <div className="cr-banner" style={{ background: st.allDone ? '#e8fff6' : '#023635', color: st.allDone ? '#000' : '#fff' }}>
                      <span className="eye" style={{ color: st.allDone ? '#126f5c' : '#2afeb7' }}>{st.label}</span>
                      <strong>{st.name}</strong>
                      {st.sub ? <span>{st.sub}</span> : null}
                      {st.vidLabel ? (
                        <button type="button" className="cr-vid" style={{ background: st.allDone ? '#fff' : 'rgb(255 255 255 / 0.14)', color: st.allDone ? '#023635' : '#fff' }} onClick={() => dispatch({ type: 'openVideo', n: st.n })}>
                          <Icon d={IC.play} size={16} fill="currentColor" />{st.vidLabel}
                        </button>
                      ) : null}
                    </div>
                    {st.isTimer ? (
                      <div className="cr-timer">
                        <Icon d={IC.clock} size={28} />
                        <b>{st.timerLabel}</b>
                        <span>{st.timerRunning ? 'Tiempo restante' : 'Duración'}</span>
                      </div>
                    ) : (
                      <>
                        <div className="cr-line" style={{ height: 20, background: st.anyDone ? '#2afeb7' : '#d4d7d3' }} />
                        <div className="cr-lane" style={{ borderColor: st.allDone ? '#b8ffe6' : 'rgb(0 0 0 / 0.1)' }}>
                          {st.items.map((nd) => (
                            <div className="cr-pair" key={nd.id}>
                              {nd.arrowBefore ? <Icon d={IC.arrow} size={20} /> : null}
                              <div className="cr-node">
                                {nd.isRec ? <span className="cr-next">Siguiente</span> : null}
                                <Orb item={nd} onOpen={(id) => dispatch({ type: 'open', id })} />
                                <span className="name" style={{ color: nd.isLocked ? '#6b7280' : '#000' }}>{nd.short}</span>
                                <span className="hint">{nd.hint}</span>
                              </div>
                            </div>
                          ))}
                        </div>
                      </>
                    )}
                    {st.chest ? (
                      <>
                        <div className="cr-line" style={{ height: 24, background: st.anyDone ? '#2afeb7' : '#d4d7d3' }} />
                        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
                          {st.chest.isReady ? (
                            <button type="button" className="cr-orb avail" style={{ width: 72, height: 72, animation: 'crBob 1.4s ease-in-out infinite' }} onClick={() => dispatch({ type: 'claim', index: st.n - 1 })}>
                              <Icon d={IC.gift} size={34} />
                            </button>
                          ) : (
                            <span className={st.chest.isClaimed ? 'cr-orb done' : 'cr-orb locked'} style={{ width: 64, height: 64 }}>
                              <Icon d={st.chest.isClaimed ? IC.check : IC.gift} size={28} />
                            </span>
                          )}
                          <span style={{ fontSize: 13, fontWeight: 700, textAlign: 'center', maxWidth: 220 }}>{st.chest.name}</span>
                          <span style={{ fontSize: 12, color: '#6b7280' }}>{st.chest.sub}</span>
                        </div>
                      </>
                    ) : null}
                  </div>
                  {st.isVeiled ? (
                    <div className="cr-veil">
                      <span className="cr-orb done" style={{ width: 56, height: 56, background: '#fff', color: '#023635' }}><Icon d={IC.lock} size={26} /></span>
                      <strong>Etapa {st.n} · Bono</strong>
                      <span style={{ color: '#374151', maxWidth: 320 }}>Se revela cuando completes la etapa {Number(st.n) - 1}.</span>
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          ) : (
            <div className="cr-kanban">
              {boardColumns(view.stages).map((col) => (
                <section key={col.id} className={`cr-kanban-col cr-kanban-${col.id}`}>
                  <header className="cr-kanban-head">
                    <h3>{col.title}</h3>
                    <span className="cr-kanban-count">{col.items.length}</span>
                  </header>
                  <div className="cr-kanban-cards">
                    {col.items.length === 0 ? <p className="cr-kanban-empty">Nada por ahora</p> : null}
                    {col.items.map((o) => (
                      <article key={o.id} className={`cr-card${o.isRec ? ' rec' : ''}${o.isDone ? ' done' : ''}`}>
                        {o.isRec ? <span className="cr-recpill">Siguiente recomendado</span> : null}
                        <span className="cr-kanban-stage">{o.stageName}</span>
                        <span className={`cr-mini ${o.isDone ? 'done' : o.isLocked ? 'locked' : 'avail'}`}><Icon d={o.icon} size={28} /></span>
                        <div>
                          <h3>{o.title}</h3>
                          <p>{o.line}</p>
                        </div>
                        <div className="cr-pills">
                          <span className="cr-pill impact">{o.impact}</span>
                          {o.hasBadge ? <span className="cr-pill warn">{o.badgeLabel}</span> : null}
                        </div>
                        {o.isAvail ? <button type="button" className="cr-cta" onClick={() => dispatch({ type: 'open', id: o.id })}>{o.cta}</button> : null}
                        {o.isLocked ? <button type="button" className="cr-ghost" onClick={() => dispatch({ type: 'open', id: o.id })}>{o.hint}</button> : null}
                        {o.isDone && o.canReview ? <button type="button" className="cr-ghost" onClick={() => dispatch({ type: 'open', id: o.id })}>Ver</button> : null}
                        {o.isDone && !o.canReview ? <span className="cr-done-line"><Icon d={IC.check} size={16} />{o.hint}</span> : null}
                      </article>
                    ))}
                  </div>
                </section>
              ))}
            </div>
          )}
        </div>

        {view.isPath ? <aside className="cr-side">
          <div className="cr-panel">
            <div className="cr-brand-ia">
              <div className="cr-brand-ia-head">
                <span className="cr-eye">Tu marca en las IA</span>
                <span className="cr-llms">
                  <img src="/llm/openai.svg" alt="ChatGPT" width="18" height="18" />
                  <img src="/llm/gemini.svg" alt="Gemini" width="18" height="18" />
                  <img src="/llm/perplexity.png" alt="Perplexity" width="18" height="18" />
                </span>
              </div>
              {view.hasDelta ? (
                <div className="cr-delta-row">
                  <span className="cr-delta">{view.deltaValue}</span>
                  <span className="cr-delta-vs">{view.deltaVs}</span>
                </div>
              ) : null}
              <div className="cr-brand-ia-body">
                <div className="cr-ring">
                  <svg viewBox="0 0 128 128" width="124" height="124">
                    <circle cx="64" cy="64" r="52" fill="none" stroke="#e8fff6" strokeWidth="14" />
                    <circle cx="64" cy="64" r="52" fill="none" stroke="#2afeb7" strokeWidth="14" strokeLinecap="round" strokeDasharray="326.7" strokeDashoffset={view.ringOffset} transform="rotate(-90 64 64)" />
                  </svg>
                  <div className="num"><b>{view.visLabel}<span className="pct">%</span></b><span>visibilidad</span></div>
                </div>
                <div className="cr-brand-ia-meta">
                  <b className="lvl">Nivel {view.level.n}</b>
                  <span className="name">{view.level.name}</span>
                  <span className="next">{view.levelNext}</span>
                  <span className="when">{view.lastAnalysis}</span>
                </div>
              </div>
            </div>
            {view.hasPending ? (
              <div className="cr-pending">
                <Icon d={IC.clock} size={20} />
                <span><b>{view.pendingText}</b> esperando el próximo análisis · {view.pendingLabel} estimados</span>
              </div>
            ) : null}
            <button type="button" className="cr-analyze" onClick={() => dispatch({ type: 'analyze' })}>
              {view.analyzing ? <span className="cr-spin" /> : null}
              {view.analyzing ? 'Consultando a las IA…' : 'Ejecutar análisis'}
            </button>
          </div>

          <div className="cr-panel dark">
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span className="cr-eye">Premios</span>
              <span style={{ fontSize: 13, fontWeight: 600 }}>{view.doneText}</span>
            </div>
            {view.rewards.map((rw, i) => (
              <div className="cr-reward" key={rw.name}>
                <span className="ico" style={{ background: rw.isReady ? '#2afeb7' : rw.isClaimed ? 'rgb(42 254 183 / 0.18)' : 'rgb(255 255 255 / 0.08)', color: rw.isReady ? '#023635' : rw.isClaimed ? '#2afeb7' : 'rgb(255 255 255 / 0.6)' }}>
                  <Icon d={rw.isClaimed ? IC.check : rw.isLocked ? IC.lock : IC.gift} size={20} />
                </span>
                <div style={{ flex: 1 }}>
                  <div style={{ fontSize: 14, fontWeight: 700 }}>{rw.name}</div>
                  <div style={{ fontSize: 12, color: 'rgb(255 255 255 / 0.75)' }}>{rw.sub}</div>
                </div>
                {rw.isReady ? <button type="button" className="open" onClick={() => dispatch({ type: 'claim', index: i })}>Abrir</button> : null}
              </div>
            ))}
          </div>

          <div className="cr-panel">
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span className="cr-eye">La carrera</span>
              <b>{view.rankLabel}</b>
            </div>
            {view.race.map((r) => (
              <div key={r.isYou ? 'you' : r.name} className={`cr-race${r.isYou ? ' you' : ''}`}>
                <span style={{ width: 18, fontWeight: 800, textAlign: 'center', color: r.isYou ? '#000' : '#6b7280' }}>{r.pos}</span>
                <span className={`cr-mark ${r.isYou ? 'you' : 'other'}`}>
                  <FaviconWithFallbacks
                    hostOrUrl={r.host}
                    size={20}
                    className="cr-fav"
                    imgClassName="cr-fav-img"
                    fallback={r.isYou ? 'Tú' : r.mark}
                  />
                </span>
                <span style={{ flex: 1, fontWeight: r.isYou ? 800 : 500 }}>{r.isYou ? r.name : r.name}</span>
                <b style={{ fontVariantNumeric: 'tabular-nums' }}>{r.label} %</b>
              </div>
            ))}
          </div>
        </aside> : null}
      </div>

      <Modal md={view.md} dispatch={dispatch} />
      {view.vd ? (
        <Overlay style={{ zIndex: 72 }} onClose={() => dispatch({ type: 'closeVideo' })}>
          <div className="cr-video">
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
              <div>
                <div className="cr-eye" style={{ color: '#126f5c' }}>{view.vd.eyebrow}</div>
                <div style={{ fontSize: 22, fontWeight: 800 }}>{view.vd.title}</div>
              </div>
              <button type="button" className="cr-x" onClick={() => dispatch({ type: 'closeVideo' })} aria-label="Cerrar"><Icon d={IC.close} size={18} /></button>
            </div>
            <div className="cr-screen">
              <img src="/logo-mark.png" alt="" width="32" height="32" style={{ position: 'absolute', left: 16, top: 16, borderRadius: 99 }} />
              <span style={{ position: 'absolute', right: 16, top: 16, color: '#fff', fontSize: 12, fontWeight: 600 }}>Video de ejemplo</span>
              {view.vd.idle ? (
                <button type="button" className="cr-play" onClick={() => dispatch({ type: 'playVideo' })}><Icon d={IC.play} size={36} fill="currentColor" /></button>
              ) : null}
              {view.vd.started ? <div className="cr-caption"><span>{view.vd.caption}</span></div> : null}
              <span style={{ position: 'absolute', left: 16, bottom: 14, color: '#fff', fontSize: 12, fontWeight: 600 }}>{view.vd.timeLabel}</span>
              <div className="cr-bar"><i style={{ width: `${view.vd.pct}%` }} /></div>
            </div>
            <button type="button" className="cr-cta" style={{ height: 54, fontSize: 17 }} onClick={() => dispatch({ type: 'closeVideo' })}>Ir a las misiones</button>
          </div>
        </Overlay>
      ) : null}
      <Burst cel={view.cel} />
    </div>
  )
}

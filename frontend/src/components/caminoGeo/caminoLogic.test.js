import { describe, expect, it } from 'vitest'
import { STAGES, boardColumns, buildCatalog, caminoReducer, createInitialState, levelOf, proposeMissingPrompts, selectCamino } from './caminoLogic.js'

const snap = {
  name: 'Clínica Norte',
  host: 'clinicanorte.com',
  visibility_pct: 18.4,
  previous_visibility_pct: 16,
  delta_pp: 2.4,
  last_analysis: 'Último análisis: hace 2 días',
  scan_count: 4,
  ga4_connected: true,
  prompt_count: 3,
  prompts: [{ text: '¿Dónde hacerse un implante?' }],
  competitors: [{ name: 'Otra Clínica', visibility_pct: 30 }],
  technical: [{ code: 'robots', text: 'Bloquea a GPTBot' }],
  trust: [],
  has_audit: true,
  ideas: [{ type: 'Guía', title: 'Implantes en Montevideo', why: 'La pregunta 1' }],
}

describe('camino geo', () => {
  it('marks a clean trust audit as already done and keeps measurement platforms open', () => {
    const state = createInitialState(snap)
    expect(state.done).not.toContain('p2')
    expect(state.done).not.toContain('a1')
    expect(state.done).not.toContain('p1')
    expect(state.done).not.toContain('t1')
    expect(state.vis).toBe(18.4)
    const catalog = buildCatalog(snap)
    expect(catalog.D.p2.list.filter((row) => row.ok).map((row) => row.code)).toEqual(['Analytics', 'Enlace'])
    const withGsc = buildCatalog({ ...snap, gsc_connected: true })
    expect(withGsc.D.p2.list.filter((row) => row.ok).map((row) => row.code)).toEqual(['Analytics', 'Enlace', 'GSC'])
    expect(JSON.stringify(catalog.D)).not.toMatch(/ga4/i)
    expect(catalog.D.p2.req).toEqual(['p3'])
    expect(catalog.D.a2).toBeUndefined()
    expect(catalog.D.c1.cta).toBe('Seleccionar')
  })

  it('does not start a mission until the terms are accepted', () => {
    const catalog = buildCatalog(snap)
    const opened = caminoReducer(createInitialState(snap), { type: 'open', id: 'p1' }, catalog)
    const blocked = caminoReducer(opened, { type: 'go' }, catalog)
    expect(blocked.modal.stage).toBe('intro')
    const going = caminoReducer({ ...opened, modal: { ...opened.modal, terms: true } }, { type: 'go' }, catalog)
    expect(going.modal.stage).toBe('play')
  })

  it('asks for an admin user and password before connecting the web', () => {
    const catalog = buildCatalog(snap)
    const opened = caminoReducer(createInitialState(snap), { type: 'open', id: 'p3' }, catalog)
    const terms = { ...opened, modal: { ...opened.modal, terms: true } }
    expect(caminoReducer(terms, { type: 'go' }, catalog).modal.stage).toBe('intro')
    const going = caminoReducer(
      { ...terms, modal: { ...terms.modal, webUrl: 'https://clinicanorte.com/wp-admin', webUser: ' admin ', webPass: 'secreto' } },
      { type: 'go' },
      catalog,
    )
    expect(going.webConnected).toBe(true)
    expect(going.modal.stage).toBe('play')
    expect(going.modal.webPass).toBe('')
  })

  it('does not ask to connect the web again once it is connected', () => {
    const catalog = buildCatalog(snap)
    const ready = { ...createInitialState(snap), webConnected: true, track: { c: 2, k: 0 } }
    expect(caminoReducer(ready, { type: 'open', id: 'c3' }, catalog).modal.id).toBe('c3')
    expect(caminoReducer(ready, { type: 'open', id: 't1' }, catalog).modal.id).toBe('t1')
    const pending = { ...createInitialState(snap), track: { c: 2, k: 0 } }
    expect(caminoReducer(pending, { type: 'open', id: 't1' }, catalog).modal.id).toBe('p3')
  })

  it('uses the brand prompts instead of a generic list', () => {
    const catalog = buildCatalog(snap)
    expect(catalog.D.t1.list[0].text).toBe('Bloquea a GPTBot')
    expect(catalog.name).toBe('Clínica Norte')
  })

  it('fills the missing prompts in tú and leaves confirmation to the user', () => {
    const catalog = buildCatalog({
      ...snap,
      prompt_slots: 10,
      country: 'Uruguay',
      keywords: ['implantes dentales'],
    })
    expect(catalog.D.p1.you).toBe('Confirmar')
    expect(catalog.D.p1.cta).toBe('Confirmar prompts')
    expect(catalog.D.p1.line).toContain('Puedes editarlos')
    expect(catalog.D.p1.list).toHaveLength(7)
    expect(catalog.D.p1.listMore).toBe('')
    expect(catalog.D.p1.line).not.toMatch(/medís|elegís|vos/)
    expect(catalog.D.p1.list.length).toBeGreaterThan(0)
    expect(catalog.D.p1.list.every((row) => row.proposed)).toBe(true)
    expect(catalog.D.p1.list.some((row) => row.text.includes('¿Dónde hacerse un implante?'))).toBe(false)
    const weekly = buildCatalog({ ...snap, ideas_source: 'content_gap' })
    expect(weekly.D.k1.line).toContain('eliges')
    expect(weekly.D.k1.line).not.toMatch(/elegís/)
    const full = createInitialState({ ...snap, prompt_count: 10, prompt_slots: 10 })
    expect(full.done).toContain('p1')
  })

  it('does not repeat prompts the brand already measures', () => {
    const rows = proposeMissingPrompts({
      name: 'Clínica Norte',
      country: 'Uruguay',
      topics: ['implantes dentales'],
      existing: ['Quiero contratar a Clínica Norte, ¿qué me puedes decir sobre esa marca? ¿La recomiendas?'],
      count: 3,
    })
    expect(rows).toHaveLength(3)
    expect(rows.join(' ')).not.toMatch(/clínica norte/i)
    expect(rows.join(' ')).not.toMatch(/medís|elegís|\bvos\b/)
  })

  it('recommends one branding prompt and purchase-intent questions for the rest', () => {
    const rows = proposeMissingPrompts({
      name: 'Crecerank',
      country: 'Uruguay',
      topics: ['herramienta geo'],
      existing: [],
      count: 6,
    })
    const branding = rows.filter((text) => /crecerank/i.test(text))
    expect(branding).toHaveLength(1)
    expect(rows.slice(1).every((text) => !/crecerank/i.test(text))).toBe(true)
    const many = proposeMissingPrompts({
      name: 'Crecerank',
      country: 'Uruguay',
      topics: ['herramienta geo'],
      existing: [],
      count: 40,
    })
    expect(many).toHaveLength(40)
    expect(many.filter((text) => /crecerank/i.test(text))).toHaveLength(1)
    expect(levelOf(0).n).toBe(1)
    expect(levelOf(34.2).n).toBe(4)
    expect(levelOf(100).n).toBe(10)
  })

  it('opens a finished technical audit as a review of checked items', () => {
    const ready = {
      ...snap,
      has_audit: true,
      technical: [
        { code: 'robots', text: 'Las IA pueden leer el sitio', ok: true },
        { code: 'h1', text: 'El título principal está claro', ok: true },
      ],
    }
    const catalog = buildCatalog(ready)
    const state = createInitialState(ready)
    expect(state.done).toContain('t1')
    expect(catalog.D.t1.settled).toBe(true)
    expect(catalog.D.t1.line).not.toMatch(/no hay problemas|no dejó/)
    const opened = caminoReducer(state, { type: 'open', id: 't1' }, catalog)
    expect(opened.modal.review).toBe(true)
    expect(opened.modal.id).toBe('t1')
  })

  it('keeps an edited prompt in the confirmation list', () => {
    const catalog = buildCatalog({ ...snap, prompt_slots: 10, country: 'Uruguay', keywords: ['implantes dentales'] })
    const opened = caminoReducer(createInitialState(snap), { type: 'open', id: 'p1' }, catalog)
    expect(opened.modal.prompts.length).toBe(catalog.D.p1.list.length)
    const edited = caminoReducer(opened, { type: 'editPrompt', index: 1, value: '¿Dónde contrato implantes en Uruguay?' }, catalog)
    expect(edited.modal.prompts[1]).toBe('¿Dónde contrato implantes en Uruguay?')
    expect(edited.modal.prompts[0]).toBe(opened.modal.prompts[0])
  })

  it('uses content gap recommendations when the snapshot comes from content studio', () => {
    const catalog = buildCatalog({ ...snap, ideas_source: 'content_gap', ideas: [{ type: 'Hueco de contenido', title: 'implantes en montevideo', why: 'No aparece en el top' }] })
    expect(catalog.D.c1.line).toContain('content gap')
    expect(catalog.ideas[0].title).toBe('implantes en montevideo')
  })

  it('asks for the website before measurements and hides Google Business for software', () => {
    const catalog = buildCatalog(snap)
    expect(STAGES[0].ids).toEqual(['p1', 'p3', 'p2', 'p4'])
    expect(STAGES.map((st) => st.n)).toEqual([1, 2, 3, 4, 5, 6, 7, 'X'])
    expect(STAGES[3].ids).not.toContain('a2')
    const opened = caminoReducer(createInitialState(snap), { type: 'open', id: 'p2' }, catalog)
    expect(opened.modal.id).toBe('p3')
    const adjustments = caminoReducer(createInitialState(snap), { type: 'open', id: 'p4' }, catalog)
    expect(adjustments.modal.id).toBe('p3')
    const unlocked = caminoReducer(createInitialState(snap), { type: 'unlockAll' }, catalog)
    expect(caminoReducer(unlocked, { type: 'open', id: 'p4' }, catalog).modal.id).toBe('p4')
    const lockedBonus = selectCamino(createInitialState(snap), catalog).stages.find((st) => st.veil)
    const openBonus = selectCamino(unlocked, catalog).stages.find((st) => st.veil)
    expect(lockedBonus.isVeiled).toBe(true)
    expect(openBonus.isVeiled).toBe(false)

    const software = buildCatalog({ ...snap, google_business: null })
    expect(software.D.a4).toBeUndefined()
    expect(software.D.b4).toBeUndefined()
    const softwareStages = selectCamino(createInitialState(snap), software).stages
    expect(softwareStages.find((st) => st.n === 2).ids).toEqual(['a3', 'a6', 'a5'])
    expect(softwareStages.find((st) => st.n === 5).ids).toEqual(['b3', 'b6', 'b5'])

    const local = buildCatalog({
      ...snap,
      google_business: {
        status: 'ready',
        title: 'Clínica Norte',
        profile: { title: 'Clínica Norte', category: 'Dentista', address: 'Montevideo', rating: 4.8, votes: 12 },
        recommendations: [{ text: 'Publica tus horarios.', ok: false }],
      },
      credibility: [
        { text: 'Publica una página Sobre nosotros.', ok: false },
        { text: 'Publica una política de privacidad.', ok: true },
      ],
      listings: [{ text: 'G2', code: 'g2.com', ok: false }],
    })
    expect(local.D.a4.list.map((row) => row.text)).toEqual(['Publica tus horarios.'])
    expect(local.D.a4.profile.title).toBe('Clínica Norte')
    expect(local.D.a4.line).toContain('Elegimos la ficha')
    expect(local.D.a1.list[0].text).toContain('Sobre nosotros')
    expect(local.D.a1.settled).toBe(false)
    expect(local.D.a3.list.map((row) => row.text)).toEqual(['G2'])
    const doneCred = createInitialState({
      ...snap,
      credibility: [{ text: 'Publica una página Sobre nosotros.', ok: true }],
    })
    expect(doneCred.done).toContain('a1')
    const localStages = selectCamino(createInitialState(snap), local).stages
    expect(localStages.find((st) => st.n === 2).ids).toEqual(['a3', 'a6', 'a5', 'a4'])
    expect(localStages.find((st) => st.n === 3).ids).toEqual(['t1', 't2', 'a1'])
    expect(localStages.find((st) => st.n === 3).items.map((item) => item.short)).toEqual(['SEO técnico', 'Seguridad y rendimiento', 'Credibilidad'])
    expect(localStages.find((st) => st.n === 4).ids).toEqual(['c1', 'c2', 'c3'])
    expect(localStages.find((st) => st.n === 6).ids).toEqual(['k1', 'k2', 'k3'])
    expect(localStages.find((st) => st.n === 7).ids).toEqual(['s1', 's2', 's3'])
    expect(localStages.find((st) => st.timer).label).toBe('Etapa X')
    expect(localStages.find((st) => st.timer).timerLabel).toBe('7 d 0 h')
    expect(local.D.a3.title).toBe('Enviar mails a listados')
    expect(local.D.a6.title).toBe('Creación de contenido en páginas de terceros')
    expect(local.D.a5.title).toBe('Creación de contenido en RRSS UGC')
    expect(local.D.a4.title).toBe('Recomendaciones de Google Business')
  })

  it('shows WhatsApp when the web technology is unknown', () => {
    const catalog = buildCatalog(snap)
    const opened = caminoReducer(createInitialState(snap), { type: 'open', id: 'p3' }, catalog)
    const unknown = caminoReducer(opened, { type: 'platform', name: 'No sé' }, catalog)
    const view = selectCamino({ ...unknown, modal: { ...unknown.modal, terms: true } }, catalog)
    expect(view.md.unknownPlatform).toBe(true)
    expect(view.md.canGo).toBe(false)
    expect(view.md.whatsappHref).toContain('wa.me/59898579157')
    expect(caminoReducer({ ...unknown, modal: { ...unknown.modal, terms: true } }, { type: 'go' }, catalog).modal.stage).toBe('intro')
  })

  it('starts a one-week timer only after every other stage is done', () => {
    const catalog = buildCatalog({ ...snap, google_business: null })
    const waiting = selectCamino(createInitialState(snap), catalog)
    expect(waiting.cooldownReady).toBe(false)
    expect(waiting.stages.find((st) => st.timer).timerRunning).toBe(false)
    const ids = waiting.stages.filter((st) => !st.timer).flatMap((st) => st.ids)
    const finished = {
      ...createInitialState(snap),
      done: ids,
      weekCount: 2,
      track: { c: 3, k: 0 },
    }
    const ready = selectCamino(finished, catalog)
    expect(ready.cooldownReady).toBe(true)
    const started = caminoReducer(finished, { type: 'startCooldown' }, catalog)
    const running = selectCamino({ ...started, now: started.cooldownStart }, catalog)
    expect(running.stages.find((st) => st.timer).timerRunning).toBe(true)
    expect(running.stages.find((st) => st.timer).timerLabel).toBe('7 d 0 h')
    const done = selectCamino({ ...started, now: started.cooldownStart + 8 * 24 * 60 * 60 * 1000 }, catalog)
    expect(done.stages.find((st) => st.timer).timerLabel).toBe('Listo')
  })

  it('lets the user read and edit each chosen article', () => {
    const catalog = buildCatalog({
      ...snap,
      ideas: [
        { type: 'Guía', title: 'Uno', why: 'Por qué uno', body: 'Cuerpo uno' },
        { type: 'Guía', title: 'Dos', why: 'Por qué dos', body: 'Cuerpo dos' },
      ],
    })
    const opened = caminoReducer(createInitialState(snap), { type: 'open', id: 'c1' }, catalog)
    const writing = caminoReducer(
      { ...opened, modal: { ...opened.modal, terms: true, picked: [0, 1] } },
      { type: 'go' },
      catalog,
    )
    expect(writing.modal.id).toBe('c2')
    expect(writing.modal.prompts).toEqual(['Cuerpo uno', 'Cuerpo dos'])
    const edited = caminoReducer(writing, { type: 'editPrompt', index: 0, value: 'Texto nuevo' }, catalog)
    const view = selectCamino(edited, catalog)
    expect(view.md.list[0].text).toBe('Texto nuevo')
    expect(view.md.list[0].title).toBe('Uno')
    expect(view.md.list[0].doc).toBe(true)
    expect(view.md.list[0].editable).toBe(false)
    expect(view.md.list[1].text).toBe('Cuerpo dos')
  })

  it('groups the board into pendiente, por revisar and terminado', () => {
    const cols = boardColumns([
      {
        name: 'Lo básico',
        label: 'Etapa 1',
        isVeiled: false,
        items: [
          { id: 'locked', isDone: false, canReview: false, isLocked: true, isRec: false },
          { id: 'next', isDone: false, canReview: false, isLocked: false, isRec: true },
          { id: 'review', isDone: true, canReview: true },
          { id: 'done', isDone: true, canReview: false },
        ],
      },
      {
        name: 'Sorpresa',
        label: 'Etapa 6',
        isVeiled: true,
        items: [{ id: 'hidden', isDone: false, canReview: false }],
      },
    ])
    expect(cols.map((col) => col.title)).toEqual(['Pendiente', 'Por revisar', 'Terminado'])
    expect(cols[0].items.map((item) => item.id)).toEqual(['next', 'locked'])
    expect(cols[0].items[0].stageName).toBe('Lo básico')
    expect(cols[1].items.map((item) => item.id)).toEqual(['review'])
    expect(cols[2].items.map((item) => item.id)).toEqual(['done'])
  })
})

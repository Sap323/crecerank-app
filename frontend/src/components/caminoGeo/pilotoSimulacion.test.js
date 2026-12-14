import { describe, expect, it } from 'vitest'
import {
  applyLine,
  auditClientMailPreviewHtml,
  buildSimulacion,
  clientMail,
  controlAppliedMail,
  mentionMailPreviewHtml,
  defaultExecModes,
  scheduledConfirmCopy,
  selectedReviewItems,
  summarizeExecModes,
  credibilityArticlePreviewHtml,
  phaseNote,
  resolveGeoAudit,
  workBody,
} from './pilotoSimulacion.js'

const longBody = [
  'Cómo elegir automatización de mensajes en Uruguay',
  '',
  'Escrito por Gonzalo Mordecki · Autor',
  '',
  'Quien busca automatización de mensajes necesita saber qué entra, quién responde y cuánto cuesta equivocarse.',
  '',
  'Qué revisar antes de contratar',
  'La decisión suele girar en el alcance, el plazo y quién aparece si algo falla.',
  'Pedí un presupuesto escrito. Confirma quién trabaja. Acordá qué pasa si falla.',
  'En CRMDemo un trabajo empieza con alcance escrito y una fecha de entrega clara para el equipo.',
  'Las empresas uruguayas suelen medir tiempo de primera respuesta y tasa de cierre por canal.',
  'Sin esos números, el listado genérico no alcanza para decidir entre plataformas.',
].join('\n')

const crm-demo = {
  name: 'CRMDemo',
  host: 'crm-demo.com',
  country: 'Uruguay',
  ga4_connected: true,
  gsc_connected: true,
  authors: [{ name: 'Gonzalo Mordecki' }],
  ideas: [
    {
      type: 'Hueco de contenido',
      title: 'automatización de mensajes',
      headline: 'Cómo elegir automatización de mensajes en Uruguay',
      page_type: 'Comparativa o listado + página de servicio',
      author: 'Gonzalo Mordecki',
      body: longBody,
      html: '<style>.cs-article h1{font-weight:800}</style><article class="cs-article"><h1>Cómo elegir automatización de mensajes en Uruguay</h1><aside class="cs-author"><p><strong>Gonzalo Mordecki</strong></p></aside><section class="cs-tldr"><h2>Resumen</h2><p>Criterios para decidir en Uruguay.</p></section><h2>Qué revisar</h2><p>Alcance, plazo y quién responde.</p></article>',
      ready: true,
    },
    { type: 'Ya cubierto', title: 'comercio conversacional' },
  ],
  listados: [{
    url: 'https://buhot.uy/recursos/mejores-plataformas-whatsapp-api-uruguay',
    host: 'buhot.uy',
    label: 'mejores plataformas whatsapp api uruguay',
    cites: 35,
  }],
  own_data: [{
    id: 'response_time',
    title: 'Cuánto tardan las empresas de Uruguay en responder por chat',
    why: 'Las IA citan cifras propias.',
    needs: ['Tiempo de respuesta promedio', 'Cuántas conversaciones entran en esa media'],
    content_kind: 'original_metrics',
    content_priority: 1,
    content_priority_label: 'Mediciones originales y trackeos del rubro',
  }],
  ugc: [{
    id: 'ugc1',
    channel: 'reddit',
    url: 'https://reddit.com/r/uruguay/comments/abc',
    title: 'Qué WhatsApp API usan en UY',
    why: 'Hilo citado en respuestas de IA.',
    comment: 'En Uruguay lo que más pesa es el tiempo de primera respuesta.',
  }],
  social_content: [{
    id: 'linkedin_post',
    channel: 'linkedin',
    title: 'Post en LinkedIn: un dato de WhatsApp en Uruguay',
    why: 'Contenido de texto en una red que las IA citan.',
    angle: 'Un hallazgo concreto + pregunta.',
  }],
  competitors: [{ name: 'RivalChat', visibility_pct: 42 }],
  measurements: [
    { id: 'ga4_connected', label: 'Conectar las visitas del sitio a CreceRank', ok: true, detail: 'Conectado.' },
    { id: 'gsc', label: 'Registrar el sitio en el buscador de Google', ok: true, detail: 'Conectado.' },
    { id: 'bing_webmaster', label: 'Registrar el sitio en el buscador de Microsoft', ok: false, detail: 'Pendiente.' },
  ],
  authors: [{ name: 'Gonzalo Mordecki', role: 'Autor', bio: 'Escribe sobre comercio conversacional.' }],
  credibility: [
    {
      id: 'blog_tldr',
      title: 'Resumen al inicio',
      result: 'CreceRank propone este bloque al inicio de https://crm-demo.com/blog/como-vender-por-whatsapp/:\n\nEn breve\nQué problema resuelve este artículo.',
      summary: '2 de 3 sin resumen.',
      how: 'Lee las primeras líneas.',
      links: ['https://crm-demo.com/blog/como-vender-por-whatsapp/'],
      ok: false,
    },
    {
      id: 'blog_authors',
      title: 'Autor del artículo',
      result: 'En https://crm-demo.com/blog/como-vender-por-whatsapp/ el autor aparece como «Gonzalo Mordecki» (Autor), pero la ficha está incompleta. Hoy: Escribe sobre comercio conversacional; falta un link a su perfil público; no encontramos una foto usable.\n\nCreceRank puede completar la ficha del autor en el artículo con nombre, foto, una bio corta real y un enlace público (web o LinkedIn). Si no hay foto en el sitio, te la pedimos cuando apruebes.',
      summary: 'Conviene reforzar el autor.',
      how: 'Abre el artículo y busca el nombre.',
      links: ['https://crm-demo.com/blog/como-vender-por-whatsapp/'],
      ok: false,
    },
  ],
}

describe('piloto automático simulation', () => {
  it('asks for CRMDemo data and shows the full article with a real site author', () => {
    const sim = buildSimulacion(crm-demo)
    const jobIds = sim.jobs.map((job) => job.id)
    expect(jobIds[0]).toBe('auditoria')
    expect(jobIds).not.toContain('competidores')
    expect(jobIds.indexOf('auditoria')).toBeLessThan(jobIds.indexOf('mediciones'))
    expect(jobIds.indexOf('mediciones')).toBeLessThan(jobIds.indexOf('credibilidad'))
    expect(jobIds.indexOf('comentar')).toBeLessThan(jobIds.indexOf('datos'))
    expect(jobIds.indexOf('datos')).toBeLessThan(jobIds.indexOf('articulo'))
    expect(jobIds.indexOf('redes')).toBeLessThan(jobIds.indexOf('offsite'))
    expect(jobIds.indexOf('offsite')).toBeLessThan(jobIds.indexOf('listados'))
    const audit = sim.jobs.find((job) => job.id === 'auditoria')
    expect(audit.audit.overall).toBe(58)
    expect(audit.items.some((item) => item.id === 'audit_llms')).toBe(true)
    expect(phaseNote(0, 'crm-demo.com', audit, null, {})).toContain('Etapa 0')
    const auditMail = clientMail('CRMDemo', audit, null, { audit_llms: 'open', audit_define: 'open' })
    expect(auditMail).toContain('soy el piloto automático')
    expect(auditMail).toContain('primera prioridad')
    expect(auditMail.toLowerCase()).toContain('elegir')
    expect(auditMail).toContain('CreceRank')
    expect(auditMail.toLowerCase()).not.toContain('lo haces tú')
    expect(auditMail).not.toContain('piloto no puede aplicarlas')
    expect(auditMail).not.toContain('aprueba estas acciones y el piloto automático las aplica')
    expect(auditMail.toLowerCase()).not.toContain('llms.txt')
    expect(auditMail.toLowerCase()).not.toContain('schema')
    const publishedMail = clientMail('CRMDemo', audit, null, {
      audit_llms: 'open',
      audit_author: 'open',
      audit_about: 'open',
    })
    expect(publishedMail).toContain('Ya publicamos las mejoras')
    expect(publishedMail).toContain('https://crm-demo.com/nosotros/')
    expect(publishedMail).toContain('Gonzalo Mordecki')
    expect(publishedMail).toContain('página de inicio')
    expect(publishedMail.toLowerCase()).not.toContain('primera prioridad')
    expect(publishedMail.toLowerCase()).not.toContain('schema')
    const publishedHtml = auditClientMailPreviewHtml('CRMDemo', audit, {
      audit_llms: 'open',
      audit_author: 'open',
      audit_about: 'open',
    })
    expect(publishedHtml).toContain('ya publicado')
    expect(publishedHtml).not.toContain('Revisar en el sitio')
    const auditHtml = auditClientMailPreviewHtml('CRMDemo', audit, { audit_llms: 'open', audit_define: 'open' })
    expect(auditHtml).toContain('cr-sim-mail-card')
    expect(auditHtml).toContain('Elegir en CreceRank')
    expect(auditHtml.toLowerCase()).not.toContain('lo haces tú')
    expect(auditHtml).not.toContain('piloto no puede aplicarlas')
    const modes = defaultExecModes(audit.items.slice(0, 2))
    modes[audit.items[1].id] = 'self'
    const summary = summarizeExecModes(audit.items.slice(0, 2), modes)
    expect(summary.piloto).toHaveLength(1)
    expect(summary.self).toHaveLength(1)
    expect(scheduledConfirmCopy('CRMDemo', summary)).toContain('Dentro de poco')
    expect(scheduledConfirmCopy('CRMDemo', summary)).toContain('tu lista')
    expect(sim.jobs.find((job) => job.id === 'mediciones').body.toLowerCase()).toContain('microsoft')
    expect(sim.jobs.find((job) => job.id === 'comentar').multi).toBe(true)
    expect(sim.jobs.find((job) => job.id === 'comentar').options[0].label).toContain('reddit')
    expect(sim.jobs.find((job) => job.id === 'redes').multi).toBe(true)
    expect(sim.jobs.find((job) => job.id === 'redes').options[0].label).toContain('LinkedIn')
    const offsite = sim.jobs.find((job) => job.id === 'offsite')
    expect(offsite.informOnly).toBe(true)
    expect(offsite.multi).toBe(true)
    expect(offsite.options.map((row) => row.id)).toEqual(['sitio', 'youtube', 'linkedin', 'reddit'])
    expect(offsite.options.find((row) => row.id === 'youtube').work).toContain('canal nuevo')
    expect(offsite.options.find((row) => row.id === 'youtube').work).toContain('No es el canal de CreceRank')
    expect(offsite.options.find((row) => row.id === 'linkedin').hint).toContain('redactor')
    expect(offsite.options.find((row) => row.id === 'sitio').work).toContain('automatización de mensajes')
    expect(offsite.options.find((row) => row.id === 'reddit').url).toContain('reddit.com')
    const offsiteMail = clientMail('CRMDemo', offsite, null, {}, offsite.options)
    expect(offsiteMail).toContain('No tienes que hacer nada')
    expect(offsiteMail.toLowerCase()).not.toContain('si lo apruebas')
    const datos = sim.jobs.find((job) => job.id === 'datos')
    expect(datos.multi).toBe(true)
    expect(datos.options[0].label).toContain('Uruguay')
    expect(datos.options[0].hint).toContain('Mediciones originales')
    expect(datos.options[0].work).toContain('Datos que hace falta que envíe el cliente')
    expect(datos.options[0].work).toContain('Tiempo de respuesta promedio')
    const article = sim.jobs.find((job) => job.id === 'articulo').options[0]
    expect(article.hint).toContain('Gonzalo Mordecki')
    expect(article.workHtml).toContain('cs-article')
    expect(article.workHtml).toContain('Gonzalo Mordecki')
    expect(article.workHtml).toContain('cs-tldr')
    expect(article.workHtml).not.toContain('Camila Herrera')
    expect(article.note).toContain('No está publicado en crm-demo.com')
    expect(article.work).toBe('')
    const listadosJob = sim.jobs.find((job) => job.id === 'listados')
    expect(listadosJob.multi).toBe(true)
    expect(listadosJob.title).toContain('uno o varios')
    const listado = listadosJob.options[0]
    expect(listado.url).toContain('buhot.uy')
    const mention = sim.jobs.find((job) => job.id === 'mencion')
    expect(mention.mention).toBe(true)
    expect(mention.mentionData.articleUrl).toContain('plandemarketing.co')
    const mentionHtml = mentionMailPreviewHtml('CRMDemo', mention.mentionData)
    expect(mentionHtml).toContain('cr-sim-mail-highlight')
    expect(mentionHtml).toContain('Asunto:')
    expect(mentionHtml).toContain('WhatsApp')
    expect(mentionHtml.toLowerCase()).not.toContain('backlink')
    expect(phaseNote(0, 'crm-demo.com', mention, null, {})).toContain('correo completo')
    expect(buildSimulacion({ name: 'Mediterranean Routes', host: 'mediterraneanroutes.com' }).jobs.find((job) => job.id === 'mencion').mentionData.articleUrl).toContain('tour-en-moto')
    expect(buildSimulacion({ name: 'Upcars', host: 'upcarsrenting.es' }).jobs.find((job) => job.id === 'mencion').mentionData.articleUrl).toContain('renting-de-coche')
    expect(buildSimulacion({ name: 'Otra', host: 'ejemplo.com' }).jobs.some((job) => job.id === 'mencion')).toBe(false)
    expect(listado.work).toContain('mail personalizado')
    expect(sim.jobs.some((job) => job.id === 'autoridad')).toBe(false)
    expect(applyLine(datos, datos.options[0])).toContain('CRMDemo')
    const cred = sim.jobs.find((job) => job.id === 'credibilidad')
    expect(cred.items.some((item) => item.id === 'blog_authors')).toBe(true)
    expect(cred.items.find((item) => item.id === 'blog_authors').result).toContain('Gonzalo Mordecki')
    expect(cred.items.find((item) => item.id === 'blog_tldr').result).toContain('CreceRank propone')
    expect(cred.items.find((item) => item.id === 'blog_tldr').previewHtml).toContain('Así se vería el resumen')
    expect(workBody(cred, null, { blog_tldr: 'open' })).toContain('Así se vería')
    expect(clientMail('CRMDemo', cred, null, { blog_tldr: 'open', blog_authors: 'open' })).toContain('Para aprobar: mejoras de credibilidad')
    expect(clientMail('CRMDemo', cred, null, { blog_tldr: 'open', blog_authors: 'open' })).toContain('Gonzalo Mordecki')
    expect(clientMail('CRMDemo', cred, null, { blog_tldr: 'open' })).toContain('envío de prueba')
    expect(clientMail('CRMDemo', datos, null, {}, [datos.options[0]])).toContain('envío de prueba')
    expect(phaseNote(0, 'crm-demo.com', datos, null, {})).toContain('cifras de la marca')
    expect(phaseNote(0, 'crm-demo.com', cred, null, {})).toContain('Selecciona los ítems')
    expect(cred.items.find((item) => item.id === 'blog_faq')?.result || '').not.toContain('¿Para quién es esto?')
  })

  it('builds the published mail from actions marked done in control', () => {
    const mail = controlAppliedMail('CRMDemo', 'www.crm-demo.com', [
      { id: 'audit_llms', title: 'Dejar una guía corta para las IA', choice: 'piloto', admin_action: 'done' },
      { id: 'audit_define', title: 'Explicar “CRMDemo es…” en la home', choice: 'piloto', admin_action: 'skip' },
      { id: 'audit_author', title: 'Mostrar autores con foto y bio', choice: 'piloto', admin_action: 'done' },
      { id: 'audit_about', title: 'Ampliar Sobre nosotros', choice: 'piloto', admin_action: 'done' },
      { id: 'audit_headers', title: 'Reforzar la seguridad básica del sitio', choice: 'piloto', admin_action: 'todo' },
    ])
    expect(mail.subject).toContain('Ya publicamos las mejoras')
    expect(mail.points.map((point) => point.id)).toEqual(['audit_llms', 'audit_author', 'audit_about'])
    expect(mail.points[0].url).toBe('https://crm-demo.com/llms.txt')
    expect(mail.points[1].how).toContain('máster en Big Data')
    expect(mail.points[2].url).toBe('https://crm-demo.com/nosotros/')
    expect(controlAppliedMail('CRMDemo', 'crm-demo.com', [
      { id: 'audit_llms', title: 'Guía', choice: 'piloto', admin_action: 'todo' },
    ])).toBeNull()
    expect(controlAppliedMail('CRMDemo', '', [
      { id: 'audit_about', title: 'Ampliar Sobre nosotros', choice: 'piloto', admin_action: 'done' },
    ]).points[0].url).toBe('https://crm-demo.com/nosotros/')
  })

  it('keeps English credibility copy when the article URL is /en/', () => {
    const sim = buildSimulacion({
      ...crm-demo,
      credibility: [{
        id: 'blog_faq',
        title: 'FAQ block',
        result: 'CreceRank will add an FAQ at the end of https://mediterraneanroutes.com/en/blog/best-motorcycle-routes-spain-2/ (English):\n\nFrequently asked questions\nThree short Q&As written from this article’s topic.',
        links: ['https://mediterraneanroutes.com/en/blog/best-motorcycle-routes-spain-2/'],
        ok: false,
      }],
    })
    const cred = sim.jobs.find((job) => job.id === 'credibilidad')
    const faq = cred.items.find((item) => item.id === 'blog_faq')
    expect(faq.result).toContain('English')
    expect(faq.result).not.toContain('¿Para quién es esto?')
    expect(faq.previewHtml).toContain('How the FAQ would look')
    const html = credibilityArticlePreviewHtml(cred.items, { blog_faq: 'open' })
    expect(html).toContain('cr-sim-article-mock')
    expect(html).toContain('cr-sim-faq')
    expect(html).toContain('Frequently asked questions')
    expect(html).not.toContain('new-mark')
  })

  it('orders article ideas by content priority (metrics before best-of)', () => {
    const sim = buildSimulacion({
      ...crm-demo,
      ideas: [
        {
          type: 'Hueco de contenido',
          title: 'mejores plataformas whatsapp uruguay',
          content_priority: 8,
          content_priority_label: 'Listas de mejores o ranking',
        },
        {
          type: 'Hueco de contenido',
          title: 'tiempo de respuesta promedio chat uruguay',
          content_priority: 1,
          content_priority_label: 'Mediciones originales y trackeos del rubro',
        },
      ],
    })
    const labels = sim.jobs.find((job) => job.id === 'articulo').options.map((o) => o.label)
    expect(labels[0]).toContain('tiempo de respuesta')
    expect(labels[1]).toContain('mejores plataformas')
  })

  it('explains when the article body is still missing', () => {
    const sim = buildSimulacion({
      ...crm-demo,
      ideas: [{ type: 'Hueco de contenido', title: 'automatización de mensajes', page_type: 'Guía' }],
    })
    const article = sim.jobs.find((job) => job.id === 'articulo').options[0]
    expect(article.needsGenerate).toBe(true)
    expect(article.work).toContain('Todavía no hay el artículo')
    expect(article.work).toContain('Al aprobar la ejecución, CreceRank lo genera aquí')
    expect(article.work).toContain('Autor del sitio: Gonzalo Mordecki')
    expect(article.work).not.toContain('Listados ajenos')
    expect(article.work).not.toContain('Reglas del contenido')
  })

  it('loads Mediterranean Routes audit demo as stage 0', () => {
    const sim = buildSimulacion({
      name: 'Mediterranean Routes',
      host: 'mediterraneanroutes.com',
      url: 'https://mediterraneanroutes.com',
    })
    const audit = sim.jobs.find((job) => job.id === 'auditoria')
    expect(audit.audit.overall).toBe(60)
    expect(audit.audit.scores.eeat).toBe(55)
    expect(audit.audit.scores.technical).toBe(66)
    expect(audit.items[0].severity).toBe('critical')
    expect(audit.items.some((item) => /borrador|TTFB|Product|TouristTrip|indexeo/i.test(`${item.title} ${item.result}`))).toBe(true)
    expect(workBody(audit, null, { [audit.items[0].id]: 'open' })).toContain('Crítico')
    const ttfb = audit.items.find((item) => item.id === 'audit_ttfb')
    const draft = audit.items.find((item) => item.id === 'audit_draft_about')
    const tour = audit.items.find((item) => item.id === 'audit_tour_schema')
    expect(ttfb?.owner_only).toBeFalsy()
    expect(draft?.owner_only).toBeFalsy()
    expect(tour?.owner_only).toBeFalsy()
    const marks = { audit_ttfb: 'open', audit_draft_about: 'open', audit_tour_schema: 'open', audit_llms: 'open' }
    const ownerMarks = { audit_ttfb: true, audit_tour_schema: true }
    const selected = selectedReviewItems(audit, marks, ownerMarks)
    expect(selected.find((item) => item.id === 'audit_ttfb')?.owner_only).toBe(true)
    expect(selected.find((item) => item.id === 'audit_draft_about')?.owner_only).toBe(false)
    expect(selected.find((item) => item.id === 'audit_tour_schema')?.owner_only).toBe(true)
    const html = auditClientMailPreviewHtml('Mediterranean Routes', audit, marks, ownerMarks)
    expect(html).toContain('Lo haces tú')
    expect(html).toContain('Las hace el piloto automático')
    expect(html.indexOf(draft.title)).toBeLessThan(html.indexOf('Lo haces tú'))
    expect(html).toContain('piloto automático no puede')
    expect(html).toContain(ttfb.title)
    expect(html).toContain(draft.title)
    const summary = summarizeExecModes(selected, defaultExecModes(selected))
    expect(summary.ownerOnly).toEqual([ttfb.title, tour.title])
    expect(summary.piloto).toContain('Dejar una guía corta para las IA')
    expect(summary.piloto).toContain(draft.title)
    expect(scheduledConfirmCopy('Mediterranean Routes', summary)).toContain('solo puedes aplicar tú')
  })

  it('prefers snap.geo_audit over host demos', () => {
    const audit = resolveGeoAudit({
      host: 'crm-demo.com',
      geo_audit: {
        overall: 81,
        rating: 'Good',
        summary: 'Audit live.',
        scores: { citability: 80, brand: 80, eeat: 80, technical: 85, schema: 78, platform: 70 },
        findings: [{ id: 'custom', title: 'Hallazgo custom', severity: 'high', result: 'Desde snap.' }],
      },
    })
    expect(audit.overall).toBe(81)
    expect(audit.findings[0].id).toBe('custom')
  })
})

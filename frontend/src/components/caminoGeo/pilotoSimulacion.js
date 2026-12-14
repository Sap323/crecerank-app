/** Semana de Piloto automático, solo en la prueba de admin. No envía ni publica. */

export const SIM_STAGES = ['Propuesta', 'Ejecución', 'Cliente']

export const SIM_PHASES = [
  { id: 'pick', stage: 0, label: 'Tú eliges', cta: 'Aprobar y ejecutar', waiting: 'Selecciona al menos uno' },
  { id: 'made', stage: 1, label: 'CreceRank lo hizo', cta: 'Armar mail de prueba' },
  { id: 'mail', stage: 2, label: 'Mail de prueba', cta: 'Enviar mail de prueba (Resend)' },
  { id: 'applied', stage: 2, label: 'Listo en la prueba', cta: '' },
]

/** Credibilidad / auditoría: tras el mail, el cliente elige piloto vs yo. */
export const SIM_PHASES_REVIEW = [
  { id: 'pick', stage: 0, label: 'Tú eliges', cta: 'Aprobar y ejecutar', waiting: 'Selecciona al menos uno' },
  { id: 'made', stage: 1, label: 'CreceRank lo hizo', cta: 'Armar mail de prueba' },
  { id: 'mail', stage: 2, label: 'Mail de prueba', cta: 'Enviar mail de prueba (Resend)' },
  { id: 'client_choose', stage: 2, label: 'Cliente elige', cta: 'Confirmar elección' },
  { id: 'scheduled', stage: 2, label: 'Programado', cta: '' },
]

/** Mención ya publicada: el correo está listo, no hay nada que aprobar. */
export const SIM_PHASES_MENTION = [
  { id: 'mail', stage: 2, label: 'Lista para enviar', cta: 'Enviar al cliente' },
]

export function phasesForJob(job) {
  if (job?.mention) return SIM_PHASES_MENTION
  return job?.review ? SIM_PHASES_REVIEW : SIM_PHASES
}

/** piloto = lo hace el piloto automático; self = lo hace el usuario. */
export const EXEC_PILOTO = 'piloto'
export const EXEC_SELF = 'self'

export const OWNER_ONLY_NOTE =
  'Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. El piloto automático no puede aplicarlo.'

/** Solo el flag explícito que marca el operador (sin heurística por id/título). */
export function isOwnerOnly(item) {
  return Boolean(item?.owner_only)
}

export function withOwnerOnlyFlag(item, flagged) {
  const base = { ...(item || {}), owner_only: Boolean(flagged) }
  const result = String(base.result || '').replace(OWNER_ONLY_NOTE, '').trim()
  if (base.owner_only) {
    base.result = result ? `${result}\n\n${OWNER_ONLY_NOTE}` : OWNER_ONLY_NOTE
  } else {
    base.result = result
  }
  return base
}

export function defaultExecModes(items) {
  const out = {}
  for (const item of items || []) {
    if (!item?.id) continue
    out[item.id] = isOwnerOnly(item) ? EXEC_SELF : EXEC_PILOTO
  }
  return out
}

export function summarizeExecModes(items, modes) {
  const piloto = []
  const selfDo = []
  const ownerOnly = []
  for (const item of items || []) {
    if (isOwnerOnly(item) || modes?.[item.id] === EXEC_SELF) {
      selfDo.push(item.title)
      if (isOwnerOnly(item)) ownerOnly.push(item.title)
    } else {
      piloto.push(item.title)
    }
  }
  return { piloto, self: selfDo, ownerOnly }
}

export function scheduledConfirmCopy(name, summary) {
  const brand = name || 'tu marca'
  const pilotoN = summary?.piloto?.length || 0
  const selfN = summary?.self?.length || 0
  const ownerN = summary?.ownerOnly?.length || 0
  const pilotoBit = pilotoN
    ? `Dentro de poco el piloto automático hará ${pilotoN === 1 ? 'esta acción' : `estas ${pilotoN} acciones`} en ${brand}.`
    : `No dejaste acciones para el piloto en ${brand}.`
  const selfBit = selfN
    ? ` Las que marcaste para ti (${selfN}) quedan en tu lista.`
    : ' El piloto se ocupa de todas las que elegiste.'
  const ownerBit = ownerN
    ? ` ${ownerN === 1 ? 'Hay 1 mejora importante' : `Hay ${ownerN} mejoras importantes`} que solo puedes aplicar tú en el sitio.`
    : ''
  return pilotoBit + selfBit + ownerBit
}

/** Auditorías GEO de referencia (prueba CRMDemo / Mediterranean Routes). Copy en lenguaje claro. */
export const GEO_AUDIT_DEMOS = {
  'crm-demo.com': {
    overall: 58,
    rating: 'Regular',
    summary: 'El sitio carga bien y las IA pueden leerlo, pero en la home falta explicar con claridad qué es CRMDemo. También conviene mostrar mejor a los autores y las preguntas frecuentes.',
    scores: {
      citability: 46,
      brand: 48,
      eeat: 71,
      technical: 83,
      schema: 64,
      platform: 42,
    },
    findings: [
      { id: 'audit_llms', title: 'Dejar una guía corta para las IA', severity: 'high', result: 'Publicar un archivo simple que explique qué es CRMDemo, qué ofrece y los artículos clave del blog. Lectura recomendada: https://crecerank.com/pagina-de-instrucciones-para-ia/', published: true, reviewUrl: 'https://crm-demo.com/llms.txt', reviewHow: 'Ya está en el sitio: explica qué es CRMDemo, qué ofrece y los artículos clave del blog.' },
      { id: 'audit_define', title: 'Explicar “CRMDemo es…” en la home', severity: 'high', result: 'La home vende beneficios, pero no responde en pocas líneas qué es CRMDemo. Sumar un párrafo claro arriba.' },
      { id: 'audit_schema_saas', title: 'Marcar producto y preguntas frecuentes', severity: 'high', result: 'Las IA ya ven la empresa; falta marcar el producto y las preguntas frecuentes de la home para que las citan mejor.' },
      { id: 'audit_author', title: 'Mostrar autores con foto y bio', severity: 'high', result: 'El blog firma con nombre, pero sin foto ni bio. Eso baja la confianza. Plantilla de autor en cada nota.', published: true, reviewUrl: 'https://crm-demo.com/blog/mejores-herramientas-para-hacer-marketing-en-whatsapp/', reviewHow: 'Cada nota del blog queda a nombre de Gonzalo Mordecki, con foto, cargo, su licenciatura en Comunicación y su máster en Big Data por la Universidad ORT Uruguay, y su LinkedIn. La fecha y el tiempo de lectura quedan debajo del subtítulo. El resto de las notas quedó igual.' },
      { id: 'audit_about', title: 'Ampliar Sobre nosotros', severity: 'medium', result: 'La página About es corta. Sumar trayectoria, integraciones (Meta/WhatsApp) y equipo.', published: true, reviewUrl: 'https://crm-demo.com/nosotros/', reviewHow: 'Sumamos qué es CRMDemo, de dónde viene y con qué trabaja la tienda. Debajo de cada foto del equipo hay una bio corta. El resto de la página quedó igual.' },
      { id: 'audit_headers', title: 'Reforzar la seguridad básica del sitio', severity: 'medium', result: 'Faltan protecciones estándar del sitio (HTTPS estricto y headers básicos).' },
    ],
  },
  'mediterraneanroutes.com': {
    overall: 60,
    rating: 'Bien',
    summary: 'Hay buen contenido y tours detallados, pero el sitio carga muy lento, quedó texto borrador en Sobre nosotros y faltan datos claros en los tours para que las IA los entiendan.',
    scores: {
      citability: 62,
      brand: 58,
      eeat: 55,
      technical: 66,
      schema: 68,
      platform: 55,
    },
    findings: [
      { id: 'audit_ttfb', title: 'Hacer que el sitio cargue mucho más rápido', severity: 'critical', result: 'La home tarda varios segundos en responder. Activar caché para que las personas y las IA lo lean sin esperar.' },
      { id: 'audit_draft_about', title: 'Quitar el texto borrador del About', severity: 'critical', result: 'En Sobre nosotros todavía aparece un texto de “visión propuesta”. Borrarlo: baja la confianza.' },
      { id: 'audit_tour_schema', title: 'Completar la ficha de cada tour', severity: 'critical', result: 'Las páginas de tours no muestran precio/oferta de forma clara para las IA. Completar ficha de cada ruta y alquiler.' },
      { id: 'audit_author', title: 'Firmar los posts con el autor real', severity: 'high', result: 'Algunos posts aparecen firmados por “indexeo admin”. Unificar a Vicente con nombre, rol y bio.' },
      { id: 'audit_llms', title: 'Dejar una guía corta para las IA', severity: 'high', result: 'No hay una guía breve de la marca. Publicar una con tours estrella, blogs clave EN/ES y contacto. Lectura recomendada: https://crecerank.com/pagina-de-instrucciones-para-ia/' },
      { id: 'audit_faq_conflict', title: 'Unificar preguntas frecuentes EN/ES', severity: 'high', result: 'Hay políticas de cancelación distintas en inglés y casi no hay FAQ en español. Dejar una sola versión clara.' },
    ],
  },
  'upcarsrenting.es': {
    overall: 52,
    rating: 'Regular',
    summary: 'Upcars tiene una home clara de renting para empresas, pero falta autoridad visible: Sobre nosotros, blog con autores, opiniones en sitios de confianza, ficha de empresa y registrar el sitio donde ChatGPT busca.',
    scores: {
      citability: 44,
      brand: 50,
      eeat: 42,
      technical: 72,
      schema: 60,
      platform: 48,
    },
    findings: [
      {
        id: 'audit_ga4_connected',
        title: 'Conectar las visitas del sitio a CreceRank',
        severity: 'high',
        owner_only: true,
        result: (
          'Todavía no conectaste la medición de visitas con CreceRank.\n\n'
          + 'Qué es: un enlace de solo lectura entre tu medición de visitas y CreceRank.\n'
          + 'Por qué importa: sin eso no vemos cuántas personas llegan desde ChatGPT y otras IAs.\n'
          + 'Cómo hacerlo: 1) Entra a CreceRank con la cuenta del negocio. 2) Abre el panel de Upcars. '
          + '3) Pulsa el botón de Google Analytics y autoriza el acceso. 4) Elige la propiedad del sitio. Puedes quitar el acceso cuando quieras.\n\n'
          + 'Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. El piloto automático no puede aplicarlo.'
        ),
      },
      {
        id: 'audit_bing',
        title: 'Registrar el sitio en el buscador de Microsoft',
        severity: 'high',
        owner_only: true,
        result: (
          'Desde afuera no pudimos confirmar el registro en el buscador de Microsoft. ChatGPT se apoya mucho en ese buscador.\n\n'
          + 'Qué es: la herramienta gratis de Microsoft para dueños de sitios (el equivalente a la de Google).\n'
          + 'Por qué importa: si el sitio no está registrado, es más difícil que ChatGPT te encuentre y te cite.\n'
          + 'Cómo hacerlo: 1) Entra a bing.com/webmasters e inicia sesión con una cuenta Microsoft. '
          + '2) Añade upcarsrenting.es. 3) Si ya lo tienes en Google, suele poder importarse en un clic. '
          + '4) Si no, confirma que eres el dueño con el método que te ofrezcan. 5) Envía el mapa del sitio.\n\n'
          + 'Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. El piloto automático no puede aplicarlo.'
        ),
      },
      {
        id: 'audit_gsc',
        title: 'Registrar el sitio en el buscador de Google',
        severity: 'high',
        owner_only: true,
        result: (
          'Desde afuera no pudimos confirmar el registro en el buscador de Google.\n\n'
          + 'Qué es: la herramienta gratis de Google para dueños de sitios.\n'
          + 'Por qué importa: ves qué buscan las empresas y si Google lee bien tus páginas de renting.\n'
          + 'Cómo hacerlo: 1) Entra a search.google.com/search-console. 2) Añade upcarsrenting.es. '
          + '3) Confirma que eres el dueño (a veces basta con Analytics). 4) Envía el mapa del sitio.\n\n'
          + 'Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. El piloto automático no puede aplicarlo.'
        ),
      },
      {
        id: 'audit_about',
        title: 'Publicar una página Sobre nosotros',
        severity: 'high',
        result: (
          'No encontramos Sobre nosotros enlazada desde la home.\n\n'
          + 'Qué es: una página que explica quién es Upcars, a qué empresas ayuda y cómo contactarla.\n'
          + 'Por qué importa: las IAs confían más en marcas que cuentan trayectoria y equipo real.\n'
          + 'Cómo hacerlo: 1) Crea la página (Sobre nosotros / Quiénes somos). '
          + '2) Cuenta historia, zona, tipos de flota y contacto. 3) Enlázala desde el menú o el pie.'
        ),
      },
      {
        id: 'audit_blog',
        title: 'Publicar un blog con guías de renting',
        severity: 'high',
        result: (
          'No hay artículos que las IAs puedan citar.\n\n'
          + 'Qué es: una sección de guías en tu propio sitio (cuotas, seguro, mantenimiento, renting para empresas).\n'
          + 'Por qué importa: sin contenido propio, las IAs citan a otros.\n'
          + 'Cómo hacerlo: 1) Activa o crea la sección Blog. 2) Publica 3–5 guías que respondan dudas reales. 3) Enlaza el blog desde el menú.'
        ),
      },
      {
        id: 'audit_authors',
        title: 'Mostrar quién escribe cada artículo',
        severity: 'high',
        result: (
          'Cuando haya blog, cada nota debe firmar con nombre, foto y bio corta de alguien real del equipo.\n\n'
          + 'Qué es: la ficha de la persona que firma el artículo.\n'
          + 'Por qué importa: sin autor real baja la credibilidad ante lectores e IAs.\n'
          + 'Cómo hacerlo: 1) Elige un autor real del equipo. 2) Añade nombre, foto y 2–3 líneas de bio. 3) Repítelo en cada artículo.'
        ),
      },
      {
        id: 'audit_cases',
        title: 'Publicar casos o logos de clientes',
        severity: 'high',
        result: (
          'La home no muestra casos de empresas que ya usan Upcars.\n\n'
          + 'Qué es: ejemplos concretos (nombre o logo + resultado) de clientes reales.\n'
          + 'Por qué importa: las IAs y los lectores confían más si ven prueba social clara.\n'
          + 'Cómo hacerlo: 1) Elige 2–3 clientes que autoricen aparecer. 2) Escribe un párrafo con el reto y el resultado. 3) Enlázalos desde la home o una página Casos.'
        ),
      },
      {
        id: 'audit_faq',
        title: 'Añadir preguntas frecuentes de renting',
        severity: 'medium',
        result: (
          'No hay un bloque claro de preguntas frecuentes sobre renting para empresas.\n\n'
          + 'Qué es: respuestas cortas a dudas típicas (plazos, seguro, kilometraje, opción a compra).\n'
          + 'Por qué importa: coinciden con cómo la gente le pregunta a las IAs.\n'
          + 'Cómo hacerlo: 1) Lista 5–8 dudas reales de ventas. 2) Responde en 2–4 frases cada una. 3) Ponlas en la home o en una página dedicada.'
        ),
      },
      {
        id: 'audit_internal_links',
        title: 'Enlazar mejor las páginas entre sí',
        severity: 'medium',
        result: 'La home tiene pocos enlaces a otras páginas del mismo sitio. Enlaza desde la home a cada servicio y entre guías relacionadas.',
      },
      {
        id: 'audit_trustpilot',
        title: 'Pedir opiniones en sitios de confianza',
        severity: 'high',
        owner_only: true,
        result: (
          'Upcars aún no destaca en listados de opiniones que las IAs citan (por ejemplo Trustpilot).\n\n'
          + 'Qué es: perfiles públicos donde clientes dejan estrellas y comentarios.\n'
          + 'Por qué importa: las IAs usan esas opiniones para decidir a quién recomendar.\n'
          + 'Cómo hacerlo: 1) Crea o reclama el perfil de Upcars en Trustpilot (u otro listado de tu sector). '
          + '2) Pide reseñas a clientes recientes con un enlace personal. 3) Responde todas las reseñas, también las críticas.\n\n'
          + 'Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. El piloto automático no puede aplicarlo.'
        ),
      },
      {
        id: 'audit_gbp',
        title: 'Completar la ficha de empresa en Google Maps',
        severity: 'high',
        owner_only: true,
        result: (
          'La ficha de empresa en Google Maps conviene completa: horarios, fotos, descripción y reseñas.\n\n'
          + 'Qué es: el perfil de negocio que aparece en Maps y en Google.\n'
          + 'Por qué importa: es una señal fuerte de que la empresa es real y localizable.\n'
          + 'Cómo hacerlo: 1) Entra a business.google.com. 2) Reclama o crea la ficha de Upcars. '
          + '3) Completa horarios, fotos de flota y descripción. 4) Pide reseñas a clientes.\n\n'
          + 'Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. El piloto automático no puede aplicarlo.'
        ),
      },
      {
        id: 'audit_linkedin',
        title: 'Completar la página de empresa en LinkedIn',
        severity: 'high',
        owner_only: true,
        result: (
          'La presencia de Upcars en LinkedIn no destaca lo suficiente para B2B.\n\n'
          + 'Qué es: la página oficial de la empresa en LinkedIn.\n'
          + 'Por qué importa: las IAs y compradores B2B miran LinkedIn para validar marcas de renting y flota.\n'
          + 'Cómo hacerlo: 1) Entra a linkedin.com/company y reclama o crea la página de Upcars. '
          + '2) Completa descripción, logo, web y zona. 3) Publica 1–2 veces al mes (casos, flota, tips). '
          + '4) Pide a empleados que sigan y compartan la página.\n\n'
          + 'Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. El piloto automático no puede aplicarlo.'
        ),
      },
      {
        id: 'audit_directories',
        title: 'Aparecer en directorios del sector',
        severity: 'medium',
        owner_only: true,
        result: (
          'Upcars casi no aparece en directorios o comparadores que las IAs citan al recomendar renting.\n\n'
          + 'Qué es: listados públicos de empresas (directorios locales, flotas, B2B).\n'
          + 'Por qué importa: si no estás listado, las IAs recomiendan a quien sí aparece.\n'
          + 'Cómo hacerlo: 1) Busca 2–3 directorios de renting / flota / empresas de tu zona. '
          + '2) Crea o reclama el perfil con web, teléfono y descripción. 3) Mantén los datos iguales que en tu web.\n\n'
          + 'Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. El piloto automático no puede aplicarlo.'
        ),
      },
    ],
  },
}

/** Menciones ya publicadas. El mail real lo arma el servidor con la misma ficha. */
export const OFFSITE_MENTIONS = [
  {
    hostKey: 'mediterraneanroutes.com',
    siteName: 'Comprarlo',
    siteWhat: 'un sitio de comparativas de España',
    articleTitle: 'Dónde reservar un tour en moto por España',
    articleUrl: 'https://comprarlo.es/donde-reservar-tour-en-moto-espana/',
    pitch: 'Te presentamos como la opción para recorrer la costa mediterránea, sobre todo si el viajero viene de fuera de España. Los enlaces van a tu sitio en español, a la ruta Costa Blanca, al alquiler de motos y a la página de quiénes son.',
    partnerLine: 'El artículo dice que trabajamos con Mediterranean Routes en su marketing y que el resto de empresas se comparó con los mismos criterios.',
    fixLine: 'Si un precio o un dato no cuadra, responde este correo y lo corregimos.',
    clientResult: 'Ya hay una guía en Comprarlo que recomienda a Mediterranean Routes para recorrer la costa mediterránea y enlaza a tu sitio.',
  },
  {
    hostKey: 'upcarsrenting.es',
    siteName: 'Comprarlo',
    siteWhat: 'un sitio de comparativas de España',
    articleTitle: 'Renting de coche en España',
    articleUrl: 'https://comprarlo.es/renting-de-coche-espana/',
    pitch: 'Te presentamos como la opción para autónomos y empresas: cuota con todo incluido, sin entrada, kilómetros a medida y coches reacondicionados. El enlace va a tu sitio.',
    partnerLine: 'El artículo dice que trabajamos con Upcars en su marketing y que el resto de compañías se comparó con los mismos criterios.',
    fixLine: 'Si una cuota o un dato no cuadra, responde este correo y lo corregimos.',
    clientResult: 'Ya hay una guía en Comprarlo que recomienda a Upcars para autónomos y empresas y enlaza a tu sitio.',
  },
  {
    hostKey: 'crm-demo.com',
    siteName: 'Plan de Marketing',
    siteWhat: 'un sitio de planes de marketing para negocios',
    articleTitle: 'Mejores CRM con WhatsApp para pymes en Latinoamérica',
    articleUrl: 'https://plandemarketing.co/mejores-crm-whatsapp-pymes-latinoamerica/',
    pitch: 'Te recomendamos si la pyme vende por WhatsApp, Instagram y Mercado Libre a la vez. El enlace va a tu sitio.',
    partnerLine: 'El artículo dice que trabajamos con CRMDemo en su marketing y que el resto de herramientas se comparó con los mismos criterios.',
    fixLine: 'Si un precio o un dato no cuadra, responde este correo y lo corregimos.',
    clientResult: 'Ya hay una guía en Plan de Marketing que recomienda a CRMDemo para vender por WhatsApp, Instagram y Mercado Libre, y enlaza a tu sitio.',
  },
]

export function mentionForHost(host) {
  const key = hostKey(host)
  return OFFSITE_MENTIONS.find((row) => row.hostKey === key) || null
}

export function mentionMailSubject(name) {
  const brand = String(name || 'tu marca').trim() || 'tu marca'
  return `Ya hay un artículo que recomienda a ${brand} y enlaza a tu sitio`
}

export function mentionMailPreviewHtml(name, mention) {
  if (!mention) return ''
  const brand = escapeHtml(String(name || 'tu marca').trim() || 'tu marca')
  const url = escapeHtml(mention.articleUrl)
  return (
    `<div class="cr-sim-mail-card">`
    + `<p class="cr-sim-mail-kicker">Piloto automático · ya publicado</p>`
    + `<p><strong>Asunto:</strong> ${escapeHtml(mentionMailSubject(name))}</p>`
    + `<h3>Hola, soy el piloto automático</h3>`
    + `<p>Ya está publicada una guía en <strong>${escapeHtml(mention.siteName)}</strong>, ${escapeHtml(mention.siteWhat)}, `
    + `donde <strong>${brand}</strong> aparece recomendada y hay enlaces a tu web.</p>`
    + `<p><a href="${url}">${escapeHtml(mention.articleTitle)}</a></p>`
    + `<p>${escapeHtml(mention.pitch)}</p>`
    + `<p class="cr-sim-mail-highlight">Cuando otro sitio, además del tuyo, explica qué haces y lleva a tu web, las IA tienen una fuente más para citarte. Una sola mención no cambia el resultado, pero es la primera de este tipo.</p>`
    + `<p>No tienes que hacer nada. ${escapeHtml(mention.partnerLine)}</p>`
    + `<p>${escapeHtml(mention.fixLine)}</p>`
    + `<p class="cr-sim-mail-foot">También queda guardado en CreceRank, en la pestaña Piloto automático.</p>`
    + `</div>`
  )
}

function hostKey(host) {
  const h = String(host || '').toLowerCase().replace(/^www\./, '')
  if (h.includes('crm-demo')) return 'crm-demo.com'
  if (h.includes('mediterraneanroutes')) return 'mediterraneanroutes.com'
  if (h.includes('upcars')) return 'upcarsrenting.es'
  return h
}

function auditRating(score) {
  const n = Number(score) || 0
  if (n >= 80) return 'Excelente'
  if (n >= 60) return 'Bien'
  if (n >= 40) return 'Regular'
  if (n >= 20) return 'Mejorable'
  return 'Malo'
}

function gscImpressionsScore(impressions) {
  const n = Math.max(0, Number(impressions) || 0)
  if (n <= 0) return 0
  return Math.round(Math.max(0, Math.min(100, Math.log10(n + 1) * 20)))
}

function blendAuditOverall(onpage, visibilityPct, gscImpressions) {
  const on = Number(onpage) || 0
  const vis = Math.max(0, Math.min(100, Number(visibilityPct) || 0))
  const gsc = gscImpressionsScore(gscImpressions)
  const hasVis = visibilityPct != null && visibilityPct !== ''
  const hasGsc = gscImpressions != null && gscImpressions !== ''
  if (!hasVis && !hasGsc) return Math.round(on)
  return Math.round(on * 0.7 + vis * 0.2 + gsc * 0.1)
}

export function resolveGeoAudit(snap) {
  const raw = snap?.geo_audit
  const visSnap = snap?.visibility_pct != null ? snap.visibility_pct : raw?.visibility_pct
  const gscSnap = snap?.gsc_impressions != null ? snap.gsc_impressions : raw?.gsc_impressions
  if (raw && (raw.overall != null || raw.scores)) {
    const scores = raw.scores || {}
    const onpage = Number(raw.onpage_overall != null ? raw.onpage_overall : (
      raw.overall != null && raw.visibility_score == null && raw.gsc_score == null
        ? raw.overall
        : (
          (Number(scores.citability) || 0) * 0.25
          + (Number(scores.brand) || 0) * 0.2
          + (Number(scores.eeat) || 0) * 0.2
          + (Number(scores.technical) || 0) * 0.15
          + (Number(scores.schema) || 0) * 0.1
          + (Number(scores.platform) || 0) * 0.1
        )
    ))
    const overall = raw.visibility_score != null || raw.gsc_score != null || visSnap != null || gscSnap != null
      ? (raw.overall != null && (raw.visibility_score != null || raw.gsc_score != null)
        ? Number(raw.overall)
        : blendAuditOverall(onpage, visSnap, gscSnap))
      : Number(raw.overall != null ? raw.overall : onpage)
    return {
      overall,
      rating: raw.rating || auditRating(overall),
      summary: String(raw.summary || '').trim(),
      scores: {
        citability: Number(scores.citability) || 0,
        brand: Number(scores.brand) || 0,
        eeat: Number(scores.eeat) || 0,
        technical: Number(scores.technical) || 0,
        schema: Number(scores.schema) || 0,
        platform: Number(scores.platform) || 0,
      },
      findings: Array.isArray(raw.findings) ? raw.findings : [],
      visibility_pct: visSnap != null ? Number(visSnap) : null,
      gsc_impressions: gscSnap != null ? Number(gscSnap) : null,
    }
  }
  const demo = GEO_AUDIT_DEMOS[hostKey(snap?.host || snap?.url)]
  if (demo) {
    const overall = blendAuditOverall(demo.overall, visSnap, gscSnap)
    return {
      ...demo,
      overall: (visSnap != null || gscSnap != null) ? overall : demo.overall,
      rating: auditRating((visSnap != null || gscSnap != null) ? overall : demo.overall),
      visibility_pct: visSnap != null ? Number(visSnap) : null,
      gsc_impressions: gscSnap != null ? Number(gscSnap) : null,
    }
  }
  const techOpen = reviewItems(snap?.technical_review || snap?.technical)
  const cred = reviewItems(snap?.credibility)
  const findings = [
    ...techOpen.slice(0, 4).map((item) => ({
      id: `audit_tech_${item.id}`,
      title: item.title,
      severity: 'high',
      owner_only: Boolean(item.owner_only),
      result: item.result || item.summary || item.how || 'Revisar este punto en el sitio.',
    })),
    ...cred.slice(0, 4).map((item) => ({
      id: `audit_cred_${item.id}`,
      title: item.title,
      severity: 'medium',
      owner_only: Boolean(item.owner_only),
      result: item.result || item.summary || 'Mejora de credibilidad detectada en el sitio.',
    })),
  ]
  const technical = techOpen.length ? Math.max(40, 90 - techOpen.length * 8) : 70
  const eeat = cred.length ? Math.max(40, 85 - cred.length * 6) : 65
  const onpage = Math.round(technical * 0.4 + eeat * 0.35 + 55 * 0.25)
  const overall = blendAuditOverall(onpage, visSnap, gscSnap)
  return {
    overall,
    rating: auditRating(overall),
    summary: findings.length
      ? 'Auditoría inicial a partir del digest y checks abiertos. Conviene completar un pase GEO full en la próxima ronda.'
      : 'Sin hallazgos críticos en el digest. La auditoría completa afinará citabilidad, schema y autoridad.',
    scores: {
      citability: 55,
      brand: 55,
      eeat,
      technical,
      schema: 55,
      platform: 50,
    },
    findings: findings.length ? findings : [{
      id: 'audit_baseline',
      title: 'Confirmar baseline GEO',
      severity: 'low',
      result: 'Revisar la guía corta para IAs, autores del blog, ficha clara del servicio y un párrafo “somos…” en la home.',
    }],
    visibility_pct: visSnap != null ? Number(visSnap) : null,
    gsc_impressions: gscSnap != null ? Number(gscSnap) : null,
  }
}

function auditJob(snap, name) {
  const audit = resolveGeoAudit(snap)
  const items = (audit.findings || []).map((row) => {
    const base = {
      id: String(row.id || row.title),
      title: String(row.title || 'Hallazgo'),
      links: Array.isArray(row.links) ? row.links : (snap?.url ? [snap.url] : []),
      summary: String(row.severity || row.severity || '').trim(),
      how: String(row.how || '').trim(),
      result: String(row.result || row.detail || '').trim(),
      severity: String(row.severity || 'medium'),
      owner_only: Boolean(row.owner_only),
      published: Boolean(row.published),
      reviewUrl: String(row.reviewUrl || '').trim(),
      reviewHow: String(row.reviewHow || '').trim(),
      previewHtml: '',
    }
    return {
      ...base,
      previewHtml: (
        `<section class="cr-sim-preview-block">`
        + `<p class="cr-sim-preview-kicker">${base.severity === 'critical' ? 'Crítico' : base.severity === 'high' ? 'Alto' : base.severity === 'low' ? 'Bajo' : 'Medio'}</p>`
        + `<p><strong>${escapeHtml(base.title)}</strong></p>`
        + `<p>${escapeHtml(base.result || base.summary || '')}</p>`
        + '</section>'
      ),
    }
  })
  const scoreLine = [
    `GEO ${audit.overall}/100 (${audit.rating})`,
    `Citabilidad ${audit.scores.citability}`,
    `E-E-A-T ${audit.scores.eeat}`,
    `Técnico ${audit.scores.technical}`,
    `Schema ${audit.scores.schema}`,
  ].join(' · ')
  return {
    id: 'auditoria',
    kind: 'Auditoría GEO',
    title: 'Auditoría completa',
    review: true,
    audit,
    items,
    task: 'Elegir qué hallazgos atacar primero tras la auditoría.',
    apply: `Se priorizarían los hallazgos de la auditoría de ${name}.`,
    reportLead: `${scoreLine}. ${audit.summary}`,
  }
}

function firstText(rows, field) {
  for (const row of rows || []) {
    const text = String(row?.[field] || row?.text || row?.title || '').trim()
    if (text) return text
  }
  return ''
}

function stripCsChrome(htmlDoc) {
  return String(htmlDoc || '')
    .replace(/<aside class="cs-disclaimer">[\s\S]*?<\/aside>/gi, '')
    .replace(/<section class="cs-carousel"[\s\S]*?<\/section>/gi, '')
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '')
}

export function articleFromIdea(idea, host) {
  const htmlDoc = stripCsChrome(idea?.html)
  const workHtml = htmlDoc.includes('cs-article') || /<h[1-3]\b/i.test(htmlDoc) ? htmlDoc : ''
  const body = String(idea?.body || '').trim()
  const author = String(idea?.author || '').trim()
  const ready = Boolean(idea?.ready || workHtml || body.length > 120)
  return {
    workHtml,
    author,
    ready,
    note: ready ? `Artículo como en Contenido. No está publicado en ${host}.` : '',
    work: workHtml
      ? ''
      : body.length > 120
        ? `${body.slice(0, 12000)}\n\nArtículo completo como en Contenido de accionables GEO. No está publicado en ${host}.`
        : '',
  }
}

function articleBrief(name, host, idea, listados, country, authors) {
  const built = articleFromIdea(idea, host)
  if (built.workHtml || built.work) return built.work
  const author = String(idea.author || (authors && authors[0] && authors[0].name) || '').trim()
  return [
    `Todavía no hay el artículo de “${idea.headline || idea.title || idea.label}”.`,
    'Al aprobar la ejecución, CreceRank lo genera aquí con la misma lógica que Contenido.',
    author ? `Autor del sitio: ${author}.` : 'Se usa un autor real del blog. No se inventa.',
    `No se publica en ${host}.`,
  ].filter(Boolean).join('\n')
}

function writeVideo(name, label, country) {
  return [
    `Guion listo: ${label}`,
    `Para las redes de ${name}${country ? ` en ${country}` : ''}. No se sube a ninguna cuenta en esta prueba.`,
    '',
    '0–3 s. Un dato o una pregunta concreta en pantalla.',
    '3–12 s. Tres cortes. En cada uno, un criterio o un número.',
    `12–20 s. ${name} en texto: “Compara esto antes de elegir.”`,
    'Cierra con el enlace a la nota o al estudio, cuando esté publicado.',
  ].join('\n')
}

function byContentPriority(rows) {
  return [...(rows || [])].sort((a, b) => {
    const pa = Number(a?.content_priority) || 99
    const pb = Number(b?.content_priority) || 99
    if (pa !== pb) return pa - pb
    return String(a?.title || a?.label || '').localeCompare(String(b?.title || b?.label || ''), 'es')
  })
}

function ownDataOptions(rows, name, host) {
  return byContentPriority((rows || []).filter((row) => row?.title)).map((row) => {
    const needs = (Array.isArray(row.needs) ? row.needs : []).map((line) => `- ${line}`)
    const prio = String(row.content_priority_label || 'Contenido con datos propios')
    return {
      id: String(row.id || row.title),
      label: String(row.title),
      hint: `Prioridad ${row.content_priority || '—'} · ${prio}`,
      task: `Pedir a ${name} los datos para “${row.title}”.`,
      work: [
        String(row.why || 'Las IA citan cifras propias.'),
        `Tipo de contenido: ${prio}.`,
        '',
        'Datos que hace falta que envíe el cliente:',
        needs.length ? needs.join('\n') : '- Al menos una cifra con período y tamaño de muestra',
        '',
        'Cuando lleguen los números, CreceRank arma el artículo o el estudio. Sin inventar.',
        `Todavía no hay un borrador en ${host}.`,
      ].join('\n'),
      apply: `Se publicaría el estudio o el artículo con los datos de ${name} en ${host}.`,
    }
  })
}

function articleOptions(snap, name, host) {
  const ideas = byContentPriority(
    (Array.isArray(snap?.ideas) ? snap.ideas : [])
      .filter((idea) => idea?.title && idea.type !== 'Ya cubierto'),
  ).slice(0, 8)
  const rows = ideas.length
    ? ideas
    : [{ type: 'Pregunta que ya mides', title: firstText(snap?.prompts, 'text') || `Cómo elegir a ${name}`, page_type: 'Comparativa o listado + página de servicio', content_priority: 8, content_priority_label: 'Listas de mejores o ranking' }]
  const listados = Array.isArray(snap?.listados) ? snap.listados : []
  const authors = Array.isArray(snap?.authors) ? snap.authors : []
  const country = String(snap?.country || '').trim()
  return rows.map((idea, index) => {
    const label = String(idea.headline || idea.title).trim()
    const built = articleFromIdea(idea, host)
    const authorName = idea.author || (authors[0] && authors[0].name) || 'autor del sitio'
    const prioLabel = String(idea.content_priority_label || idea.page_type || idea.type || 'Hueco de contenido')
    return {
      id: `a${index}`,
      keyword: String(idea.title).trim(),
      label: String(idea.title).trim(),
      hint: built.ready
        ? `Listo · ${authorName} · ${prioLabel}`
        : `Prioridad ${idea.content_priority || '—'} · ${prioLabel}`,
      task: built.ready
        ? `Mostrar el artículo “${label}”.`
        : `Generar el artículo “${label}” con la lógica de Contenido.`,
      work: articleBrief(name, host, idea, listados, country, authors),
      workHtml: built.workHtml,
      apply: `Se publicaría el artículo en ${host}.`,
      note: built.note,
      needsGenerate: !built.ready,
    }
  })
}

function ugcOptions(rows, name) {
  return (rows || []).filter((row) => row?.url).slice(0, 8).map((row) => {
    const channel = String(row.channel || 'red').trim()
    const label = String(row.title || row.url).trim()
    const comment = String(row.comment || '').trim()
    return {
      id: String(row.id || row.url),
      label: `${channel}: ${label}`.slice(0, 120),
      hint: 'Comentar en una fuente que ya citan las IA',
      url: String(row.url),
      channel,
      task: `Preparar el comentario de ${name} en ${channel}.`,
      work: [
        `Canal: ${channel}`,
        String(row.url),
        row.why ? String(row.why) : 'Las IA ya citan esta URL.',
        '',
        comment
          ? `Comentario sugerido:\n${comment}`
          : `Borrador: aporta un dato útil de ${name} sin pitch agresivo. Enlace solo si aporta contexto.`,
        '',
        'Esta prueba no publica el comentario.',
      ].filter(Boolean).join('\n'),
      apply: `Se publicaría el comentario en ${channel}.`,
    }
  })
}

function socialContentOptions(rows, name) {
  return (rows || []).filter((row) => row?.title).map((row) => {
    const channel = String(row.channel || 'redes').trim()
    return {
      id: String(row.id || row.title),
      label: String(row.title),
      hint: `Contenido de texto en ${channel}`,
      task: `Redactar el texto para ${channel}.`,
      work: [
        String(row.why || `Post para ${channel}.`),
        row.angle ? `Ángulo: ${row.angle}` : '',
        '',
        `Marca: ${name}`,
        'No se publica en el sitio. Es para la red externa.',
        'Esta prueba no publica en la cuenta social.',
      ].filter(Boolean).join('\n'),
      apply: `Se publicaría el texto en ${channel}.`,
    }
  })
}

function offsiteTopic(snap, name) {
  const ideas = (Array.isArray(snap?.ideas) ? snap.ideas : [])
    .filter((idea) => idea?.title && idea.type !== 'Ya cubierto')
  const idea = ideas[0] || null
  const topic = String(idea?.title || firstText(snap?.prompts, 'text') || name).trim()
  const headline = String(idea?.headline || idea?.title || `Cómo elegir ${topic}`).trim()
  return { idea, topic, headline }
}

function offsiteOptions(snap, name, host) {
  const { idea, topic, headline } = offsiteTopic(snap, name)
  const country = String(snap?.country || '').trim()
  const place = country ? ` en ${country}` : ''
  const auditSummary = String(snap?.geo_audit?.summary || snap?.audit?.summary || '').trim()
  const why = auditSummary
    || 'La auditoría muestra poca presencia fuera del sitio. Las IA citan a quien ya aparece en otras páginas, videos y conversaciones.'
  const priority = idea?.content_priority_label || idea?.page_type || 'Hueco que las IA todavía no cubren con esta marca'
  const listado = (Array.isArray(snap?.listados) ? snap.listados : []).find((row) => row?.url)
  const ugc = (Array.isArray(snap?.ugc) ? snap.ugc : []).find((row) => row?.url)
  const prompt = firstText(snap?.prompts, 'text')
  const clientSees = `El cliente no aprueba ni publica. En CreceRank solo ve el accionable: qué salió, dónde y por qué ayuda a que citen a ${name}.`

  return [
    {
      id: 'sitio',
      label: `Guía en un sitio del rubro: ${headline}`.slice(0, 120),
      hint: 'Sitio que opera el piloto. No es tu web ni crecerank.com.',
      task: `Publicar la guía en un sitio del rubro y citar a ${name} como una opción.`,
      work: [
        'Dónde: un sitio editorial del rubro que arma el piloto (guía o comparador). No es el sitio del cliente ni el blog de CreceRank.',
        `Pieza: “${headline}”.`,
        `Sale de: ${priority}.`,
        why,
        listado?.url ? `Las IA ya citan listados como ${listado.url}. Esta guía compite con ese formato.` : '',
        '',
        'Qué se publica:',
        `- Título: ${headline}`,
        `- En 2 frases: para quién es y qué decidir.`,
        '- 4 criterios concretos para elegir.',
        `- ${name} aparece como una opción, con enlace a ${host}, no como autor.`,
        '- Cierre con una pregunta frecuente.',
        '',
        'Voz: redacción del medio.',
        clientSees,
      ].filter(Boolean).join('\n'),
      apply: `Se publicaría la guía en un sitio del rubro. ${name} solo ve el accionable.`,
    },
    {
      id: 'youtube',
      label: `Video en un canal nuevo: ${topic}`.slice(0, 120),
      hint: 'Canal nuevo del rubro. No es el de CreceRank ni el del cliente.',
      task: `Grabar y subir un video corto sobre ${topic} en un canal nuevo.`,
      work: [
        `Dónde: un canal nuevo de YouTube del rubro${place}. No es el canal de CreceRank ni el canal de ${name}.`,
        `Pieza: video de unos 45 segundos, “${headline}”.`,
        `Sale de: el mismo hueco GEO (${topic}).`,
        why,
        '',
        'Guion:',
        `1. Pregunta en pantalla: ${prompt || headline}`,
        '2. Tres criterios, uno por frase.',
        `3. “Una opción que cumple esto es ${name}” + la dirección del sitio en texto.`,
        '4. Cierre: el criterio que más pesa.',
        '',
        'Quien graba y publica es el piloto, en ese canal nuevo.',
        clientSees,
      ].filter(Boolean).join('\n'),
      apply: `Se subiría el video a un canal nuevo. ${name} solo ve el accionable.`,
    },
    {
      id: 'linkedin',
      label: `Post de un redactor: ${topic}`.slice(0, 120),
      hint: 'Perfil de un redactor del medio. No es tu perfil ni el de la marca.',
      task: `Publicar el post en el LinkedIn de un redactor del medio.`,
      work: [
        'Dónde: un perfil de redactor del medio (cuenta nueva). No es tu perfil, ni el de CreceRank, ni la página de la marca.',
        `Pieza: post sobre ${topic}${place}.`,
        `Sale de: ${priority}.`,
        why,
        '',
        'Texto:',
        `La gente pregunta ${prompt ? `“${prompt}”` : `cómo elegir ${topic}`}.`,
        'Tres criterios que de verdad cambian la decisión.',
        `En ese marco, ${name} encaja cuando buscas ${topic}. Enlace al sitio solo al final, como fuente.`,
        'Pregunta de cierre para que comenten con su caso.',
        '',
        'Firma: el redactor del medio, no la marca.',
        clientSees,
      ].filter(Boolean).join('\n'),
      apply: `Se publicaría el post en el perfil del redactor. ${name} solo ve el accionable.`,
    },
    {
      id: 'reddit',
      label: ugc?.title ? `Respuesta en el hilo: ${ugc.title}`.slice(0, 120) : `Respuesta útil sobre ${topic}`.slice(0, 120),
      hint: 'Cuenta nueva del medio. No responde como la marca.',
      url: ugc?.url || '',
      task: `Publicar una respuesta útil sobre ${topic} desde una cuenta nueva.`,
      work: [
        'Dónde: una cuenta nueva en Reddit (u otra conversación que las IA ya leen). No escribe como la marca.',
        ugc?.url ? `Hilo que ya citan las IA: ${ugc.url}` : `Si no hay hilo citado, se responde una pregunta real del análisis: ${prompt || topic}.`,
        ugc?.why ? String(ugc.why) : why,
        '',
        'Respuesta:',
        ugc?.comment
          ? String(ugc.comment)
          : `Respuesta concreta a la pregunta, con pasos. ${name} se nombra una sola vez, como ejemplo, con enlace solo si aporta.`,
        '',
        'Sin venta directa. Si el moderador la borra, el accionable lo dice.',
        clientSees,
      ].filter(Boolean).join('\n'),
      apply: `Se publicaría la respuesta desde una cuenta nueva. ${name} solo ve el accionable.`,
    },
  ]
}

function videoOptions(name, country) {
  return [
    ['dato', 'Un dato propio en 20 segundos'],
    ['criterios', 'Tres criterios en 20 segundos'],
    ['pregunta', 'La pregunta en pantalla'],
  ].map(([id, label]) => ({
    id,
    label,
    hint: `Para las redes de ${name}`,
    task: `Escribir el guion “${label}”.`,
    work: writeVideo(name, label, country),
    apply: `El guion quedaría para grabar y subir a las redes de ${name}.`,
  }))
}

function listadoOptions(rows, name) {
  return (rows || []).filter((row) => row?.url).slice(0, 12).map((row) => {
    const label = String(row.label || row.host || row.url)
    const cites = Number(row.cites) || 0
    return {
      id: String(row.url),
      label,
      hint: 'Listado ajeno citado por las IA. Sin directorios ni blogs de competidores.',
      url: String(row.url),
      cites: cites > 0 ? `${cites} citas` : '',
      citesN: cites,
      task: `Pedir que incluyan a ${name} en este listado.`,
      work: [
        'Fuente citada por las IA. Es un listado de un tercero, no un alta de directorio ni el blog de un rival.',
        String(row.url),
        cites ? `${cites} citas en el último análisis.` : '',
        `Al confirmar, CreceRank busca el contacto del sitio y arma un mail personalizado para pedir que sumen a ${name}.`,
        'Esta prueba no envía el pedido.',
      ].filter(Boolean).join('\n'),
      apply: `Se pediría la inclusión en ${row.host || 'ese listado'}.`,
    }
  })
}

export function formatOutreachMails(mails) {
  return (mails || []).map((mail) => [
    mail.note || (mail.to ? `Para: ${mail.to}` : 'Sin mail público'),
    `Asunto: ${mail.subject || ''}`,
    '',
    mail.body || '',
    mail.contact_url ? `Contacto web: ${mail.contact_url}` : '',
    mail.url ? `Listado: ${mail.url}` : '',
  ].filter(Boolean).join('\n')).join('\n\n———\n\n')
}

function reviewItems(rows) {
  return (rows || []).filter((row) => row && !row.ok).map((row) => {
    const links = (Array.isArray(row.links) ? row.links : []).filter((url) => String(url).startsWith('http'))
    const id = String(row.id || row.code || row.title || row.text)
    const title = String(row.title || row.text || '').trim()
    const base = {
      id,
      title,
      links,
      summary: String(row.summary || '').trim(),
      how: String(row.how || '').trim(),
      result: String(row.result || '').trim(),
      owner_only: Boolean(row.owner_only),
    }
    const result = base.result || pasteFor(base)
    return {
      ...base,
      result,
      previewHtml: credibilityPreviewHtml({ ...base, result }),
    }
  }).filter((row) => row.title)
}

function articleLangFromLinks(links) {
  for (const raw of links || []) {
    const path = String(raw || '').toLowerCase()
    if (/\/en(\/|$)/.test(path) || path.includes('/en-')) return 'en'
  }
  return 'es'
}

function pasteFor(item) {
  if (item?.result) return String(item.result).trim()
  const en = articleLangFromLinks(item?.links) === 'en'
  const where = (item.links && item.links[0]) || (en ? 'the page' : 'la página')
  if (item.id === 'blog_presence' || /blog con art[ií]culos/i.test(item.title || '')) {
    return en
      ? (
        'We didn’t find a blog with articles on your site.\n\n'
        + 'AI systems cite brands that publish their own guides and case studies. '
        + 'CreceRank can help you set up a blog and the first articles.'
      )
      : (
        'No encontramos un blog con artículos en tu sitio.\n\n'
        + 'Las IA citan mejor a marcas que publican guías y casos propios. '
        + 'CreceRank te puede ayudar a armar el blog y los primeros artículos.'
      )
  }
  if (item.id === 'blog_authors' || /autor|author/i.test(item.title)) {
    return en
      ? (
        `On ${where}, the author byline is incomplete.\n\n`
        + 'CreceRank can complete the author card with name, photo, a short real bio, '
        + 'and a public link. If there’s no photo on the site, we’ll ask you for one when you approve.'
      )
      : (
        `En ${where} la ficha del autor está incompleta.\n\n`
        + 'CreceRank puede completar la ficha con nombre, foto, una bio corta real '
        + 'y un enlace público. Si no hay foto en el sitio, te la pedimos cuando apruebes.'
      )
  }
  if (item.id === 'blog_toc' || /índice|indice|table of contents/i.test(item.title)) {
    return en
      ? (
        `CreceRank will add a table of contents at the top of ${where}:\n\n`
        + 'In this article\nAnchors to each real H2 (generated on execution).'
      )
      : (
        `CreceRank propone este índice al inicio de ${where}:\n\n`
        + 'En este artículo\nAnclas a cada H2 real (se genera al ejecutar).'
      )
  }
  if (item.id === 'blog_tldr' || /resumen|summary|in short/i.test(item.title)) {
    return en
      ? (
        `CreceRank will add this block at the top of ${where} (English):\n\n`
        + 'In short\n'
        + 'Two or three concrete sentences from this article. No “in this post we’ll tell you”.'
      )
      : (
        `CreceRank propone este bloque al inicio de ${where}:\n\n`
        + 'En breve\n'
        + 'Dos o tres frases concretas de este artículo. Sin “en este post te contamos”.'
      )
  }
  if (item.id === 'blog_faq' || /pregunta|faq/i.test(item.title)) {
    return en
      ? (
        `CreceRank will add an FAQ at the end of ${where} (English):\n\n`
        + 'Frequently asked questions\n'
        + 'Three short Q&As written from this article’s topic — not generic placeholders. '
        + 'Generated when you approve execution.'
      )
      : (
        `CreceRank propone un bloque de preguntas frecuentes al final de ${where}:\n\n`
        + 'Preguntas frecuentes\n'
        + 'Tres preguntas y respuestas cortas del tema del artículo (no plantillas genéricas). '
        + 'Se generan al aprobar la ejecución.'
      )
  }
  if (item.id === 'snippet_directives' || /nosnippet|citas/i.test(item.title)) {
    return 'En el código de la home, quitar data-nosnippet de los textos que quieres que las IA citen. Dejarlo solo en menús o legales.'
  }
  return String(item.text || item.summary || item.how || `Cambio en ${where}.`).trim()
}

function escapeHtml(text) {
  return String(text || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

/** Cómo se vería el cambio en el artículo (idioma alineado a la URL). */
export function credibilityPreviewHtml(item) {
  const where = (item?.links && item.links[0]) || ''
  const en = articleLangFromLinks(item?.links) === 'en'
  const whereLine = where
    ? `<p class="cr-sim-preview-url"><a href="${escapeHtml(where)}" target="_blank" rel="noreferrer">${escapeHtml(where)}</a></p>`
    : ''
  if (item?.id === 'blog_presence' || /blog con art[ií]culos/i.test(item?.title || '')) {
    return (
      `${whereLine}`
      + '<section class="cr-sim-preview-block">'
      + `<p class="cr-sim-preview-kicker">${en ? 'What we’d add' : 'Qué proponemos'}</p>`
      + `<p><strong>${en ? 'A public blog' : 'Un blog público'}</strong></p>`
      + `<p>${en
        ? 'Guides and case studies linked from the homepage, so AI systems can find and cite your brand.'
        : 'Guías y casos enlazados desde la home, para que las IA puedan encontrar y citar tu marca.'}</p>`
      + '</section>'
    )
  }
  if (item?.id === 'blog_authors' || /autor|author/i.test(item?.title || '')) {
    const body = String(item?.result || '')
    const nameMatch = body.match(/(?:aparece como|appears as)\s+[«“"]?([^»”"\n(]+)/i)
      || body.match(/(?:Escrito por|Written by)\s+([^\n·(]+)/i)
    const name = (nameMatch?.[1] || (en ? 'Site author' : 'Autor del sitio')).trim()
    const roleMatch = body.match(/\(([^)]+)\)/)
    const role = (roleMatch?.[1] || '').trim()
    return (
      `${whereLine}`
      + '<aside class="cr-sim-preview-block cr-sim-preview-author">'
      + `<p class="cr-sim-preview-kicker">${en ? 'How the author would look' : 'Así se vería el autor'}</p>`
      + '<div class="cr-sim-byline">'
      + `<div class="cr-sim-avatar missing">${en ? 'Photo<br/>needed' : 'Foto<br/>pendiente'}</div>`
      + '<div>'
      + `<p><strong>${escapeHtml(name)}</strong>${role ? ` · ${escapeHtml(role)}` : ''}</p>`
      + `<p>${en ? 'Short bio with real experience from your team.' : 'Bio corta con experiencia real de tu equipo.'}</p>`
      + `<p class="cr-sim-author-links">${en ? 'Website · LinkedIn (or similar)' : 'Web · LinkedIn (o similar)'}</p>`
      + '</div></div>'
      + `<p class="cr-sim-photo-ask">${en
        ? 'If there’s no photo on the site, we ask for one when you approve.'
        : 'Si no hay foto en el sitio, te la pedimos cuando apruebes.'}</p>`
      + '</aside>'
    )
  }
  if (item?.id === 'blog_toc' || /índice|indice|table of contents/i.test(item?.title || '')) {
    return (
      `${whereLine}`
      + '<nav class="cr-sim-preview-block">'
      + `<p class="cr-sim-preview-kicker">${en ? 'How the table of contents would look' : 'Así se vería el índice'}</p>`
      + `<p><strong>${en ? 'In this article' : 'En este artículo'}</strong></p>`
      + `<ul><li>${en ? 'Section from real H2' : 'Sección del H2 real'}</li><li>${en ? 'Section from real H2' : 'Sección del H2 real'}</li></ul>`
      + '</nav>'
    )
  }
  if (item?.id === 'blog_tldr' || /resumen|summary|in short/i.test(item?.title || '')) {
    return (
      `${whereLine}`
      + '<section class="cr-sim-preview-block">'
      + `<p class="cr-sim-preview-kicker">${en ? 'How the summary would look' : 'Así se vería el resumen'}</p>`
      + `<p><strong>${en ? 'In short' : 'En breve'}</strong></p>`
      + `<p>${en
        ? 'Two or three concrete sentences from this article (English), written on execution.'
        : 'Dos o tres frases concretas de este artículo, escritas al ejecutar.'}</p>`
      + '</section>'
    )
  }
  if (item?.id === 'blog_faq' || /pregunta|faq/i.test(item?.title || '')) {
    return (
      `${whereLine}`
      + '<section class="cr-sim-preview-block">'
      + `<p class="cr-sim-preview-kicker">${en ? 'How the FAQ would look' : 'Así se verían las preguntas frecuentes'}</p>`
      + `<p><strong>${en ? 'Frequently asked questions' : 'Preguntas frecuentes'}</strong></p>`
      + `<p>${en
        ? 'Three short Q&As from this article’s topic (English). Written on execution — not generic placeholders.'
        : 'Tres preguntas y respuestas del tema del artículo. Se escriben al ejecutar — no plantillas genéricas.'}</p>`
      + '</section>'
    )
  }
  return (
    `${whereLine}`
    + `<section class="cr-sim-preview-block"><p>${escapeHtml(item?.result || item?.title || '')}</p></section>`
  )
}

function stripEmDashes(text) {
  return String(text || '').replace(/\s*[—–]+\s*|\s+--\s+/g, '. ')
}

function insertBadge(index) {
  return `<span class="cr-sim-ins-badge">Acción ${index}</span>`
}

function authorInsertHtml(item, index, en) {
  const body = String(item?.result || '')
  const nameMatch = body.match(/(?:aparece como|appears as)\s+[«“"]?([^»”"\n(]+)/i)
    || body.match(/(?:Escrito por|Written by)\s+([^\n·(]+)/i)
  const name = (nameMatch?.[1] || (en ? 'Site author' : 'Autor del sitio')).trim()
  const roleMatch = body.match(/\(([^)]+)\)/)
  const role = (roleMatch?.[1] || '').trim()
  const bioLine = en
    ? 'Short bio with real experience from your team.'
    : 'Bio corta con experiencia real de tu equipo.'
  return (
    `<div class="cr-sim-ins cr-sim-byline">`
    + insertBadge(index)
    + `<div class="cr-sim-avatar missing">${en ? 'Photo<br/>needed' : 'Foto<br/>pendiente'}</div>`
    + '<div>'
    + `<strong>${escapeHtml(name)}</strong>`
    + (role ? `<span class="cr-sim-role">${escapeHtml(role)}</span>` : '')
    + `<span class="cr-sim-bio">${escapeHtml(bioLine)}</span>`
    + `<span class="cr-sim-author-links">${en ? 'Website · LinkedIn' : 'Web · LinkedIn'}</span>`
    + '</div></div>'
  )
}

function tldrInsertHtml(item, index, en) {
  const lines = String(item?.result || '').split('\n').map((l) => l.trim()).filter(Boolean)
  const title = lines.find((l) => /^(In short|En breve)$/i.test(l)) || (en ? 'In short' : 'En breve')
  const body = lines.find((l) => !/^(CreceRank|In short|En breve)/i.test(l))
    || (en ? 'Two or three concrete sentences from this article.' : 'Dos o tres frases concretas de este artículo.')
  return (
    `<div class="cr-sim-ins cr-sim-tldr">`
    + insertBadge(index)
    + `<p class="cr-sim-k">${escapeHtml(title)}</p>`
    + `<p>${escapeHtml(stripEmDashes(body).slice(0, 420))}</p>`
    + '</div>'
  )
}

function tocInsertHtml(item, index, en) {
  const title = en ? 'In this article' : 'En este artículo'
  return (
    `<nav class="cr-sim-ins cr-sim-toc">`
    + insertBadge(index)
    + `<p class="cr-sim-k">${title}</p>`
    + '<ol>'
    + `<li>${en ? 'First section (real H2)' : 'Primera sección (H2 real)'}</li>`
    + `<li>${en ? 'Second section (real H2)' : 'Segunda sección (H2 real)'}</li>`
    + `<li>${en ? 'Third section (real H2)' : 'Tercera sección (H2 real)'}</li>`
    + '</ol></nav>'
  )
}

function faqInsertHtml(item, index, en) {
  const lines = String(item?.result || '').split('\n').map((l) => l.trim()).filter(Boolean)
  const body = lines.find((l) => !/^(CreceRank|Frequently|Preguntas)/i.test(l))
    || (en ? 'Three short Q&As from this article’s topic.' : 'Tres preguntas y respuestas del tema del artículo.')
  return (
    `<section class="cr-sim-ins cr-sim-faq">`
    + insertBadge(index)
    + `<h2>${en ? 'Frequently asked questions' : 'Preguntas frecuentes'}</h2>`
    + `<p>${escapeHtml(stripEmDashes(body).slice(0, 360))}</p>`
    + '</section>'
  )
}

/** Preview HTML del artículo con los bloques ya insertados (cómo se vería de verdad). */
export function credibilityArticlePreviewHtml(items, marks) {
  const selected = (items || []).filter((item) => marks?.[item.id] === 'open')
  if (!selected.length) return ''
  const links = selected.flatMap((item) => item.links || [])
  const en = articleLangFromLinks(links) === 'en'
  const where = links.find((u) => String(u).startsWith('http')) || ''
  const ids = selected.map((item) => item.id)
  const idx = (id) => ids.indexOf(id) + 1

  let authorBlock = ''
  let tldrBlock = ''
  let tocBlock = ''
  let faqBlock = ''
  selected.forEach((item) => {
    const n = idx(item.id)
    if (item.id === 'blog_authors' || /autor|author/i.test(item.title || '')) {
      authorBlock = authorInsertHtml(item, n, en)
    } else if (item.id === 'blog_tldr' || /resumen|summary|in short/i.test(item.title || '')) {
      tldrBlock = tldrInsertHtml(item, n, en)
    } else if (item.id === 'blog_toc' || /índice|indice|table of contents/i.test(item.title || '')) {
      tocBlock = tocInsertHtml(item, n, en)
    } else if (item.id === 'blog_faq' || /pregunta|faq/i.test(item.title || '')) {
      faqBlock = faqInsertHtml(item, n, en)
    }
  })

  return (
    `<div class="cr-sim-article-frame">`
    + `<div class="cr-sim-article-chrome">`
    + `<span>${escapeHtml(where || (en ? 'How it would look on the blog' : 'Así se vería en el blog'))}</span>`
    + (where ? ` <a href="${escapeHtml(where)}" target="_blank" rel="noreferrer">${en ? 'Open live page' : 'Abrir blog en vivo'}</a>` : '')
    + `</div>`
    + `<article class="cr-sim-article-page cr-sim-article-mock">`
    + `<p class="cr-sim-article-lang">${en
      ? 'HTML preview · blocks inserted in the article · English'
      : 'Preview HTML · bloques insertados en el artículo · español'}</p>`
    + `<h1 class="cr-sim-mock-title">${en ? 'Example article title' : 'Título de ejemplo del artículo'}</h1>`
    + `<p class="cr-sim-mock-lede">${en
      ? 'Opening paragraph from the live post. New credibility blocks appear below as they would on the site.'
      : 'Párrafo de apertura del post en vivo. Los bloques de credibilidad aparecen abajo como quedarían en el sitio.'}</p>`
    + authorBlock
    + tldrBlock
    + tocBlock
    + `<div class="cr-sim-mock-body">`
    + `<h2>${en ? 'First section' : 'Primera sección'}</h2>`
    + `<p>${en
      ? 'Body copy stays from the client article. CreceRank only adds the selected blocks above and below.'
      : 'El cuerpo del artículo sigue siendo el del cliente. CreceRank solo agrega los bloques que elegiste.'}</p>`
    + `<h2>${en ? 'Second section' : 'Segunda sección'}</h2>`
    + `<p>${en ? 'More of the original post…' : 'Más del post original…'}</p>`
    + `</div>`
    + faqBlock
    + `<p class="cr-sim-pipeline">${en
      ? 'Pattern for the whole blog. Copy: Content model → humanizer (no em dashes) → second LLM pass → GEO check.'
      : 'Patrón para todo el blog. Copy: modelo de Contenido → humanizer (sin —) → segundo pase LLM → checklist GEO.'}</p>`
    + `</article></div>`
  )
}

export function reviewWork(items, marks, { auditMode = false } = {}) {
  const missing = (items || []).filter((item) => marks?.[item.id] === 'open')
  if (!missing.length) return 'No seleccionaste ningún ítem. No hay un cambio para ejecutar.'
  return missing.map((item) => {
    const preview = String(item.result || pasteFor(item)).trim()
    if (auditMode) {
      const sev = item.severity === 'critical' ? 'Crítico' : item.severity === 'high' ? 'Alto' : item.severity === 'low' ? 'Bajo' : 'Medio'
      return [`[${sev}] ${item.title}`, preview].join('\n')
    }
    return [
      item.title,
      preview,
      '',
      'Así se vería en el artículo (vista previa):',
      preview.replace(/^CreceRank propone[^\n]*:\n\n/i, ''),
    ].join('\n')
  }).join('\n\n———\n\n')
}

export function auditScoreboardHtml(audit) {
  if (!audit?.scores) return ''
  const rows = [
    ['Citabilidad', audit.scores.citability],
    ['Marca', audit.scores.brand],
    ['E-E-A-T', audit.scores.eeat],
    ['Técnico', audit.scores.technical],
    ['Schema', audit.scores.schema],
    ['Plataforma', audit.scores.platform],
  ]
  const extra = []
  if (audit.visibility_pct != null) extra.push(`Visibilidad IA ${escapeHtml(audit.visibility_pct)}%`)
  if (audit.gsc_impressions != null) extra.push(`Imp. GSC ${escapeHtml(audit.gsc_impressions)}`)
  return (
    `<div class="cr-sim-audit-board">`
    + `<p class="cr-sim-audit-overall"><strong>GEO ${escapeHtml(audit.overall)}/100</strong> · ${escapeHtml(audit.rating || '')}</p>`
    + (audit.summary ? `<p class="cr-sim-audit-summary">${escapeHtml(audit.summary)}</p>` : '')
    + (extra.length ? `<p class="cr-sim-audit-summary">${extra.join(' · ')}</p>` : '')
    + `<ul class="cr-sim-audit-scores">`
    + rows.map(([label, value]) => (
      `<li><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></li>`
    )).join('')
    + `</ul></div>`
  )
}

export function reviewPreviewHtml(items, marks) {
  const missing = (items || []).filter((item) => marks?.[item.id] === 'open')
  if (!missing.length) return ''
  return missing.map((item) => {
    const html = item.previewHtml || credibilityPreviewHtml(item)
    return (
      `<article class="cr-sim-preview-card">`
      + `<h4>${escapeHtml(item.title)}</h4>`
      + `<p class="cr-sim-preview-lead">${escapeHtml(String(item.result || pasteFor(item)).split('\n')[0] || '')}</p>`
      + html
      + `</article>`
    )
  }).join('')
}

export function buildSimulacion(snap) {
  const name = String(snap?.name || 'tu marca').trim() || 'tu marca'
  const host = String(snap?.host || 'tu sitio').trim() || 'tu sitio'
  const country = String(snap?.country || '').trim()
  const brandId = String(snap?.brand_id || '').trim()
  const techSource = Array.isArray(snap?.technical_review) && snap.technical_review.length
    ? snap.technical_review
    : snap?.technical
  const jobs = []

  // Etapa 0: auditoría GEO completa → luego técnico → mediciones →
  // credibilidad → comentar → content gaps / datos / redes → directorios.
  jobs.push(auditJob(snap, name))

  const technical = reviewItems(techSource)
  if (technical.length) {
    jobs.push({
      id: 'tecnico',
      kind: 'Base técnica',
      title: 'SEO técnico',
      review: true,
      items: technical,
      task: 'Preparar el cambio solo en los ítems que selecciones.',
      apply: `Se editaría ${host} en los puntos que seleccionaste.`,
    })
  }

  const measurements = Array.isArray(snap?.measurements) ? snap.measurements : []
  const measureLines = measurements.length
    ? measurements.map((row) => {
      const ok = row?.ok ? 'Listo' : 'Falta'
      return `${ok}: ${row?.title || row?.label || row?.id || 'Medición'}${row?.detail ? ` — ${row.detail}` : ''}`
    })
    : [
      snap?.ga4_connected ? 'Listo: visitas del sitio conectadas a CreceRank.' : 'Falta: conectar las visitas del sitio a CreceRank.',
      snap?.gsc_connected ? 'Listo: sitio registrado en el buscador de Google.' : 'Falta: registrar el sitio en el buscador de Google.',
      'Falta: registrar el sitio en el buscador de Microsoft (ChatGPT se apoya ahí).',
      'Falta: marcar las acciones importantes del sitio (pedido, contacto o compra).',
    ]
  jobs.push({
    id: 'mediciones',
    kind: 'Mediciones',
    title: 'Mediciones',
    fixed: true,
    body: measureLines.join(' '),
  })

  const credibility = reviewItems(snap?.credibility)
  if (credibility.length) {
    jobs.push({
      id: 'credibilidad',
      kind: 'Credibilidad IA',
      title: 'Credibilidad',
      review: true,
      items: credibility,
      task: 'Armar vista previa y el mail de prueba con los ítems que selecciones.',
      apply: 'Se aplicarían en el sitio los cambios de credibilidad que el cliente aprobó.',
    })
  }

  const ugc = ugcOptions(snap?.ugc, name)
  if (ugc.length) {
    jobs.push({
      id: 'comentar',
      kind: 'Dónde comentar',
      title: 'Selecciona dónde comentar',
      choose: true,
      multi: true,
      options: ugc,
    })
  }

  const ownData = ownDataOptions(snap?.own_data, name, host)
  if (ownData.length) {
    jobs.push({
      id: 'datos',
      kind: 'Content gaps · datos propios',
      title: 'Selecciona ángulos con datos de la marca',
      choose: true,
      multi: true,
      options: ownData,
    })
  }

  jobs.push({
    id: 'articulo',
    kind: 'Content gaps · artículo',
    title: 'Elige el artículo',
    choose: true,
    options: articleOptions(snap, name, host),
  })

  const social = socialContentOptions(snap?.social_content, name)
  if (social.length) {
    jobs.push({
      id: 'redes',
      kind: 'Content gaps · redes',
      title: 'Selecciona textos para redes',
      choose: true,
      multi: true,
      options: social,
    })
  }

  jobs.push({
    id: 'video',
    kind: 'Content gaps · video',
    title: 'Selecciona guiones de video',
    choose: true,
    multi: true,
    options: videoOptions(name, country),
  })

  jobs.push({
    id: 'offsite',
    kind: 'Off-site · canales nuevos',
    title: 'Elige qué publica el piloto fuera del sitio',
    choose: true,
    multi: true,
    informOnly: true,
    options: offsiteOptions(snap, name, host),
    task: `Publicar fuera de ${host} en canales nuevos del piloto.`,
    apply: `${name} no tiene que hacer nada. Solo ve el accionable en CreceRank.`,
  })

  const listados = listadoOptions(snap?.listados, name)
  const listingsOpen = Array.isArray(snap?.listings)
    ? snap.listings.filter((row) => !row?.ok && (row?.title || row?.name || row?.label))
    : []
  const listingOpts = listingsOpen.length
    ? listingsOpen.map((row, index) => ({
      id: `dir-${index}`,
      label: String(row.title || row.name || row.label),
      hint: String(row.detail || row.why || 'Directorio faltante'),
      task: `Preparar el alta o la reclación en ${row.title || row.name || 'el directorio'}.`,
      work: [
        String(row.detail || row.why || 'Falta presencia en este directorio.'),
        row.url ? String(row.url) : '',
        'Esta prueba no completa el alta.',
      ].filter(Boolean).join('\n'),
      apply: 'Se completaría el alta o la reclamación del directorio.',
    }))
    : []
  jobs.push({
    id: 'listados',
    kind: 'Directorios y listados',
    title: listados.length || listingOpts.length ? 'Elige uno o varios' : 'Directorios',
    choose: listados.length > 0 || listingOpts.length > 0,
    multi: true,
    options: [...listados, ...listingOpts],
    empty: (listados.length || listingOpts.length)
      ? ''
      : 'No quedaron listados ni directorios pendientes en esta ronda.',
    task: `Armar mails o altas para incluir a ${name}.`,
    apply: `Se pedirían inclusiones o altas en los elegidos. Esta prueba no envía ni publica.`,
  })

  const mention = mentionForHost(host)
  if (mention) {
    jobs.push({
      id: 'mencion',
      kind: 'Fuera del sitio',
      title: `Mención en ${mention.siteName}`,
      mention: true,
      mentionData: mention,
    })
  }

  return { name, host, country, brandId, jobs }
}

export function pickedOption(job, choiceId) {
  if (job?.multi) return null
  return (job?.options || []).find((option) => option.id === choiceId) || null
}

export function pickedOptions(job, choiceIds) {
  const ids = Array.isArray(choiceIds) ? choiceIds : []
  return (job?.options || []).filter((option) => ids.includes(option.id))
}

export function selectedReviewItems(job, marks, ownerOnlyMarks = null) {
  return (job?.items || [])
    .filter((item) => marks?.[item.id] === 'open')
    .map((item) => (
      ownerOnlyMarks
        ? withOwnerOnlyFlag(item, Boolean(ownerOnlyMarks[item.id]))
        : item
    ))
}

export function nothingToRun(job, marks) {
  return Boolean(job?.review) && selectedReviewItems(job, marks).length === 0
}

export function selectedArePublished(job, marks) {
  const items = selectedReviewItems(job, marks)
  return items.length > 0 && items.every((item) => item.published && item.reviewUrl)
}

export function taskLine(job, picked, marks, multiPicked) {
  if (nothingToRun(job, marks)) return 'No hay nada que ejecutar.'
  if (job?.review) {
    const n = selectedReviewItems(job, marks).length
    return n === 1
      ? 'Armar el cambio seleccionado y el mail de prueba.'
      : `Armar los ${n} cambios seleccionados y el mail de prueba.`
  }
  if (job?.multi && multiPicked?.length) {
    const n = multiPicked.length
    if (job.id === 'listados') {
      return `Armar mails para ${n} listado${n === 1 ? '' : 's'}.`
    }
    return n === 1
      ? (multiPicked[0].task || 'Ejecutar el ítem seleccionado.')
      : `Ejecutar los ${n} ítems seleccionados.`
  }
  if (picked?.task) return picked.task
  return job?.task || 'Hacer lo que elegiste.'
}

export function workBody(job, picked, marks, outreachText, multiPicked) {
  if (job?.review) return reviewWork(job.items, marks, { auditMode: job.id === 'auditoria' })
  if (job?.multi && outreachText) return outreachText
  if (job?.multi && multiPicked?.length) {
    return multiPicked.map((row) => String(row.work || row.label || '').trim()).filter(Boolean).join('\n\n———\n\n')
  }
  return picked?.work || ''
}

export function applyLine(job, picked) {
  return picked?.apply || job?.apply || 'Se aplicaría donde corresponde.'
}

function priorityLabel(severity) {
  if (severity === 'critical') return 'Urgente'
  if (severity === 'high') return 'Alta'
  if (severity === 'low') return 'Baja'
  return 'Media'
}

function plainAuditFinding(item) {
  return String(item?.result || item?.summary || pasteFor(item) || '')
    .replace(/^CreceRank propone[^\n]*:\n\n/i, '')
    .replace(OWNER_ONLY_NOTE, '')
    .replace(/\b(llms\.txt|JSON-LD|FAQPage|SoftwareApplication|TouristTrip|TTFB|HSTS|nosnippet|schema|crawler|respuesta-first)\b/gi, '')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

function publishedFinding(host, item, brandName) {
  const keys = []
  const fromHost = hostKey(host)
  if (fromHost && GEO_AUDIT_DEMOS[fromHost]) keys.push(fromHost)
  const name = String(brandName || '').toLowerCase()
  if (name.includes('crm-demo') && !keys.includes('crm-demo.com')) keys.push('crm-demo.com')
  const id = String(item?.id || '')
  const title = String(item?.title || '').trim().toLowerCase()
  for (const key of keys) {
    const found = (GEO_AUDIT_DEMOS[key]?.findings || []).find((row) => (
      row.published
      && row.reviewUrl
      && (row.id === id || String(row.title || '').trim().toLowerCase() === title)
    ))
    if (found) return found
  }
  return null
}

/** Puntos del mail “ya publicado” a partir de las acciones marcadas hechas en Control. */
export function controlAppliedMail(name, host, items) {
  const points = (items || [])
    .filter((item) => item?.choice === 'piloto' && item?.admin_action === 'done')
    .map((item) => {
      const review = publishedFinding(host, item, name)
      const stored = Array.isArray(item.links) ? item.links.find((url) => String(url).startsWith('http')) : ''
      return {
        id: item.id,
        title: String(review?.title || item.title || '').trim(),
        how: String(review?.reviewHow || item.result || '').trim(),
        url: String(review?.reviewUrl || stored || ''),
      }
    })
    .filter((point) => point.title)
  if (!points.length) return null
  const brand = String(name || 'tu marca').trim() || 'tu marca'
  return {
    subject: `Ya publicamos las mejoras en el sitio de ${brand}`,
    points,
  }
}

function appliedMailBlocks(items) {
  return items.map((item, index) => {
    const how = String(item.reviewHow || item.result || '').trim()
    const url = String(item.reviewUrl || '')
    return (
      `<div class="cr-sim-mail-block">`
      + `<p class="cr-sim-mail-block-title">${index + 1}. ${escapeHtml(item.title)}</p>`
      + `<p>${escapeHtml(how)}</p>`
      + (url ? `<p><a href="${escapeHtml(url)}">Para revisarlo: ${escapeHtml(url)}</a></p>` : '')
      + `</div>`
    )
  }).join('')
}

function appliedMailText(name, items) {
  const bullets = items.map((item, index) => {
    const how = String(item.reviewHow || item.result || '').trim()
    const url = String(item.reviewUrl || '')
    return `${index + 1}. ${item.title}\n${how}${url ? `\nPara revisarlo: ${url}` : ''}`
  }).join('\n\n')
  return [
    `Para: el cliente de ${name}`,
    `Asunto: Ya publicamos las mejoras en el sitio de ${name}`,
    '',
    'Hola, soy el piloto automático.',
    '',
    `Ya quedaron publicadas en el sitio de ${name} las mejoras que aprobaste. Puedes revisarlas ahora, sin iniciar sesión. Lo que no está en esta lista no cambió, incluida la página de inicio.`,
    '',
    'Ya está en el sitio:',
    '',
    bullets,
    '',
    'Si quieres un cambio, responde este correo.',
  ].join('\n')
}

/** Preview HTML del mail de auditoría (estilo tarjeta CreceRank, sin shell completo). */
export function auditClientMailPreviewHtml(name, job, marks, ownerOnlyMarks = null) {
  const missing = selectedReviewItems(job, marks, ownerOnlyMarks)
  if (!missing.length) return ''
  if (selectedArePublished(job, marks)) {
    return (
      `<div class="cr-sim-mail-card">`
      + `<p class="cr-sim-mail-kicker">Piloto automático · ya publicado</p>`
      + `<h3>Hola, soy el piloto automático</h3>`
      + `<p>Ya quedaron publicadas en el sitio de <strong>${escapeHtml(name)}</strong> las mejoras que aprobaste. `
      + `Puedes revisarlas ahora, sin iniciar sesión. Lo que no está en esta lista no cambió, incluida la página de inicio.</p>`
      + `<p class="cr-sim-mail-section">Ya está en el sitio</p>`
      + appliedMailBlocks(missing)
      + `<p>Si quieres un cambio, responde este correo.</p>`
      + `</div>`
    )
  }
  const audit = job?.audit || {}
  const overall = audit.overall != null ? `${audit.overall}/100` : ''
  const summary = String(audit.summary || '').trim()
  const ordered = [...missing].sort((a, b) => Number(isOwnerOnly(a)) - Number(isOwnerOnly(b)))
  const hasOwnerOnly = ordered.some((item) => isOwnerOnly(item))
  const blocks = ordered.map((item, index) => {
    const body = escapeHtml(plainAuditFinding(item))
    const pri = priorityLabel(item.severity)
    const ownerOnly = isOwnerOnly(item)
    const ownerBadge = ownerOnly
      ? '<span class="cr-sim-sev" style="background:#ffedd5;color:#9a3412">Lo haces tú</span> '
      : '<span class="cr-sim-sev" style="background:#d1fae5;color:#065f46">Las hace el piloto automático</span> '
    const ownerNote = ownerOnly
      ? `<p style="margin:10px 0 0;padding:10px 12px;border-radius:10px;background:#fff7ed;border:1px solid #fdba74;font-size:13px;line-height:1.45;color:#9a3412"><strong>Lo haces tú.</strong> ${escapeHtml(OWNER_ONLY_NOTE)}</p>`
      : ''
    return (
      `<div class="cr-sim-mail-block"${ownerOnly ? ' style="border-color:#fdba74"' : ''}>`
      + `<p class="cr-sim-mail-block-title"><span class="cr-sim-sev cr-sim-sev-${escapeHtml(item.severity || 'medium')}">${escapeHtml(pri)}</span> ${ownerBadge}${index + 1}. ${escapeHtml(item.title)}</p>`
      + `<p>${body}</p>`
      + ownerNote
      + `</div>`
    )
  }).join('')
  const ownerCta = hasOwnerOnly
    ? ' Las marcadas como “lo haces tú” el piloto automático no puede aplicarlas: las tienes que hacer tú en el sitio.'
    : ''
  return (
    `<div class="cr-sim-mail-card">`
    + `<p class="cr-sim-mail-kicker">Piloto automático · primer correo</p>`
    + `<h3>Hola, soy el piloto automático</h3>`
    + `<p>Este es mi primer correo para que empieces a ver resultados en tu visibilidad en IA (`
    + `<strong>${escapeHtml(name)}</strong>). Hicimos una auditoría de tu sitio`
    + (overall ? ` (hoy estás en <strong>${escapeHtml(overall)}</strong>)` : '')
    + ` y vimos varias mejoras claras.</p>`
    + (summary ? `<p>${escapeHtml(summary)}</p>` : '')
    + `<p>En las próximas semanas vas a recibir correos que necesitan tu aprobación antes de aplicar nada. Este es el primero: la prioridad que te recomendamos para mejorar la credibilidad y autoridad de tu sitio.</p>`
    + `<p class="cr-sim-mail-section">Prioridad recomendada</p>`
    + blocks
    + `<p>Abre CreceRank para elegir, acción por acción, cuáles hace el piloto automático y cuáles prefieres hacer tú.${ownerCta} No se aplica nada solo por abrir el enlace: primero eliges, y después el equipo de CreceRank aplica lo del piloto.</p>`
    + `<p class="cr-sim-mail-cta-fake">Elegir en CreceRank</p>`
    + `<p class="cr-sim-mail-foot">Quedo esperando tu elección.</p>`
    + `</div>`
  )
}

export function clientMail(name, job, picked, marks, multiPicked, ownerOnlyMarks = null) {
  if (job?.id === 'auditoria' && job?.review && selectedArePublished(job, marks)) {
    return appliedMailText(name, selectedReviewItems(job, marks, ownerOnlyMarks))
  }
  if (job?.id === 'auditoria' && job?.review && !nothingToRun(job, marks)) {
    const missing = [...selectedReviewItems(job, marks, ownerOnlyMarks)]
      .sort((a, b) => Number(isOwnerOnly(a)) - Number(isOwnerOnly(b)))
    const overall = job.audit?.overall != null ? `${job.audit.overall}/100` : ''
    const bullets = missing.map((item, index) => {
      const pri = priorityLabel(item.severity)
      const who = isOwnerOnly(item) ? 'Lo haces tú' : 'Las hace el piloto automático'
      return `${index + 1}. [${pri}] ${who}. ${item.title}\n${plainAuditFinding(item)}`
    }).join('\n\n')
    return [
      `Para: el cliente de ${name}`,
      'Asunto: Tu piloto automático: primera prioridad para mejorar tu sitio',
      '',
      'Hola, soy el piloto automático.',
      '',
      `Este es mi primer correo para que empieces a ver resultados en tu visibilidad en IA (${name}).`
      + ` Hicimos una auditoría de tu sitio`
      + (overall ? ` (hoy estás en ${overall})` : '')
      + ' y vimos varias mejoras claras.',
      job.audit?.summary ? String(job.audit.summary).trim() : '',
      '',
      'En las próximas semanas vas a recibir correos que necesitan tu aprobación antes de aplicar nada. Este es el primero: la prioridad que te recomendamos para mejorar la credibilidad y autoridad de tu sitio.',
      '',
      'Prioridad recomendada:',
      '',
      bullets,
      '',
      `Abre CreceRank para elegir, acción por acción, cuáles hace el piloto automático y cuáles prefieres hacer tú.${
        missing.some((item) => isOwnerOnly(item))
          ? ' Las marcadas como “lo haces tú” el piloto no puede aplicarlas.'
          : ''
      } No se aplica nada solo por abrir el enlace.`,
      '',
      'Quedo esperando tu elección.',
    ].filter((line) => line !== undefined && line !== null).join('\n')
  }
  if (job?.review && !nothingToRun(job, marks)) {
    const missing = selectedReviewItems(job, marks)
    const where = missing.flatMap((item) => item.links || []).find((url) => String(url).startsWith('http')) || ''
    const topic = job?.id === 'credibilidad'
      ? 'mejoras de credibilidad en tu contenido'
      : 'mejoras técnicas en tu sitio'
    const bullets = missing.map((item, index) => {
      const preview = String(item.result || pasteFor(item))
        .replace(/^CreceRank propone[^\n]*:\n\n/i, '')
        .trim()
      return `${index + 1}. ${item.title}\n${preview}`
    }).join('\n\n')
    return [
      `Para: el cliente de ${name}`,
      `Asunto: Para aprobar: ${topic}`,
      '',
      `Hola.`,
      '',
      `En CreceRank preparamos cambios en ${name} para que ChatGPT y otras IA entiendan y citen mejor tu contenido.`,
      where ? `Página de ejemplo: ${where}` : '',
      '',
      'Esto es lo que proponemos:',
      '',
      bullets,
      '',
      missing.some((item) => item.id === 'blog_authors' || /autor|author/i.test(item.title || ''))
        ? 'Si falta la foto del autor, mándanos una (cuadrada, cara visible) o un link a LinkedIn/web donde esté.'
        : null,
      '',
      'Abre CreceRank para elegir cuáles hace el piloto y cuáles haces tú. No se aplica nada solo por abrir el enlace.',
      '',
      'En esta prueba el mail no se envía de verdad: es un envío de prueba para que lo revises.',
    ].filter((line) => line !== undefined && line !== null).join('\n')
  }
  if (job?.informOnly && job?.multi && multiPicked?.length) {
    const detail = multiPicked.map((row, index) => `${index + 1}. ${row.label}\n${row.task || ''}`).join('\n\n')
    return [
      `Para: el cliente de ${name}`,
      'Asunto: El piloto publicó fuera de tu sitio. No tienes que hacer nada.',
      '',
      'Hola.',
      '',
      `El piloto automático dejó estas piezas fuera de tu sitio para que las IA tengan más lugares donde encontrar a ${name}.`,
      'No tienes que aprobarlas ni publicarlas. El detalle está en CreceRank.',
      '',
      detail,
      '',
      'En esta prueba el mail no se envía de verdad: es para que veas cómo se lo contamos.',
    ].join('\n')
  }
  if (job?.multi && multiPicked?.length) {
    const labels = multiPicked.map((row) => row.label).filter(Boolean)
    const what = labels.length === 1 ? labels[0] : `${labels.length} ítems de ${job.kind || job.title}`
    const detail = multiPicked.map((row, index) => `${index + 1}. ${row.label}${row.task ? `\n${row.task}` : ''}`).join('\n\n')
    return [
      `Para: el cliente de ${name}`,
      `Asunto: Para aprobar: ${what}`,
      '',
      `Hola. En CreceRank dejamos listo esto para ${name}:`,
      '',
      detail,
      '',
      'Si lo apruebas, lo aplicamos. Si quieres un cambio, respondes este mail.',
      '',
      'En esta prueba el mail no se envía de verdad: es un envío de prueba para que lo revises.',
    ].join('\n')
  }
  const what = picked?.label || job?.title || 'esta semana'
  const detail = nothingToRun(job, marks)
    ? 'No hay un cambio para aprobar.'
    : taskLine(job, picked, marks, multiPicked)
  return [
    `Para: el cliente de ${name}`,
    `Asunto: Para aprobar: ${what}`,
    '',
    `Hola. En CreceRank dejamos listo esto para ${name}: ${what}.`,
    detail,
    'Si lo apruebas, lo aplicamos. Si quieres un cambio, respondes este mail.',
    '',
    'En esta prueba el mail no se envía de verdad: es un envío de prueba para que lo revises.',
  ].join('\n')
}

export function phaseNote(phase, host, job, picked, marks) {
  if (job?.mention) {
    return 'El artículo ya está publicado. Abajo está el correo completo. “Enviar mail de prueba” llega a ti. “Enviar al cliente” avisa al dueño y deja la mención en Accionables GEO, pestaña Piloto automático.'
  }
  if (nothingToRun(job, marks) && phase >= 1) {
    return 'No seleccionaste ningún ítem. No se ejecuta nada y no sale un mail al cliente.'
  }
  if (phase <= 0) {
    if (job?.id === 'auditoria') {
      return 'Etapa 0: revisa el score GEO y selecciona los hallazgos a priorizar esta semana. El resto del piloto se arma a partir de esta auditoría.'
    }
    if (job?.review) {
      return 'Selecciona los ítems y aprueba: CreceRank ejecuta al tiro (sin paso de confirmar). El contenido se genera en el idioma del artículo.'
    }
    if (job?.id === 'datos') return 'Selecciona uno o varios ángulos que necesitan cifras de la marca. CreceRank pide esos datos al cliente.'
    if (job?.id === 'comentar') return 'Selecciona uno o varios hilos o posts donde ya citan a la marca. CreceRank arma el comentario.'
    if (job?.id === 'redes') return 'Selecciona uno o varios textos para redes. CreceRank los deja listos para el cliente.'
    if (job?.id === 'articulo') return 'Elige el artículo. Van ordenados por tipo de contenido: mediciones propias primero, rankings al final.'
    if (job?.id === 'video') return 'Selecciona uno o varios guiones. CreceRank los deja listos para grabar.'
    if (job?.id === 'offsite') return 'Elige las piezas off-site. Salen en canales nuevos: un sitio del rubro, un canal nuevo de YouTube, el LinkedIn de un redactor y una cuenta nueva en Reddit. El cliente no aprueba: solo ve el accionable.'
    if (job?.multi) return 'Selecciona uno o varios ítems. Al ejecutar, CreceRank arma el mail o el entregable.'
    return 'CreceRank propone. Selecciona lo que quieres ejecutar.'
  }
  if (phase === 1) {
    if (job?.id === 'auditoria') {
      return 'Plan priorizado a partir de la auditoría. Revisa el informe antes del mail de prueba al cliente.'
    }
    if (job?.review) {
      return 'Así quedaría el artículo con los bloques insertados. Revisa la vista HTML antes del mail de prueba.'
    }
    if (job?.id === 'offsite') {
      return 'Borrador de lo que el piloto publicaría en canales nuevos. El cliente no interviene.'
    }
    return 'CreceRank hizo lo aprobado. Revísalo antes de armar el mail de prueba.'
  }
  if (phase === 2) {
    if (job?.id === 'auditoria' && selectedArePublished(job, marks)) {
      return 'Mail de lo ya publicado. Cada punto trae el enlace para revisarlo en el sitio. “Enviar mail de prueba” llega a ti; “Enviar al cliente” al dueño.'
    }
    if (job?.id === 'auditoria') {
      return 'Mail con estilo CreceRank. El CTA lleva a la página de aprobación (sin elegir en el correo). “Enviar mail de prueba” llega a ti; “Enviar al cliente” al dueño.'
    }
    if (job?.review) {
      return 'Mail con estilo CreceRank. Tras enviarlo, simulas la página donde el cliente elige piloto vs yo.'
    }
    if (job?.id === 'offsite') {
      return 'Mail informativo: le cuenta al cliente lo que el piloto publicó fuera del sitio. No pide aprobación.'
    }
    return 'Mail con estilo CreceRank. “Enviar mail de prueba” lo manda por Resend a tu correo de operador.'
  }
  if (phase === 3) {
    return 'Vista cliente en CreceRank: elige por acción si lo hace el piloto automático o lo hace él. Confirmar no aplica nada al instante.'
  }
  if (phase >= 4) {
    return 'Elección guardada. El piloto programa lo suyo; lo marcado para el cliente queda en su lista.'
  }
  return `Mail de prueba listo. ${applyLine(job, picked)} ${host} no cambió todavía.`
}

import { localizeActionableText } from './geoActionableI18n.js'

const CHECK_TITLES_ES = {
  site_speed: 'Mejorar velocidad del sitio',
  robots_txt: 'Configurar robots.txt',
  sitemap_xml: 'Publicar mapa del sitio (sitemap XML)',
  llms_txt: 'Publicar archivo llms.txt',
  schema_markup: 'Agregar schema markup (JSON-LD)',
  faq_schema: 'Agregar FAQs estructuradas (FAQPage)',
  ga4: 'Medir las visitas del sitio',
  gsc: 'Registrar el sitio en el buscador de Google',
  bing_webmaster: 'Registrar el sitio en el buscador de Microsoft',
  vendor_directory_listings: 'Aparecer en directorios del sector',
  linkedin_brand_serp: 'Mejorar presencia de marca en LinkedIn',
  youtube_brand_serp: 'Mejorar visibilidad en YouTube',
  youtube_channel: 'Vincular o optimizar canal de YouTube',
  youtube_fresh: 'Publicar contenido reciente en YouTube',
  clutch_brand_serp: 'Completar perfil en Clutch',
  g2_brand_serp: 'Completar perfil en G2',
  content_placeholder_stats: 'Agregar datos creíbles en la home (E-E-A-T)',
  pricing_consistency: 'Unificar precios y límites entre la home y precios',
  homepage_proof: 'Poner nombre de cliente en los testimonios de la home',
  homepage_direct_answer: 'Decir en la home qué ofrece y para quién',
}

const CHECK_TITLES_EN = {
  site_speed: 'Improve site speed',
  robots_txt: 'Configure robots.txt',
  sitemap_xml: 'Publish XML sitemap',
  llms_txt: 'Publish llms.txt',
  schema_markup: 'Add schema markup (JSON-LD)',
  faq_schema: 'Add structured FAQs (FAQPage)',
  ga4: 'Measure site visits',
  gsc: 'Register the site with Google search',
  bing_webmaster: 'Register the site with Microsoft search',
  vendor_directory_listings: 'Get listed in industry directories',
  linkedin_brand_serp: 'Improve brand presence on LinkedIn',
  youtube_brand_serp: 'Improve YouTube visibility',
  youtube_channel: 'Link or optimize YouTube channel',
  youtube_fresh: 'Publish recent YouTube content',
  clutch_brand_serp: 'Complete Clutch profile',
  g2_brand_serp: 'Complete G2 profile',
  content_placeholder_stats: 'Add credible stats on homepage (E-E-A-T)',
  pricing_consistency: 'Make homepage and pricing page state the same numbers',
  homepage_proof: 'Name the customer on homepage testimonials',
  homepage_direct_answer: 'Say on the homepage what you sell and who it is for',
  backlink_wikipedia: 'Get a Wikipedia backlink',
  backlink_reddit: 'Get a Reddit backlink',
  reddit_brand_serp: 'Get brand mentions on Reddit',
  wikipedia_brand_serp: 'Improve Wikipedia presence',
  social_facebook_serp: 'Improve Facebook presence',
  social_instagram_serp: 'Improve Instagram presence',
  social_tiktok_serp: 'Improve TikTok presence',
  social_x_serp: 'Improve X / Twitter presence',
}

/** Títulos ES del backend → EN (playbook_title viene siempre en español). */
const PLAYBOOK_TITLE_ES_TO_EN = Object.fromEntries(
  Object.keys(CHECK_TITLES_ES).map((id) => [CHECK_TITLES_ES[id].toLowerCase(), CHECK_TITLES_EN[id]]),
)

const MONTH_COPY_EN = {
  1: { title: 'GEO foundations', focus: 'Technical base, first mentions, and initial content' },
  2: { title: 'Mentions and sources', focus: 'Reddit, directories, and outreach to cited sources' },
  3: { title: 'Recurring content', focus: 'YouTube, blog, schema, and citability' },
  4: { title: 'Off-page authority', focus: 'Directories, local press, Reddit participation' },
  5: { title: 'Measurement and optimization', focus: 'Analytics, prompts, competitors, re-analysis' },
  6: { title: 'Scale and maintenance', focus: 'Automation, new prompts, quarterly review' },
}

const MONTH_TITLE_ES_TO_EN = {
  'fundamentos geo': MONTH_COPY_EN[1].title,
  'menciones y fuentes': MONTH_COPY_EN[2].title,
  'contenido recurrente': MONTH_COPY_EN[3].title,
  'autoridad off-page': MONTH_COPY_EN[4].title,
  'medición y optimización': MONTH_COPY_EN[5].title,
  'escala y mantenimiento': MONTH_COPY_EN[6].title,
}

const MONTH_FOCUS_ES_TO_EN = {
  'base técnica, primeras menciones y contenido inicial': MONTH_COPY_EN[1].focus,
  'reddit, directorios y outreach a fuentes citadas': MONTH_COPY_EN[2].focus,
  'youtube, blog, schema y citabilidad': MONTH_COPY_EN[3].focus,
  'directorios, prensa local, participación en reddit': MONTH_COPY_EN[4].focus,
  'analytics, prompts, competidores, re-análisis': MONTH_COPY_EN[5].focus,
  'automatización, nuevos prompts, revisión trimestral': MONTH_COPY_EN[6].focus,
}

const FORTNIGHT_TITLE_EN = {
  m1_q1: 'Technical base and first mentions',
  m1_q2: 'Consolidate presence',
  m2_q1: 'Reddit and directories',
  m2_q2: 'Outreach and directories',
  m3_q1: 'Video and FAQ',
  m3_q2: 'UGC and citability',
  m4_q1: 'Directories and listicles',
  m4_q2: 'Press and partnerships',
  m5_q1: 'GA4, GSC, and prompts',
  m5_q2: 'Competitors and iteration',
  m6_q1: 'Scale content',
  m6_q2: 'Quarterly review',
}

const FORTNIGHT_TITLE_ES_TO_EN = {
  'base técnica y primeras menciones': FORTNIGHT_TITLE_EN.m1_q1,
  'consolidar presencia': FORTNIGHT_TITLE_EN.m1_q2,
  'reddit y directorios': FORTNIGHT_TITLE_EN.m2_q1,
  'outreach y directorios': FORTNIGHT_TITLE_EN.m2_q2,
  'video y faq': FORTNIGHT_TITLE_EN.m3_q1,
  'ugc y citabilidad': FORTNIGHT_TITLE_EN.m3_q2,
  'directorios y listicles': FORTNIGHT_TITLE_EN.m4_q1,
  'prensa y partnerships': FORTNIGHT_TITLE_EN.m4_q2,
  'ga4, gsc y prompts': FORTNIGHT_TITLE_EN.m5_q1,
  'competidores e iteración': FORTNIGHT_TITLE_EN.m5_q2,
  'escalar contenido': FORTNIGHT_TITLE_EN.m6_q1,
  'revisión trimestral': FORTNIGHT_TITLE_EN.m6_q2,
}

const CONTENT_TITLE_ES_TO_EN = {
  'participar en reddit': 'Participate on Reddit',
  'crear video en youtube': 'Create YouTube video',
  'publicar artículo en linkedin': 'Publish a LinkedIn article',
  'publicar en google business': 'Post on Google Business',
  'publicar carrusel en redes': 'Publish a social carousel',
  'contenido sugerido': 'Suggested content',
}

export function stripContentChannelSuffix(text) {
  let out = String(text || '').trim()
  if (!out) return ''
  out = out.replace(/\s*[—–-]\s*(youtube|reddit|social_media|linkedin|owned_blog)\s*\([^)]+\)\s*$/i, '')
  return out.trim()
}

export function sanitizePlaybookCopy(text) {
  let out = String(text || '').trim()
  if (!out) return ''
  const patterns = [
    /\s*(?:SERP|Búsqueda|Manual|Search):\s*site:[^\n]+/gi,
    /site:youtube\.com(?:\/watch)?(?:\s+"[^"]*")?(?:\s+after:\d{4}-\d{2}-\d{2})?/gi,
    /site:reddit\.com(?:\s+"[^"]*")?(?:\s+after:\d{4}-\d{2}-\d{2})?/gi,
    /site:[a-z0-9][a-z0-9.-]*(?:\/[^\s,"]*)?(?:\s+"[^"]*")?(?:\s+after:\d{4}-\d{2}-\d{2})?/gi,
    /\.com(?:\/watch)?(?:\s+"[^"]*")?/gi,
    /"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}"/gi,
    /Hilo Reddit verificado\s*\([^)]*\)\.?/gi,
    /Verified Reddit thread\s*\([^)]*\)\.?/gi,
    /Google SERP\s*\([^)]+\)/gi,
    /\(DataForSEO[^)]*\)/gi,
    /DataForSEO[^,\n.;]*/gi,
    /\bafter:\d{4}-\d{2}-\d{2}\b/gi,
    /\(google\s*serp\)/gi,
    /Reddit JSON[^,\n.;]*/gi,
    /serp\/google\/organic\/live\/advanced[^\n.]*/gi,
  ]
  for (const re of patterns) out = out.replace(re, ' ')
  out = out.replace(/\s{2,}/g, ' ').trim().replace(/^[·;,]+|[·;,]+$/g, '')
  if (/^(site:[^\s]+|after:\d{4}-\d{2}-\d{2})$/i.test(out)) return ''
  return out
}

function isYoutubeFormatLabel(text) {
  return /^(?:video nuevo|new youtube video)\s*:/i.test(String(text || '').trim())
}

function isYoutubeBaseTitle(text) {
  const s = String(text || '').trim().toLowerCase().replace(/:$/, '')
  return s === 'crear video en youtube' || s === 'create youtube video'
}

function normalizeYoutubeIdeaTitle(raw) {
  let s = String(raw || '').trim()
  s = s.replace(/^(título recomendado|recommended title):\s*/i, '')
  s = stripContentChannelSuffix(s)
  if (isYoutubeFormatLabel(s) || isYoutubeBaseTitle(s)) return ''
  const low = s.toLowerCase()
  for (const prefix of ['crear video en youtube:', 'create youtube video:']) {
    if (low.startsWith(prefix)) {
      s = s.slice(prefix.length).trim()
      break
    }
  }
  if (isYoutubeBaseTitle(s)) return ''
  return sanitizePlaybookCopy(s) || s
}

function translateSpanishPlaybookTitle(raw, isEn) {
  const cleaned = sanitizePlaybookCopy(raw) || String(raw || '').trim()
  if (!cleaned) return ''
  if (!isEn) return cleaned

  const mention = cleaned.match(/^conseguir menci[oó]n en\s+(.+)$/i)
  if (mention) return `Get mentioned on ${mention[1].trim()}`

  const listed = cleaned.match(/^ingresar en listado de\s+(.+)$/i)
  if (listed) return `Get listed on ${listed[1].trim()}`

  const byExact = PLAYBOOK_TITLE_ES_TO_EN[cleaned.toLowerCase()]
  if (byExact) return byExact

  const contentExact = CONTENT_TITLE_ES_TO_EN[cleaned.toLowerCase()]
  if (contentExact) return contentExact

  const yt = cleaned.match(/^crear video en youtube:\s*(.+)$/i)
  if (yt) return `Create YouTube video: ${yt[1].trim()}`

  return localizeActionableText(cleaned, true)
}

export function playbookMonthTitle(month, isEn = false) {
  const n = Number(month?.month) || 0
  const raw = String(month?.title || '')
  if (!isEn) return raw
  if (MONTH_COPY_EN[n]?.title) return MONTH_COPY_EN[n].title
  return MONTH_TITLE_ES_TO_EN[raw.toLowerCase()] || raw
}

export function playbookMonthFocus(month, isEn = false) {
  const n = Number(month?.month) || 0
  const raw = String(month?.focus || '')
  if (!isEn) return raw
  if (MONTH_COPY_EN[n]?.focus) return MONTH_COPY_EN[n].focus
  return MONTH_FOCUS_ES_TO_EN[raw.toLowerCase()] || raw
}

export function playbookFortnightTitle(fortnight, isEn = false) {
  const fid = String(fortnight?.fortnight_id || '').toLowerCase()
  const raw = String(fortnight?.title || '')
  if (!isEn) return raw
  if (FORTNIGHT_TITLE_EN[fid]) return FORTNIGHT_TITLE_EN[fid]
  return FORTNIGHT_TITLE_ES_TO_EN[raw.toLowerCase()] || raw
}

export function playbookCheckTitle(check, isEn = false) {
  const id = String(check?.id || '')
  if (isEn) {
    if (CHECK_TITLES_EN[id]) return CHECK_TITLES_EN[id]
    if (id.startsWith('src_geo_')) {
      const fromPlaybook = String(check?.playbook_title || '').trim()
      if (fromPlaybook) return translateSpanishPlaybookTitle(fromPlaybook, true)
      const raw = String(check?.title || '').trim()
      if (raw) {
        const m = raw.match(/^conseguir menci[oó]n en\s+(.+)$/i)
        if (m) return `Get mentioned on ${m[1].trim()}`
        return `Get mentioned on ${sanitizePlaybookCopy(raw) || raw}`
      }
      return 'Outreach to a cited source'
    }
    if (check?.playbook_title) return translateSpanishPlaybookTitle(check.playbook_title, true)
    return localizeActionableText(check?.title || id, true)
  }

  if (check?.playbook_title) return sanitizePlaybookCopy(check.playbook_title) || String(check.playbook_title)
  if (CHECK_TITLES_ES[id]) return CHECK_TITLES_ES[id]
  if (id.startsWith('src_geo_')) {
    const raw = String(check?.title || '').trim()
    if (raw) return `Conseguir mención en ${raw}`
    return 'Conseguir mención en fuente citada'
  }
  return String(check?.title || id)
}

export function playbookContentTitle(item, isEn = false) {
  const slot = String(item?.playbook_slot || item?.task_type || '').toLowerCase()
  const channel = String(item?.channel || '').toLowerCase()

  if (slot.startsWith('reddit') || channel === 'reddit') {
    return isEn ? 'Participate on Reddit' : 'Participar en Reddit'
  }
  if (channel === 'youtube' || slot === 'youtube') {
    const base = isEn ? 'Create YouTube video' : 'Crear video en YouTube'
    const safeTitle = normalizeYoutubeIdeaTitle(item?.title || item?.playbook_title || '')
    return safeTitle ? `${base}: ${safeTitle}` : base
  }
  if (slot === 'linkedin_article' || channel === 'linkedin') {
    return isEn ? 'Publish a LinkedIn article' : 'Publicar artículo en LinkedIn'
  }
  if (slot === 'gmb_post' || channel === 'gmb') {
    return isEn ? 'Post on Google Business' : 'Publicar en Google Business'
  }
  if (slot === 'social_carousel' || channel === 'social_media') {
    return isEn ? 'Publish a social carousel' : 'Publicar carrusel en redes'
  }

  if (item?.playbook_title) {
    return translateSpanishPlaybookTitle(
      stripContentChannelSuffix(item.playbook_title),
      isEn,
    )
  }

  const ideaTitle = String(item?.title || item?.format || '').trim()
  if (ideaTitle) return translateSpanishPlaybookTitle(ideaTitle, isEn)
  return isEn ? 'Suggested content' : 'Contenido sugerido'
}

export function fortnightDisplayIndex(fortnight) {
  if (fortnight?.index != null && fortnight.index !== '') return Number(fortnight.index)
  const m = String(fortnight?.fortnight_id || '').match(/_q(\d+)$/i)
  return m ? Number(m[1]) : 1
}

/** Índice global 1–12 (m1_q1 → 1, m1_q2 → 2, m2_q1 → 3, …). */
export function fortnightGlobalIndex(fortnight) {
  const fid = String(fortnight?.fortnight_id || '')
  const mm = fid.match(/^m(\d+)_q(\d+)$/i)
  if (mm) return (Number(mm[1]) - 1) * 2 + Number(mm[2])
  const month = Number(fortnight?.month) || 1
  const q = fortnightDisplayIndex(fortnight)
  return (month - 1) * 2 + q
}

export function fortnightWeekLabel(fortnight, isEn = false) {
  const gi = fortnightGlobalIndex(fortnight)
  const wStart = (gi - 1) * 2 + 1
  const wEnd = wStart + 1
  return isEn ? `Week ${wStart} and ${wEnd}` : `Semana ${wStart} y ${wEnd}`
}

export function fortnightEstimatedRange(fortnight, anchorDate, localeTag = 'es-AR') {
  if (!anchorDate) return ''
  const anchor = new Date(anchorDate)
  if (Number.isNaN(anchor.getTime())) return ''
  const gi = fortnightGlobalIndex(fortnight)
  const start = new Date(anchor)
  start.setDate(start.getDate() + (gi - 1) * 14)
  const end = new Date(start)
  end.setDate(end.getDate() + 13)
  const fmt = (d) => d.toLocaleDateString(localeTag, { day: 'numeric', month: 'short' })
  if (start.getFullYear() !== end.getFullYear()) {
    return `${fmt(start)} ${start.getFullYear()} – ${fmt(end)} ${end.getFullYear()}`
  }
  return `${fmt(start)} – ${fmt(end)} ${end.getFullYear()}`
}

export function playbookExtraTitle(extra, isEn = false) {
  if (extra?.title) return translateSpanishPlaybookTitle(extra.title, isEn)
  const key = extra?.source?.template_key || extra?.task_type
  if (key === 'linkedin_article') return isEn ? 'Publish a LinkedIn article' : 'Publicar artículo en LinkedIn'
  return String(key || '')
}

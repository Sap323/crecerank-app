/** Localización EN de títulos/resúmenes GEO (backend guarda texto en español). */

export const EN_TITLE_BY_ID = {
  site_speed: 'Site speed (Lighthouse performance)',
  backlink_wikipedia: 'Backlink from Wikipedia',
  backlink_reddit: 'Backlink from Reddit',
  vendor_directory_listings: 'Directory listings (Clutch, G2, DesignRush, Agency Spotter)',
  reddit_brand_serp: 'Brand mentions on Reddit',
  wikipedia_brand_serp: 'Brand on Wikipedia',
  linkedin_brand_serp: 'Brand on LinkedIn',
  youtube_channel: 'YouTube channel linked or visible on Google',
  youtube_fresh: 'YouTube with recent content',
  social_facebook_serp: 'Brand on Facebook',
  social_instagram_serp: 'Brand on Instagram',
  social_tiktok_serp: 'Brand on TikTok',
  social_x_serp: 'Brand on X / Twitter',
  ga4: 'Measure site visits',
  gsc: 'Register the site with Google search',
  bing_webmaster: 'Register the site with Microsoft search',
  h1_tag: 'Clear main title on the homepage',
  ga4_connected: 'Connect site visits to CreceRank',
  ai_crawlers_access: 'AI bots allowed (robots.txt)',
  robots_txt: 'robots.txt file',
  sitemap_xml: 'Sitemap (XML)',
  llms_txt: 'llms.txt file (or llm.txt)',
  schema_markup: 'Schema markup (JSON-LD)',
  content_placeholder_stats: 'E-E-A-T: credible figures on homepage (no empty templates)',
  pricing_consistency: 'Price and limits match on the homepage and pricing page',
  homepage_proof: 'Homepage testimonials name the customer',
  homepage_direct_answer: 'Homepage says what you sell and who it is for',
  faq_schema: 'Structured FAQs (FAQPage)',
}

/** Títulos ES → EN (por si el id no matchea o el título varía levemente). */
const TITLE_PHRASE_EN = [
  [/velocidad del sitio \(core web vitals \/ lighthouse\)/i, 'Site speed (Core Web Vitals / Lighthouse)'],
  [/velocidad del sitio \(lighthouse performance\)/i, 'Site speed (Lighthouse performance)'],
  [/backlink desde wikipedia/i, 'Backlink from Wikipedia'],
  [/backlink desde reddit/i, 'Backlink from Reddit'],
  [/listados en directorios \(clutch, g2, designrush, agency spotter\)/i, 'Directory listings (Clutch, G2, DesignRush, Agency Spotter)'],
  [/menciones de la marca en reddit \(google serp\)/i, 'Brand mentions on Reddit (Google SERP)'],
  [/marca en wikipedia \(google serp\)/i, 'Brand on Wikipedia (Google SERP)'],
  [/marca en linkedin \(google serp\)/i, 'Brand on LinkedIn (Google SERP)'],
  [/canal de youtube enlazado o visible en google/i, 'YouTube channel linked or visible on Google'],
  [/youtube con contenido reciente \(google serp\)/i, 'YouTube with recent content (Google SERP)'],
  [/marca en facebook \(google serp\)/i, 'Brand on Facebook (Google SERP)'],
  [/marca en instagram \(google serp\)/i, 'Brand on Instagram (Google SERP)'],
  [/marca en tiktok \(google serp\)/i, 'Brand on TikTok (Google SERP)'],
  [/marca en x \/ twitter \(google serp\)/i, 'Brand on X / Twitter (Google SERP)'],
  [/archivo robots\.txt/i, 'robots.txt file'],
  [/h1 de la home \(t[ií]tulo principal\)/i, 'Homepage H1 (main heading)'],
  [/bots de ia permitidos \(robots\.txt\)/i, 'AI bots allowed (robots.txt)'],
  [/mapa del sitio \(sitemap xml\)/i, 'Sitemap (XML)'],
  [/archivo llms\.txt \(o llm\.txt\)/i, 'llms.txt file (or llm.txt)'],
  [/e-e-a-t: cifras cre[ií]bles/i, 'E-E-A-T: credible figures on homepage (no empty templates)'],
  [/coherencia de precios entre la home/i, 'Price and limits match on the homepage and pricing page'],
  [/testimonios de la home con cliente/i, 'Homepage testimonials name the customer'],
  [/respuesta directa en la home/i, 'Homepage says what you sell and who it is for'],
  [/faqs estructuradas \(faqpage\)/i, 'Structured FAQs (FAQPage)'],
  [/^prensa \/ noticia:/i, 'Press / news:'],
  [/^listado o blog:/i, 'Listicle or blog:'],
  [/^art[ií]culo:/i, 'Article:'],
]

const BODY_PHRASE_EN = [
  [/^art[íi]culo relevante sobre /i, 'Relevant article about '],
  [/^listado de /i, 'Directory of '],
  [/^listado relevante de /i, 'Relevant directory of '],
  [/^no aparecen p[áa]ginas de /i, 'No pages from '],
  [/^no aparece /i, 'No '],
  [/ en los resultados para /gi, ' in results for '],
  [/sin credenciales dataforseo: no pudimos medir lighthouse\./gi, 'Without DataForSEO credentials we could not run Lighthouse.'],
  [/configur[aá] dataforseo_login y dataforseo_password\./gi, 'Set DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD.'],
  [/no se obtuvo puntuaci[oó]n de rendimiento \(timeout o error en lighthouse\)\./gi, 'No performance score was returned (Lighthouse timeout or error).'],
  [/puntuaci[oó]n performance ~/gi, 'Performance score ~'],
  [/objetivo recomendado geo: ≥70\. mejor[aá] lcp, cls y tbt\./gi, 'Recommended GEO target: ≥70. Improve LCP, CLS, and TBT.'],
  [/requiere dataforseo backlinks api\./gi, 'Requires DataForSEO Backlinks API.'],
  [/requiere dataforseo serp\./gi, 'Requires DataForSEO SERP.'],
  [/requiere dataforseo serp para buscar la marca en sitios de referencia\./gi, 'Requires DataForSEO SERP to search for the brand on reference sites.'],
  [/requiere dataforseo serp para evaluar v[ií]deos indexados con filtro de fecha\./gi, 'Requires DataForSEO SERP to evaluate indexed videos with a date filter.'],
  [/detectamos al menos un dominio referente de wikipedia\./gi, 'We detected at least one Wikipedia referring domain.'],
  [/no aparece wikipedia entre los principales dominios referentes\./gi, 'Wikipedia is not present among top referring domains.'],
  [/analizados hasta (\d+) dominios referentes\./gi, 'Analyzed up to $1 referring domains.'],
  [/hay enlaces desde reddit\.com hacia tu sitio\./gi, 'There are links from reddit.com to your site.'],
  [/no aparece reddit\.com entre dominios referentes destacados\./gi, 'reddit.com is not present among top referring domains.'],
  [/consultas manuales:/gi, 'Manual queries:'],
  [/resultados org[áa]nicos con la marca: (\d+) en total/gi, 'Organic results with the brand: $1 in total'],
  [/no aparecen resultados org[áa]nicos claros para la marca en clutch, g2, designrush ni agency spotter \(b[uú]squedas site: acotadas\)\./gi, 'No clear organic results for the brand on Clutch, G2, DesignRush, or Agency Spotter (scoped site: searches).'],
  [/estas p[áa]ginas suelen citarse en respuestas b2b y comparadores; sum[aá] perfil verificado y casos de uso\./gi, 'These pages are often cited in B2B answers and comparison sites; add a verified profile and case studies.'],
  [/encontramos (\d+) resultado\(s\) org[áa]nicos? para la b[uú]squeda acotada a reddit\./gi, 'We found $1 organic result(s) for the Reddit-scoped search.'],
  [/no hay resultados org[áa]nicos visibles para tu marca en reddit \(b[uú]squeda site:reddit\.com\)\./gi, 'No visible organic results for your brand on Reddit (site:reddit.com search).'],
  [/encontramos (\d+) resultado\(s\) org[áa]nico\(s\) en wikipedia indexados para la marca\./gi, 'We found $1 organic Wikipedia result(s) indexed for the brand.'],
  [/no aparecen p[áa]ginas de wikipedia en los resultados para esta b[uú]squeda \(puede no haber art[ií]culo o no estar indexado as[ií]\)\./gi, 'No Wikipedia pages appear in results for this search (there may be no article, or it is not indexed this way).'],
  [/encontramos (\d+) resultado\(s\) org[áa]nico\(s\) en linkedin\.com para la marca\./gi, 'We found $1 organic result(s) on linkedin.com for the brand.'],
  [/pocos o ning[uú]n resultado en linkedin para esta marca en google \(perfil empresa\/personas\)\./gi, 'Few or no LinkedIn results for this brand on Google (company/people profiles).'],
  [/se detect[oó] snippet t[ií]pico de ga4 \(measurement id g-… o gtag\)\./gi, 'A typical GA4 snippet was detected (measurement ID G-… or gtag).'],
  [/no detectamos ga4 en el html de la home\./gi, 'We did not detect GA4 in the homepage HTML.'],
  [/se detect[oó] ga4 en la home( \([^)]*\))?\./gi, 'GA4 detected on the homepage$1.'],
  [/detectamos google tag manager( \([^)]*\))?; ga4 suele cargarse desde el contenedor\./gi, 'Google Tag Manager detected$1; GA4 is usually loaded from the container.'],
  [/no detectamos ga4 ni google tag manager en el html de la home\./gi, 'We did not detect GA4 or Google Tag Manager in the homepage HTML.'],
  [/no pudimos descargar la home \(http ([^)]+)\); no se pudo verificar\./gi, 'Could not download the homepage (HTTP $1); could not verify.'],
  [/la home no tiene ning[uú]n <h1> con texto \(o se pinta solo con javascript\)\./gi, 'The homepage has no <h1> with text (or it is rendered only with JavaScript).'],
  [/el h1 es gen[eé]rico y no describe qu[eé] hace la marca\./gi, 'The H1 is generic and does not describe what the brand does.'],
  [/hay (\d+) etiquetas <h1>; dej[aá] una sola principal\./gi, 'There are $1 <h1> tags; keep a single main one.'],
  [/un solo h1 descriptivo\./gi, 'A single descriptive H1.'],
  [/un h1 [uú]nico y claro con marca \+ qu[eé] hac[eé]s ayuda a que los modelos entiendan de qu[eé] trata el sitio\./gi, 'A single clear H1 with brand + what you do helps models understand what the site is about.'],
  [/no hay robots\.txt, as[ií] que ning[uú]n bot de ia est[aá] bloqueado\./gi, 'There is no robots.txt, so no AI bot is blocked.'],
  [/robots\.txt bloquea a ([^:]+): esas ias no pueden leer ni citar tu sitio\./gi, 'robots.txt blocks $1: those AIs cannot read or cite your site.'],
  [/ning[uú]n bot de ia relevante est[aá] bloqueado en robots\.txt\./gi, 'No relevant AI bot is blocked in robots.txt.'],
  [/revis[aá] gptbot, oai-searchbot, claudebot, perplexitybot, google-extended y bingbot\./gi, 'Check GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot, Google-Extended and Bingbot.'],
  [/tener ga4 no mejora el geo por s[ií] solo: sirve para medir y entender el sitio con datos\. no garantiza instalaci[oó]n completa; revis[aá] tag manager y consentimiento\./gi, 'Having GA4 does not improve GEO by itself: it helps you measure and understand the site with data. It does not guarantee a full install; check Tag Manager and consent.'],
  [/meta google-site-verification presente\./gi, 'google-site-verification meta is present.'],
  [/no vimos meta de verificaci[oó]n gsc en la home \(pod[eé]s usarla sin tag en html\)\./gi, 'No GSC verification meta on the homepage (you can use GSC without an HTML tag).'],
  [/la verificaci[oó]n en gsc no aumenta la visibilidad en ia por s[ií] sola; te da datos de b[uú]squeda y cobertura\./gi, 'GSC verification alone does not increase AI visibility; it gives you search and coverage data.'],
  [/desde afuera no pudimos confirmar el registro en el buscador de google\. si ya lo hiciste de otra forma, puede no verse; si no, conviene registrarlo\./gi, 'We could not confirm registration with Google search from outside. If you already did it another way, it may not show; if not, it is worth registering.'],
  [/desde afuera no pudimos confirmar el registro en el buscador de microsoft\. si ya lo hiciste de otra forma, puede no verse; si no, conviene registrarlo\./gi, 'We could not confirm registration with Microsoft search from outside. If you already did it another way, it may not show; if not, it is worth registering.'],
  [/el sitio aparece registrado en el buscador de google\./gi, 'The site appears registered with Google search.'],
  [/el sitio aparece registrado en el buscador de microsoft\./gi, 'The site appears registered with Microsoft search.'],
  [/todav[ií]a no conectaste la medici[oó]n de visitas con crecerank\./gi, 'You have not connected visit tracking to CreceRank yet.'],
  [/las visitas del sitio ya est[aá]n conectadas a crecerank\./gi, 'Site visits are already connected to CreceRank.'],
  [/no vimos una herramienta de medici[oó]n de visitas en la p[aá]gina de inicio\./gi, 'We did not see a visit-tracking tool on the homepage.'],
  [/el sitio ya mide visitas \(herramienta de anal[ií]tica detectada\)/gi, 'The site already tracks visits (analytics tool detected)'],
  [/chatgpt se apoya mucho en ese buscador: conviene tener el sitio bien registrado ah[ií]\./gi, 'ChatGPT leans heavily on that search engine: it is worth having the site properly registered there.'],
  [/hay enlaces a youtube en la web o resultados en google acotados a youtube\.com\./gi, 'There are YouTube links on the site or Google results scoped to youtube.com.'],
  [/no encontramos enlace en la home ni resultados site:youtube\.com para la marca\./gi, 'No homepage link and no site:youtube.com results for the brand.'],
  [/google devolvi[oó] (\d+) resultado\(s\) org[áa]nicos de p[áa]ginas \/watch con la marca y filtro after:/gi, 'Google returned $1 organic /watch page result(s) for the brand with after: filter'],
  [/google devolvi[oó] 1 resultado org[áa]nico \/watch con la marca y after:/gi, 'Google returned 1 organic /watch result for the brand with after:'],
  [/se[nñ]al insuficiente para marcar contenido reciente como ok\./gi, 'not enough signal to mark recent content as OK.'],
  [/hay presencia en youtube \(web o serp\) pero no aparecieron urls \/watch recientes con el operador after: en esta b[uú]squeda\./gi, 'YouTube presence exists (site or SERP) but no recent /watch URLs with the after: operator appeared in this search.'],
  [/no hay se[nñ]al de la marca en youtube en esta revisi[oó]n \(serp \+ home\)\./gi, 'No brand signal on YouTube in this review (SERP + homepage).'],
  [/encontramos (\d+) resultado\(s\) org[áa]nico\(s\) en facebook\.com para la marca\./gi, 'We found $1 organic result(s) on facebook.com for the brand.'],
  [/no aparecen perfiles o p[áa]ginas claras de la marca en facebook \(b[uú]squeda site:facebook\.com\)\./gi, 'No clear brand profiles or pages on Facebook (site:facebook.com search).'],
  [/encontramos (\d+) resultado\(s\) org[áa]nico\(s\) en instagram\.com para la marca\./gi, 'We found $1 organic result(s) on instagram.com for the brand.'],
  [/no aparecen cuentas o publicaciones indexadas claras para la marca en instagram\./gi, 'No clear indexed accounts or posts for the brand on Instagram.'],
  [/encontramos (\d+) resultado\(s\) org[áa]nico\(s\) en tiktok\.com para la marca\./gi, 'We found $1 organic result(s) on tiktok.com for the brand.'],
  [/no aparecen perfiles o v[ií]deos indexados claros para la marca en tiktok\./gi, 'No clear indexed profiles or videos for the brand on TikTok.'],
  [/encontramos (\d+) resultado\(s\) org[áa]nico\(s\) en twitter\/x para la marca\./gi, 'We found $1 organic result(s) on Twitter/X for the brand.'],
  [/no aparecen cuentas o tweets indexados claros para la marca en x\/twitter\./gi, 'No clear indexed accounts or tweets for the brand on X/Twitter.'],
  [/robots\.txt accesible y con reglas user-agent\./gi, 'robots.txt is reachable and has User-agent rules.'],
  [/falta robots\.txt o no responde 200 con contenido t[ií]pico\./gi, 'Missing robots.txt or it does not return 200 with typical content.'],
  [/sitemap xml accesible \(([^)]+)\)\./gi, 'XML sitemap reachable ($1).'],
  [/no encontramos sitemap\.xml v[aá]lido, rutas alternativas habituales ni url en l[ií]nea sitemap de robots\.txt\./gi, 'No valid sitemap.xml, common alternate paths, or Sitemap line URL in robots.txt.'],
  [/encontramos \/llms\.txt o \/llm\.txt con contenido\./gi, 'Found /llms.txt or /llm.txt with content.'],
  [/recomendado para ia: publicar \/llms\.txt con pol[ií]ticas y rutas [uú]tiles\./gi, 'Recommended for AI: publish /llms.txt with policies and useful paths.'],
  [/hay bloques application\/ld\+json\./gi, 'application/ld+json blocks are present.'],
  [/no detectamos json-ld en la home\./gi, 'No JSON-LD detected on the homepage.'],
  [/a[nñ]ad[ií] organization, website, breadcrumblist seg[uú]n tu caso\./gi, 'Add Organization, WebSite, BreadcrumbList as fits your case.'],
  [/no pudimos descargar la home para buscar cifras tipo plantilla\./gi, 'Could not download the homepage to look for template-like figures.'],
  [/no hay ninguna variaci[oó]n de marca/gi, 'No brand variation was found'],
  [/no se detect[oó].*variaci[oó]n de marca/gi, 'No brand variation was detected'],
  [/variaci[oó]n de marca/gi, 'brand variation'],
  [/encontramos /gi, 'We found '],
  [/resultado\(s\) org[áa]nico\(s\)/gi, 'organic result(s)'],
  [/resultados org[áa]nicos/gi, 'organic results'],
  [/para la marca/gi, 'for the brand'],
  [/dominios referentes destacados/gi, 'top referring domains'],
  [/listados en directorios/gi, 'Directory listings'],
  [/menciones de la marca en reddit/gi, 'Brand mentions on Reddit'],
  [/marca en linkedin/gi, 'Brand on LinkedIn'],
  [/youtube con contenido reciente/gi, 'YouTube with recent content'],
  [/canal de youtube enlazado o visible en google/gi, 'YouTube channel linked or visible on Google'],
  [/consulta manual:/gi, 'Manual query:'],
  [/b[uú]squeda:/gi, 'Search:'],
  [/reseñas/gi, 'reviews'],
  [/posicionamiento/gi, 'ranking'],
  [/agencias de seo en uruguay/gi, 'SEO agencies in Uruguay'],
  [/agencias digitales en uruguay/gi, 'digital agencies in Uruguay'],
  [/agencias de marketing digital en uruguay/gi, 'digital marketing agencies in Uruguay'],
  [/la home y la p[aá]gina de precios no dicen lo mismo sobre el precio o los l[ií]mites del plan\./gi, 'The homepage and the pricing page do not state the same price or plan limits.'],
  [/la home y la p[aá]gina de precios coinciden en precio y l[ií]mites\./gi, 'The homepage and the pricing page agree on price and limits.'],
  [/hay un testimonio o caso en la home sin nombre de persona o de empresa\./gi, 'A homepage testimonial or case study has no person or company name.'],
  [/los testimonios y casos de la home identifican a la persona o a la empresa\./gi, 'Homepage testimonials and case studies name the person or the company.'],
  [/arriba de la home no queda claro qu[eé] vende la marca ni a qui[eé]n\./gi, 'The top of the homepage does not say what the brand sells or who it is for.'],
  [/arriba de la home se entiende qu[eé] ofrece y para qui[eé]n\./gi, 'The top of the homepage says what it offers and who it is for.'],
]

export function cleanGoogleSerp(text) {
  return String(text || '')
    .replace(/\s*\(google\s*serp\)\s*/gi, ' ')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

export function translateEsToEnBasic(text) {
  let out = String(text || '')
  for (const [re, to] of BODY_PHRASE_EN) out = out.replace(re, to)
  return out
}

export function localizeActionableText(text, isEn) {
  const cleaned = cleanGoogleSerp(text)
  if (!isEn) return cleaned
  return translateEsToEnBasic(cleaned)
}

export function titleFromCustomSource(check, isEn = false) {
  const raw = String(check?.primary_url || '').trim()
  if (!raw) return localizeActionableText(check?.title || '—', isEn)
  try {
    const u = new URL(raw.startsWith('http') ? raw : `https://${raw}`)
    const host = (u.hostname || '').replace(/^www\./i, '')
    const seg = host.split('.').filter(Boolean)
    const last = (seg[seg.length - 1] || '').toLowerCase()
    const prev = (seg[seg.length - 2] || '').toLowerCase()
    const isCcTld = last.length === 2
    const secondLevelPrefixes = new Set(['com', 'org', 'net', 'gov', 'edu', 'co'])
    const useThirdFromEnd = isCcTld && secondLevelPrefixes.has(prev) && seg.length >= 3
    const main = useThirdFromEnd ? seg[seg.length - 3] : seg.length >= 2 ? seg[seg.length - 2] : seg[0] || host
    const site = main ? main.charAt(0).toUpperCase() + main.slice(1) : host
    const baseText = `${check?.title || ''} ${check?.summary || ''}`.toLowerCase()
    if (baseText.includes('listado') || baseText.includes('directory') || baseText.includes('directorio')) {
      return isEn ? `Get listed on ${site}` : `Ingresar en listado de ${site}`
    }
    return isEn ? `Get mention on ${site}` : `Conseguir mención en ${site}`
  } catch {
    return localizeActionableText(check?.title || '—', isEn)
  }
}

function translateTitlePhrase(title) {
  let out = String(title || '')
  for (const [re, to] of TITLE_PHRASE_EN) {
    if (re.test(out)) {
      out = out.replace(re, to)
      break
    }
  }
  return out
}

/**
 * @param {object} check
 * @param {boolean} isEn
 * @param {string} [categoryKey]
 */
export function localizedActionableTitle(check, isEn, categoryKey) {
  if (categoryKey === 'custom_mentions') return titleFromCustomSource(check, isEn)
  const id = String(check?.id || '').toLowerCase()
  if (isEn && EN_TITLE_BY_ID[id]) return EN_TITLE_BY_ID[id]
  if (isEn && id.startsWith('src_geo_')) {
    const raw = String(check?.title || '').trim()
    if (raw) {
      const translated = translateTitlePhrase(raw)
      if (translated !== raw) return translated
      return localizeActionableText(raw, true)
    }
    return 'Outreach to a cited source'
  }
  const base = String(check?.title || '—')
  if (!isEn) return base
  const byPhrase = translateTitlePhrase(base)
  if (byPhrase !== base) return byPhrase
  return localizeActionableText(base, true)
}

export function priorityBand(relevance) {
  const rel = Number(relevance) || 0
  if (rel >= 85) return 'high'
  if (rel >= 60) return 'mid'
  return 'low'
}

export function priorityLabel(relevance, isEn = false) {
  const band = priorityBand(relevance)
  if (band === 'high') return isEn ? 'High' : 'Alta'
  if (band === 'mid') return isEn ? 'Medium' : 'Media'
  return isEn ? 'Low' : 'Baja'
}

export function priorityTone(relevance) {
  const band = priorityBand(relevance)
  if (band === 'high') return { band, label: 'Alta', cls: 'bg-rose-50 text-rose-700 border-rose-200' }
  if (band === 'mid') return { band, label: 'Media', cls: 'bg-amber-50 text-amber-700 border-amber-200' }
  return { band, label: 'Baja', cls: 'bg-zinc-50 text-zinc-700 border-zinc-200' }
}

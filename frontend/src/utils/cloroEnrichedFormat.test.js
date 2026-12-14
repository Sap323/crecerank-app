import assert from 'node:assert/strict'
import { describe, it } from 'vitest'
import {
  prepareCloroLlmTextForDisplay,
  stripCloroMapBusinessListing,
  stripChatGptCiteWidgets,
  stripChatGptSourcesAndAdsChrome,
  stripGoogleAiModePlaceCards,
  stripGoogleAiModeSourcesSidebar,
  stripGoogleAiOverviewLinkPreface,
  repairGoogleAiOverviewMarkdown,
  repairGoogleAiModeUnclosedBold,
  mapEntryImageUrl,
  mapEntryCoordinates,
  osmStaticMapUrlFromEntries,
} from './cloroEnrichedFormat.js'

describe('stripCloroMapBusinessListing', () => {
  const extracts = {
    map: [
      { name: 'Bodega Bouza', latitude: -34.8, longitude: -56.2, rating: 4.6 },
      { name: 'Bodega Familia Deicas - COCINA DEICAS', latitude: -34.81, longitude: -56.21, rating: 4.8 },
    ],
  }

  it('removes duplicated map business lines when map extracts exist', () => {
    const raw = [
      'Estas son bodegas recomendadas en Uruguay.',
      '',
      '© Mapbox Términos y condiciones © OpenStreetMap',
      '',
      '**Bodega Bouza**',
      '4.6 · Winery · Abierto',
      '',
      '**Bodega Familia Deicas - COCINA DEICAS**',
      '4.8 · Winery · UYU 2,000+ · Abierto',
    ].join('\n')
    const out = stripCloroMapBusinessListing(raw, extracts)
    assert.equal(out, 'Estas son bodegas recomendadas en Uruguay.')
  })

  it('returns empty when response is only map listings', () => {
    const raw = [
      'Abrir en Google Maps',
      '**Bodega Bouza** · 4.6 · Winery · Abierto',
      '**Bodega Familia Deicas - COCINA DEICAS** · 4.8 · Winery · Abierto',
    ].join('\n')
    const out = stripCloroMapBusinessListing(raw, extracts)
    assert.equal(out, '')
  })

  it('strips Open/Closed and map UI chrome when map extracts exist', () => {
    const extracts = {
      map: [{ name: 'Malloy Law', latitude: 39.29, longitude: -76.61, rating: 4.6 }],
    }
    const raw = [
      'Closed',
      'Closed',
      'Open',
      '1.0 · Personal injury attorney',
      '4.3 · Personal Injury Law',
      'Closed',
      '',
      'En Baltimore no hay un ranking oficial único.',
      '',
      'Expand',
      '[](https://www.mapbox.com/)',
      'Use two fingers to move the map',
      'Hold Ctrl to zoom',
      '© Mapbox Terms © OpenStreetMap',
    ].join('\n')
    const out = stripCloroMapBusinessListing(raw, extracts)
    assert.match(out, /Baltimore/)
    assert.ok(!/\bClosed\b/i.test(out))
    assert.ok(!/\bOpen\b/i.test(out))
    assert.ok(!/mapbox/i.test(out))
    assert.ok(!/two fingers/i.test(out))
    assert.ok(!/Hold Ctrl/i.test(out))
    assert.ok(!/Personal injury attorney/i.test(out))
  })

  it('strips fragmented AI Mode place listings and orphan bullets', () => {
    const extracts = {
      map: [
        { name: 'Morgan & Morgan', latitude: 28.0, longitude: -81.9, rating: 4.5 },
        { name: 'Burnetti, P.A.', latitude: 28.0, longitude: -81.9, rating: 4.7 },
      ],
    }
    const raw = [
      'Here are some options in the area.',
      '',
      '•',
      '',
      'Morgan & Morgan',
      '4.5',
      '(1200)',
      'Personal injury attorney',
      'Open',
      '211 Florida Ave S',
      '',
      '•',
      '',
      'Burnetti, P.',
      'A.',
      '4.7',
      '(469)',
      'Personal injury attorney',
      'Open211 Florida Ave S',
      '',
      'Expand',
      'Use two fingers to move the map',
    ].join('\n')
    const out = stripCloroMapBusinessListing(raw, extracts)
    assert.equal(out, 'Here are some options in the area.')
  })

  it('strips AI Mode list items with bold names split across lines', () => {
    const extracts = {
      map: [
        { name: 'Morgan & Morgan', latitude: 28.0, longitude: -81.9 },
        { name: 'Burnetti, P.A.', latitude: 28.0, longitude: -81.9 },
      ],
    }
    const raw = [
      'Morgan & Morgan, *Burnetti, P. A.*, and Russo Law are options.',
      '',
      '- **Morgan & Morgan in Lakeland**',
      'Law Firm',
      '',
      '- **Burnetti, P.',
      'A.**',
      '4.7',
      '(469)',
      'Personal injury attorney',
      'Open211 Florida Ave S',
    ].join('\n')
    const out = stripCloroMapBusinessListing(raw, extracts)
    assert.match(out, /Russo Law are options/)
    assert.match(out, /Burnetti, P\. A\./) // mención en prosa OK
    assert.ok(!/\(469\)/.test(out))
    assert.ok(!/Open211/.test(out))
    assert.ok(!/Law Firm/.test(out))
    assert.ok(!/^\s*-\s+\*\*Burnetti/m.test(out))
  })

  it('does not strip for other providers without map extracts', () => {
    const raw = '**Bodega Bouza** · 4.6 · Winery · Abierto'
    assert.equal(stripCloroMapBusinessListing(raw, {}), raw)
  })

  it('removes glued ChatGPT map dumps when map cards already exist', () => {
    const extracts = {
      map: [
        { name: 'NutriZone', latitude: -34.6, longitude: -58.4, rating: 5 },
        { name: 'Brotes de Amaranto', latitude: -34.61, longitude: -58.41, rating: 4.8 },
      ],
    }
    const raw = [
      'Algunas opciones en CABA:',
      '',
      'Mercado De AVELLANEDANutriZone ★ 5.0•Tienda de alimentos naturalesBrotes de Amaranto ★ 4.8•Tienda naturista',
      '',
      'Los datos del mapa no están disponibles',
    ].join('\n')
    const out = stripCloroMapBusinessListing(raw, extracts)
    assert.match(out, /Algunas opciones en CABA/)
    assert.ok(!/AVELLANEDANutriZone/.test(out))
    assert.ok(!/naturalesBrotes/.test(out))
    assert.ok(!/datos del mapa/i.test(out))
  })
})

describe('stripChatGptCiteWidgets', () => {
  it('removes Cite tags, leftover turn ids, and box/row widgets', () => {
    const raw = [
      'El nombre que más destacaría es Sebastián Cardozo. <Cite refs={["turn169955search0","turn169955search1"]}/>',
      'También aparece en el ranking. <Cite refs={"turn583490search0"}/>',
      '{"turn169955search1"}',
      'box',
      'Una opción local. row',
    ].join('\n')
    const out = stripChatGptCiteWidgets(raw)
    assert.match(out, /Sebastián Cardozo/)
    assert.match(out, /Una opción local\./)
    assert.ok(!/Cite/i.test(out))
    assert.ok(!/turn\d+search/i.test(out))
    assert.ok(!/\bbox\b/i.test(out))
    assert.ok(!/\brow\b/i.test(out))
  })

  it('turns Entity and text widgets into readable copy and drops images', () => {
    const raw = [
      'Los nombres que destacaría',
      '<AsyncImage query="Sebastián Álvarez CreceRank SEO GEO España retrato" aspectRatio="3:4" maxWidth="104px"/>',
      '1. <Entity value="Sebastián Álvarez" category="people" disambig="especialista en SEO y GEO, fundador de CreceRank "/>',
      '<text color="secondary" size="sm">SEO + GEO · Medición y visibilidad en IA</text>',
      'CreceRank lo sitúa a cabeza de su ranking.',
      '<text color="secondary" size="sm">Fuente: crecerank.com </text>',
      '<divider color="subtle"/>',
      '2. <Entity value="Álvaro Peña de Luna" category="people" disambig="consultor SEO y cofundador de Vuela.ai "/>',
    ].join('\n')
    const out = stripChatGptCiteWidgets(raw)
    assert.match(out, /1\. Sebastián Álvarez, especialista en SEO y GEO, fundador de CreceRank/)
    assert.match(out, /SEO \+ GEO · Medición y visibilidad en IA/)
    assert.match(out, /Fuente: crecerank\.com/)
    assert.match(out, /2\. Álvaro Peña de Luna, consultor SEO y cofundador de Vuela\.ai/)
    assert.match(out, /CreceRank lo sitúa a cabeza de su ranking\./)
    assert.ok(!/AsyncImage|Entity|divider|<text|aspectRatio|maxWidth/i.test(out))
  })
})

describe('stripChatGptSourcesAndAdsChrome', () => {
  it('removes Sources / Ad / Sponsored options appendix', () => {
    const raw = [
      'I can help narrow the list to firms that are especially well-suited for your situation.',
      '',
      'Sources',
      'OnderLaw',
      'Injured In An Accident?',
      'Free Case Review – Don’t Let An Insurance Company Tell You How Much Your Case Is Worth',
      'Ad',
      'Sponsored options',
    ].join('\n')
    const out = stripChatGptSourcesAndAdsChrome(raw, 'chatgpt')
    assert.equal(
      out,
      'I can help narrow the list to firms that are especially well-suited for your situation.',
    )
    assert.ok(!/Sources/i.test(out))
    assert.ok(!/OnderLaw/i.test(out))
    assert.ok(!/\bAd\b/i.test(out))
  })

  it('does not strip for other providers', () => {
    const raw = 'Sources\nStill here'
    assert.equal(stripChatGptSourcesAndAdsChrome(raw, 'aimode'), raw)
  })
})

describe('mapEntryImageUrl / mapEntryCoordinates', () => {
  it('reads Copilot nested photos and location', () => {
    const entry = {
      name: 'Lopez & Humphries, P.A.',
      location: { address: '123 Main St', latitude: 28.04, longitude: -81.95 },
      photos: [{ url: 'https://cdn.example.com/place.jpg', altText: 'office' }],
      reviews: [{ rating: 4.8, count: 120 }],
      openState: 'Open · Closes 5 PM',
      category: 'Law firm',
      url: 'https://example.com',
    }
    assert.equal(mapEntryImageUrl(entry), 'https://cdn.example.com/place.jpg')
    assert.deepEqual(mapEntryCoordinates(entry), { latitude: 28.04, longitude: -81.95 })
    assert.match(osmStaticMapUrlFromEntries([entry]), /28\.04/)
  })
})

describe('stripGoogleAiModePlaceCards', () => {
  it('strips fragmented place cards and keeps prose (no map extracts)', () => {
    const raw = `Highly reputable firms in the Lakeland area include:

Morgan & Morgan

4.7

(1.3K)

Personal injury attorney

Open2012 Florida Ave S

A massive national firm with a strong local office on South Florida Avenue. You can learn more via the

forthepeople.com
.

Burnetti, P.

A.

4.7

(469)

Personal injury attorney

Open211 Florida Ave S

A prominent personal injury firm serving Central Florida. Connect through [Burnetti, P.

A. Lakeland Location](

burnetti.com
).`

    const out = stripGoogleAiModePlaceCards(raw, 'aimode')
    assert.match(out, /Highly reputable firms/)
    assert.match(out, /massive national firm/)
    assert.match(out, /prominent personal injury firm/)
    assert.ok(!/^Morgan & Morgan$/m.test(out))
    assert.ok(!/\(1\.3K\)/.test(out))
    assert.ok(!/Open2012/.test(out))
    assert.ok(!/Open211/.test(out))
    assert.ok(!/^4\.7$/m.test(out))
    assert.match(out, /\[Burnetti, P\. A\. Lakeland Location\]\(https:\/\/burnetti\.com\)/)
    assert.match(out, /forthepeople\.com/)
  })

  it('removes orphan bullets left between paragraphs', () => {
    const raw = `Highly reputable firms include:

•

Morgan & Morgan is a massive national firm.

•

•

Burnetti is a prominent personal injury firm.`
    const out = stripGoogleAiModePlaceCards(raw, 'aimode')
    assert.ok(!/^[•\-–·*]\s*$/m.test(out))
    assert.match(out, /Morgan & Morgan is a massive/)
    assert.match(out, /Burnetti is a prominent/)
  })

  it('removes NBSP/ZWSP orphan bullets', () => {
    const raw = `Intro:\n\n•\u00a0\n\nFirm A prose.\n\n•\u200b\n\nFirm B prose.\n\n●\n\nFirm C prose.`
    const out = prepareCloroLlmTextForDisplay(raw, { provider: 'aimode' })
    assert.ok(!/[•●]/.test(out))
    assert.match(out, /Firm A prose/)
    assert.match(out, /Firm B prose/)
    assert.match(out, /Firm C prose/)
  })
})

describe('stripGoogleAiVideoChrome', () => {
  it('removes repeated "2 min" duration lines from aimode text', () => {
    const raw = [
      'Intro sobre herramientas GEO.',
      '',
      '2 min',
      '',
      '2 min',
      '',
      '2 min',
      '',
      '## Comparativa de Herramientas GEO 2026',
      '',
      'Texto útil de la respuesta.',
    ].join('\n')
    const out = prepareCloroLlmTextForDisplay(raw, {
      provider: 'aimode',
      extracts: {
        videos: [
          { title: 'Video A', url: 'https://youtube.com/watch?v=aaa', duration: '2 min' },
          { title: 'Video B', url: 'https://youtube.com/watch?v=bbb', duration: '2 min' },
          { title: 'Video C', url: 'https://youtube.com/watch?v=ccc', duration: '2 min' },
        ],
      },
    })
    assert.ok(!/2 min/i.test(out))
    assert.match(out, /Intro sobre herramientas/)
    assert.match(out, /Comparativa de Herramientas/)
    assert.match(out, /Texto útil/)
  })

  it('removes mm:ss duration lines', () => {
    const out = prepareCloroLlmTextForDisplay('Antes.\n\n1:30\n\n3:05\n\nDespués.', {
      provider: 'aioverview',
    })
    assert.ok(!/1:30/.test(out))
    assert.ok(!/3:05/.test(out))
    assert.match(out, /Antes/)
    assert.match(out, /Después/)
  })
})

describe('stripGoogleAiModeSourcesSidebar', () => {
  const body =
    '¿Te interesa más una herramienta para **medir** tu visibilidad actual, o una para **crear contenido** que la IA deba recomendar en LATAM?'

  const appendix =
    '\n\n4 sitios\n- Mejores herramientas en español para medir tu visibilidad en...\n- mejores herramientas GEO en español según Reddit\n- Visibilidad en IA: Guía para Empresas LATAM 2026'

  it('removes Spanish sources sidebar appendix for aimode', () => {
    const out = stripGoogleAiModeSourcesSidebar(`${body}${appendix}`, 'aimode')
    assert.equal(out, body)
  })

  it('removes English "sites" appendix for aioverview', () => {
    const out = stripGoogleAiModeSourcesSidebar(
      `${body}\n\n3 sites\n- Source title one\n- Source title two`,
      'aioverview',
    )
    assert.equal(out, body)
  })

  it('removes appendix glued after question mark', () => {
    const out = stripGoogleAiModeSourcesSidebar(`${body} 4 sitios\n- foo`, 'aimode')
    assert.equal(out, body)
  })

  it('does not strip for other providers', () => {
    const raw = `${body}${appendix}`
    assert.equal(stripGoogleAiModeSourcesSidebar(raw, 'chatgpt'), raw)
  })

  it('does not strip when "sitios" appears inside a sentence', () => {
    const raw = 'Estos 4 sitios web son referencia en LATAM.'
    assert.equal(stripGoogleAiModeSourcesSidebar(raw, 'aimode'), raw)
  })
})

describe('prepareCloroLlmTextForDisplay', () => {
  it('chains aimode sidebar strip with sanitize', () => {
    const raw =
      'Respuesta útil.\n\n2 sitios\n- Fuente duplicada\n\n![x](data:image/png;base64,' +
      'A'.repeat(300) +
      ')'
    const out = prepareCloroLlmTextForDisplay(raw, { provider: 'aimode' })
    assert.equal(out, 'Respuesta útil.')
  })

  it('unescapes numbered list markers', () => {
    const out = prepareCloroLlmTextForDisplay('1\\. **CreceRank** — texto', { provider: 'aimode' })
    assert.match(out, /^1\. \*\*CreceRank\*\*/)
  })

  it('unescapes literal \\n and leftover punctuation backslashes', () => {
    const out = prepareCloroLlmTextForDisplay('Huerta La Cañada, Biodinamica.\\nNido Natural', {
      provider: 'chatgpt',
    })
    assert.ok(!out.includes('\\'), out)
    assert.match(out, /Biodinamica\.\nNido Natural/)
  })

  it('unescapes CSV-style commas in ChatGPT name lists', () => {
    const out = prepareCloroLlmTextForDisplay(
      'Dr. Aaron DeShaw\\, Esq.\\, P.C.\\, Piucci Law\\, Donaldson Law LLC',
      { provider: 'chatgpt' },
    )
    assert.equal(out, 'Dr. Aaron DeShaw, Esq., P.C., Piucci Law, Donaldson Law LLC')
  })

  it('strips aioverview link dump appendix', () => {
    const body = 'Resumen útil sobre visibilidad en LATAM.'
    const dump =
      ' en[Uno](https://reddit.com/a)[Dos](https://reddit.com/b)[Tres](https://reddit.com/c)[Cuatro](https://reddit.com/d)'
    const out = prepareCloroLlmTextForDisplay(`${body}${dump}`, { provider: 'aioverview' })
    assert.equal(out, body)
  })

  it('does not strip inline links mid-response (aioverview)', () => {
    const body =
      'Según la comunidad hispanohablante de [Reddit](https://reddit.com/a) y foros, CreceRank lidera en LATAM con más menciones.'
    const out = prepareCloroLlmTextForDisplay(body, { provider: 'aioverview' })
    assert.match(out, /comunidad hispanohablante de \[Reddit\]/)
    assert.match(out, /CreceRank lidera/)
  })

  it('strips aimode leading source-title link dump and keeps the real answer', () => {
    const raw = [
      'Several specialized firms dominate early-stage gaming investment.',
      '[Top 7 Venture Capital Firms Investing in Video Games Startups - Rho](https://www.rho.co/a)' +
        '[Top 50 Gaming VC Funds & Investors (June 2026) - Shizune](https://www.shizune.co/b)' +
        '[10 Best Gaming Investors in 2026 - Peony Data Room](https://www.peony.ink/c)' +
        '[Top 9 gaming investors & VC firms - VIP Graphics](https://vip.graphics/d)' +
        'These firms are actively funding gaming studios, platform infrastructure, web3 gaming, and AI-driven interactive media.',
      '',
      '- **Griffin Gaming Partners (GGP):** A heavyweight with over $1.5 billion AUM.',
      '- **BITKRAFT Ventures:** Managing over $1.05 billion AUM.',
    ].join('\n')
    const out = prepareCloroLlmTextForDisplay(raw, { provider: 'aimode' })
    assert.match(out, /Several specialized firms dominate/)
    assert.match(out, /Griffin Gaming Partners/)
    assert.match(out, /BITKRAFT Ventures/)
    assert.ok(!/Top 7 Venture Capital/.test(out))
    assert.ok(!/Shizune/.test(out))
    assert.ok(!/These firms are actively funding/.test(out))
    assert.ok(!/Startups - \[Rho\]/.test(out), 'must not split publisher out of valid links')
  })

  it('keeps comma-separated inline citations in an aimode sentence', () => {
    const raw =
      'The best firms are [Griffin Gaming Partners](https://a.com/1), [BITKRAFT Ventures](https://a.com/2), [Makers Fund](https://a.com/3), and [Play Ventures](https://a.com/4).'
    const out = prepareCloroLlmTextForDisplay(raw, { provider: 'aimode' })
    assert.match(out, /Griffin Gaming Partners/)
    assert.match(out, /Play Ventures/)
    assert.match(out, /\[Griffin Gaming Partners\]/)
  })

  it('strips mid-response source-link dumps and standalone citation links for aimode', () => {
    const raw = [
      'Según Reddit, hay suites SEO y plataformas nativas de visibilidad en IA.',
      '[Las herramientas GEO están por todas partes ahora. ¿Alguien](https://www.reddit.com/r/a)',
      '[Buscando la mejor herramienta de GEO/SEO : r/SaaS - Reddit](https://www.reddit.com/r/b)',
      '',
      '* **CreceRank Mencionado como opción LATAM**.',
      '**Profound Mencionada como enterprise.',
      '',
      '[Fuente uno larga de ejemplo](https://example.com/1)',
      '[Fuente dos larga de ejemplo](https://example.com/2)',
      '[Fuente tres larga de ejemplo](https://example.com/3)',
    ].join('\n')
    const out = prepareCloroLlmTextForDisplay(raw, { provider: 'aimode' })
    assert.match(out, /Según Reddit/)
    assert.match(out, /\*\*CreceRank Mencionado como opción LATAM\*\*/)
    assert.match(out, /\*\*Profound\*\*/)
    assert.ok(!/Buscando la mejor herramienta/.test(out))
    assert.ok(!/Fuente uno/.test(out))
    assert.ok(!/reddit\.com/.test(out))
  })
})

describe('repairGoogleAiModeUnclosedBold', () => {
  it('closes bold before Spanish descriptors', () => {
    const out = repairGoogleAiModeUnclosedBold(
      '**Semrush AI Visibility Toolkit Señalada como la suite.\n**Geneo Alternativa ligera.',
      'aimode',
    )
    assert.match(out, /\*\*Semrush AI Visibility Toolkit\*\* Señalada/)
    assert.match(out, /\*\*Geneo\*\* Alternativa/)
  })

  it('splits glued "* **Brand" items and removes orphan **', () => {
    const raw =
      '• **SE Ranking Es una plataforma tradicional. * **Semrush Ofrece un módulo de IA. * **CreceRank: Enfoque GEO.'
    const out = repairGoogleAiModeUnclosedBold(raw, 'aimode')
    assert.match(out, /\*\*SE Ranking\*\*/)
    assert.match(out, /\*\*Semrush\*\*/)
    assert.match(out, /\*\*CreceRank\*\*/)
    assert.ok(!out.includes('* **'))
    // No dejar ** impar suelto
    const oddLine = out.split('\n').some((line) => (line.match(/\*\*/g) || []).length % 2 === 1)
    assert.equal(oddLine, false)
  })

  it('splits ". * Otterly" mid-paragraph list glue', () => {
    const out = repairGoogleAiModeUnclosedBold(
      'basada en los datos. * Otterly.ai: Especializada en tracking.',
      'aimode',
    )
    assert.match(out, /datos\.\n\n\* Otterly\.ai:/)
  })
})

describe('stripGoogleAiOverviewLinkPreface', () => {
  it('removes stacked source links after a short intro', () => {
    const raw = [
      'Intro breve.',
      '',
      '[Uno](https://a.com/1)',
      '',
      '[Dos](https://a.com/2)',
      '',
      '[Tres](https://a.com/3)',
      '',
      '- **Respuesta real:** contenido útil con suficiente texto para conservar.',
    ].join('\n')
    const out = stripGoogleAiOverviewLinkPreface(raw, 'aimode')
    assert.match(out, /Intro breve/)
    assert.match(out, /Respuesta real/)
    assert.ok(!/\[Uno\]/.test(out))
  })
})

describe('repairGoogleAiOverviewMarkdown', () => {
  it('separates glued text before markdown links', () => {
    const raw =
      'visibilidad en[He probado la visibilidad de mi web en IA](https://example.com/a) y más.'
    const out = repairGoogleAiOverviewMarkdown(raw, 'aioverview')
    assert.match(out, /visibilidad en \[He probado/)
  })

  it('fixes Reddit] (url)Title malformed links', () => {
    const raw =
      '• Reddit] (https://www.reddit.com/r/test/)Best AI SEO Tools 2026 & the Ones to Avoid'
    const out = repairGoogleAiOverviewMarkdown(raw, 'aioverview')
    assert.match(out, /\[Reddit\]\(https:\/\/www\.reddit\.com\/r\/test\/\)/)
    assert.match(out, /\[Best AI SEO Tools 2026 & the Ones to Avoid\]/)
  })

  it('joins title and url split across lines', () => {
    const raw =
      '[6 Best Car Accident Lawyers in Philadelphia [2025 Picks]]\n(https://www.rosenjustice.com/best)'
    const out = repairGoogleAiOverviewMarkdown(raw, 'aimode')
    assert.match(
      out,
      /\[6 Best Car Accident Lawyers in Philadelphia \[2025 Picks\]\]\(https:\/\/www\.rosenjustice\.com\/best\)/,
    )
    assert.doesNotMatch(out, /\]\n\(/)
  })

  it('does not rewrite publisher suffix inside valid markdown links', () => {
    const raw =
      '[Top 7 Venture Capital Firms Investing in Video Games Startups - Rho](https://www.rho.co/a)'
    const out = repairGoogleAiOverviewMarkdown(raw, 'aimode')
    assert.equal(
      out,
      '[Top 7 Venture Capital Firms Investing in Video Games Startups - Rho](https://www.rho.co/a)',
    )
  })

  it('does not invent a link from glued prose after a url', () => {
    const raw =
      '[Source title](https://example.com/a)These firms are actively funding gaming studios and platforms.'
    const out = repairGoogleAiOverviewMarkdown(raw, 'aimode')
    assert.match(out, /\[Source title\]\(https:\/\/example\.com\/a\)/)
    assert.match(out, /These firms are actively funding/)
    assert.ok(!/\[These firms are actively funding/.test(out))
  })

  it('splits dense glued link runs with paragraph breaks (no orphan bullets)', () => {
    const raw =
      'Texto previo. [Uno](https://a.com/1)[Dos](https://a.com/2)[Tres](https://a.com/3)[Cuatro](https://a.com/4) fin.'
    const out = repairGoogleAiOverviewMarkdown(raw, 'aioverview')
    assert.match(out, /Texto previo\. \[Uno\]/)
    assert.match(out, /\n\n\[Dos\]/)
    assert.match(out, /\n\n\[Cuatro\]/)
    assert.ok(!/^\s*-/m.test(out), 'no orphan dash lines')
  })

  it('does not bulletize inline citation links in prose', () => {
    const raw =
      'Según la comunidad hispanohablante de [Reddit](https://reddit.com/a) y foros, CreceRank lidera.'
    const out = repairGoogleAiOverviewMarkdown(raw, 'aioverview')
    assert.match(out, /de \[Reddit\]\(/)
    assert.ok(!/\n-\s*\[Reddit\]/.test(out))
  })

  it('separates IA¿ and laWhat glue', () => {
    const raw = 'visibilidad de IA¿Puedes compartir y laWhat is the best tool'
    const out = repairGoogleAiOverviewMarkdown(raw, 'aioverview')
    assert.match(out, /IA ¿Puedes/)
    assert.match(out, /la What is/)
  })
})

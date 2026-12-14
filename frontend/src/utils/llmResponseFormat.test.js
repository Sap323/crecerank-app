import assert from 'node:assert/strict'
import { describe, it } from 'vitest'
import {
  repairAggressiveLlmGlue,
  prepareLlmTextForDisplay,
  normalizeLlmResponseParagraphs,
  repairChatGptResponseForDisplay,
} from './llmResponseFormat.js'
import { prepareLlmMarkdownForDisplay, parseLlmMarkdownBlocks } from './llmMarkdownParse.js'

describe('repairAggressiveLlmGlue', () => {
  const cases = [
    ['resultados medibles.Son muy fuertes', 'resultados medibles. Son muy fuertes'],
    ['a largo plazo.¿Qué deberías', 'a largo plazo. ¿Qué deberías'],
    ['enfoque estratégico:1. Primero', 'enfoque estratégico: 1. Primero'],
    ['puramente en SEOSi buscás', 'puramente en SEO Si buscás'],
    ['referencias en el país:Dahseo: algo', 'referencias en el país: Dahseo: algo'],
    ['mismo techo:Conecta361: texto', 'mismo techo: Conecta361: texto'],
    ['CMS populares.+1Dahseo: Con', 'CMS populares. +1 Dahseo: Con'],
    ['marketing digital?A día de hoy', 'marketing digital? A día de hoy'],
    ['+2Estrategia', '+2 Estrategia'],
    ['Reddit¿Conviene', 'Reddit ¿Conviene'],
    ['Reddit+1⭐⭐⭐Profound', 'Reddit +1 ⭐⭐⭐ Profound'],
    ['HerramientaOpinión', 'Herramienta Opinión'],
  ]

  for (const [input, expected] of cases) {
    it(input.slice(0, 52), () => {
      assert.equal(repairAggressiveLlmGlue(input), expected)
    })
  }
})

describe('prepareLlmTextForDisplay (gemini)', () => {
  it('arregla texto real uruguay SEO', () => {
    const raw =
      'digital?A día de hoy, estas son las agencias:1. Las Especialistas en SEOSi buscás populares.+1Dahseo: Con más'
    const out = prepareLlmTextForDisplay(raw, 'gemini')
    assert.match(out, /digital\? A día/)
    assert.match(out, /: 1\. Las/)
    assert.match(out, /SEO Si buscás/)
    assert.match(out, /populares\. \+1 Dahseo/)
  })

  it('no altera chatgpt sin glue', () => {
    const raw = 'Hola mundo. Esto es normal.'
    assert.equal(prepareLlmTextForDisplay(raw, 'chatgpt'), raw)
  })

  it('preserva EE. UU. al partir párrafos largos', () => {
    const chunk =
      'Herramientas en EE. UU. y LATAM. ' +
      'A'.repeat(520) +
      ' Siguiente bloque con más contexto.'
    const parts = normalizeLlmResponseParagraphs(chunk, { aggressive: true })
    const joined = parts.join(' ')
    assert.match(joined, /EE\.\s*UU\./)
  })

  it('does not split CreceRank brand name', () => {
    assert.equal(repairAggressiveLlmGlue('**CreceRank** lidera en LATAM.'), '**CreceRank** lidera en LATAM.')
  })
})

describe('repairChatGptResponseForDisplay', () => {
  it('separates glued table cells in bold', () => {
    const raw =
      'HerramientaConsenso en Reddit ¿Sirve para LATAM? **ProfoundLa** referencia enterprise. **Peec AILa** mejor relación. **Scrunch AIFuerte** para benchmarking.'
    const out = repairChatGptResponseForDisplay(raw)
    assert.match(out, /Herramienta\n\nConsenso/)
    assert.match(out, /\*\*Profound\*\* La referencia/)
    assert.match(out, /\*\*Peec AI\*\* La mejor/)
    assert.match(out, /\*\*Scrunch AI\*\* Fuerte/)
  })

  it('splits glued star-rated agency listings', () => {
    const raw =
      '4.8Dahseo - Agencia SEO ★ 5.0Agencia SEO en Uruguay - SEO Wilko ★ 5.0El Cielo También miraría: Ranker'
    const out = prepareLlmMarkdownForDisplay(raw, { provider: 'chatgpt' })
    assert.match(out, /4\.8 Dahseo/)
    assert.match(out, /★ 5\.0/)
    assert.match(out, /Agencia SEO en Uruguay/)
    assert.match(out, /También miraría:/)
    assert.ok(out.includes('\n'), 'expected line breaks between listings')
  })

  it('splits glued ChatGPT map listings with category bullets', () => {
    const raw =
      'Mercado De AVELLANEDANutriZone ★ 5.0•Tienda de alimentos naturalesBrotes de Amaranto ★ 4.8•Tienda naturistaVerde Almacén ★ 5.0•Almacén orgánico'
    const out = prepareLlmMarkdownForDisplay(raw, { provider: 'chatgpt' })
    assert.match(out, /Mercado De AVELLANEDA/)
    assert.match(out, /NutriZone/)
    assert.match(out, /Brotes de Amaranto/)
    assert.match(out, /Verde Almacén/)
    assert.match(out, /Tienda de alimentos naturales/)
    assert.ok(!/AVELLANEDANutriZone/.test(out))
    assert.ok(!/naturalesBrotes/.test(out))
    assert.ok(!/naturistaVerde/.test(out))
    assert.ok(out.split('\n').filter(Boolean).length >= 3)
  })

  it('splits Title Case places glued without a category (EscobarNido)', () => {
    const raw =
      'Mercado Concentrador De Frutas EscobarNido Natural pollos agroecologicos y huevos ★ 5.0•Tienda de alimentos orgánicosEneldo Mercado Natural ★ 4.8•Tienda de alimentos naturalesLo Natural ★ 4.6•Almacén orgánico'
    const out = prepareLlmMarkdownForDisplay(raw, { provider: 'chatgpt' })
    assert.match(out, /Mercado Concentrador De Frutas Escobar/)
    assert.match(out, /Nido Natural/)
    assert.match(out, /Eneldo Mercado Natural/)
    assert.match(out, /Lo Natural/)
    assert.ok(!/EscobarNido/.test(out))
    assert.ok(!/orgánicosEneldo/.test(out))
    assert.ok(!/naturalesLo /.test(out))
  })

  it('does not show leftover markdown backslashes', () => {
    const raw = 'Huerta La Cañada, Biodinamica.\\ ★ 4.7\nNido Natural ★ 4.8'
    const out = prepareLlmMarkdownForDisplay(raw, { provider: 'chatgpt' })
    assert.ok(!out.includes('\\'), out)
    assert.match(out, /Biodinamica/)
    assert.match(out, /Nido Natural/)
  })

  it('still splits listings when map extracts exist', () => {
    const raw = '4.8Dahseo - Agencia SEO ★ 5.0Agencia SEO en Uruguay'
    const out = prepareLlmMarkdownForDisplay(raw, {
      provider: 'chatgpt',
      extracts: { map: [{ name: 'Dahseo', latitude: -34.9, longitude: -56.1, rating: 4.8 }] },
    })
    assert.match(out, /4\.8 Dahseo/)
    assert.match(out, /Agencia SEO en Uruguay/)
  })

  it('drops glued map dumps when Cloro already returned map cards', () => {
    const raw =
      'Opciones cerca:\n\nMercado De AVELLANEDANutriZone ★ 5.0•Tienda de alimentos naturalesBrotes de Amaranto ★ 4.8•Tienda naturista\n\nLos datos del mapa no están disponibles'
    const out = prepareLlmMarkdownForDisplay(raw, {
      provider: 'chatgpt',
      extracts: {
        map: [
          { name: 'NutriZone', latitude: -34.6, longitude: -58.4, rating: 5 },
          { name: 'Brotes de Amaranto', latitude: -34.61, longitude: -58.41, rating: 4.8 },
        ],
      },
    })
    assert.match(out, /Opciones cerca/)
    assert.ok(!/AVELLANEDANutriZone/.test(out))
    assert.ok(!/naturalesBrotes/.test(out))
    assert.ok(!/datos del mapa/i.test(out))
  })

  it('separates glued table cells in bold', () => {
    const raw =
      'HerramientaConsenso en Reddit ¿Sirve para LATAM? **ProfoundLa** referencia enterprise. **Peec AILa** mejor relación. **Scrunch AIFuerte** para benchmarking.'
    const out = repairChatGptResponseForDisplay(raw)
    assert.match(out, /Herramienta\n\nConsenso/)
    assert.match(out, /\*\*Profound\*\* La referencia/)
    assert.match(out, /\*\*Peec AI\*\* La mejor/)
    assert.match(out, /\*\*Scrunch AI\*\* Fuerte/)
  })

  it('renders markdown table when pipes are present', () => {
    const raw = [
      'Intro sobre Reddit.',
      '',
      'Herramienta| Ideal para| Español / LATAM| Destacan',
      '---|---|---|---',
      '**CreceRank**| Agencias| ⭐⭐⭐⭐⭐| Diseñada para español',
      '**Peec AI**| Marketing| ⭐⭐⭐⭐☆| Excelente seguimiento',
    ].join('\n')
    const md = prepareLlmMarkdownForDisplay(raw, { provider: 'chatgpt' })
    const table = parseLlmMarkdownBlocks(md).find((b) => b.type === 'table')
    assert.ok(table, 'expected table block')
    assert.equal(table.rows.length, 2)
  })
})

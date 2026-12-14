import assert from 'node:assert/strict'
import { describe, it } from 'vitest'
import {
  parseLlmMarkdownBlocks,
  ownBrandForLink,
  preprocessLlmMarkdownSource,
  prepareLlmMarkdownForDisplay,
  splitBrandMentionParts,
  tokenizeInlineMarkdown,
  llmResponsePreviewHtml,
} from './llmMarkdownParse.js'

describe('parseLlmMarkdownBlocks', () => {
  it('parses headings and paragraphs', () => {
    const blocks = parseLlmMarkdownBlocks('## Título\n\nPárrafo con **negrita**.')
    assert.equal(blocks[0].type, 'heading')
    assert.equal(blocks[0].level, 2)
    assert.equal(blocks[1].type, 'p')
    assert.match(blocks[1].text, /\*\*negrita\*\*/)
  })

  it('parses unordered and ordered lists', () => {
    const blocks = parseLlmMarkdownBlocks('- uno\n- dos\n\n1. primero\n2. segundo')
    assert.equal(blocks[0].type, 'ul')
    assert.deepEqual(blocks[0].items, ['uno', 'dos'])
    assert.equal(blocks[1].type, 'ol')
    assert.deepEqual(blocks[1].items, ['primero', 'segundo'])
  })

  it('parses horizontal rules', () => {
    const blocks = parseLlmMarkdownBlocks('Intro\n\n---\n\nFin')
    assert.equal(blocks[0].type, 'p')
    assert.equal(blocks[1].type, 'hr')
    assert.equal(blocks[2].type, 'p')
  })

  it('parses markdown tables (Copilot style)', () => {
    const source = [
      '🔑 **Principales herramientas**',
      '',
      'Herramienta| Precio aprox.| Español/LATAM| Prueba gratis| Puntos fuertes',
      '---|---|---|---|---',
      '**CreceRank**| US$ 29/mes| Nativo LATAM| 14 días| Ajuste regional',
      'Otterly.AI| US$ 29/mes| Limitado| 14 días| Económico',
    ].join('\n')
    const blocks = parseLlmMarkdownBlocks(source)
    const table = blocks.find((b) => b.type === 'table')
    assert.ok(table, 'expected table block')
    assert.equal(table.header.length, 5)
    assert.equal(table.rows.length, 2)
    assert.match(table.rows[0][0], /CreceRank/)
  })
})

describe('tokenizeInlineMarkdown', () => {
  it('parses links, bold and citations', () => {
    const tokens = tokenizeInlineMarkdown('Según [Reddit](https://reddit.com) es **clave** +1 hoy.')
    const link = tokens.find((t) => t.type === 'link')
    assert.equal(link?.text, 'reddit.com')
    assert.equal(link?.title, 'Reddit')
    assert.equal(tokens.find((t) => t.type === 'bold')?.value, 'clave')
    assert.equal(tokens.find((t) => t.type === 'cite')?.value, '+1')
  })

  it('parses nested brackets inside link labels', () => {
    const tokens = tokenizeInlineMarkdown(
      '[6 Best Lawyers [2025 Picks]](https://www.rosenjustice.com/best)',
    )
    const link = tokens.find((t) => t.type === 'link')
    assert.equal(link?.text, 'rosenjustice.com')
    assert.equal(link?.title, '6 Best Lawyers [2025 Picks]')
  })

  it('shortens full URL link labels to the domain', () => {
    const tokens = tokenizeInlineMarkdown(
      'Ver [https://www.expertise.com/legal/workers-comp](https://www.expertise.com/legal/workers-comp) y https://www.forbes.com/lists/x',
    )
    const links = tokens.filter((t) => t.type === 'link')
    assert.deepEqual(
      links.map((t) => t.text),
      ['expertise.com', 'forbes.com'],
    )
    assert.equal(links[0].title, 'https://www.expertise.com/legal/workers-comp')
  })

  it('fills empty markdown link text with the domain', () => {
    const tokens = tokenizeInlineMarkdown('Mapa [](https://www.mapbox.com/)')
    assert.equal(tokens.find((t) => t.type === 'link')?.text, 'mapbox.com')
  })

  it('keeps long page titles for hover while pill shows domain', () => {
    const tokens = tokenizeInlineMarkdown(
      '[What are the best tools for AI optimization?](https://www.reddit.com/r/SEO/comments/abc)',
    )
    const link = tokens.find((t) => t.type === 'link')
    assert.equal(link?.text, 'reddit.com')
    assert.equal(link?.title, 'What are the best tools for AI optimization?')
  })

  it('parses underscore italics (_E-E-A-T_)', () => {
    const tokens = tokenizeInlineMarkdown('autoridad (_E-E-A-T_) en el tema.')
    assert.equal(tokens.find((t) => t.type === 'italic')?.value, 'E-E-A-T')
  })

  it('parses unclosed bold markers', () => {
    const tokens = tokenizeInlineMarkdown('• **Otterly.AI es buena')
    assert.equal(tokens.find((t) => t.type === 'bold')?.value, 'Otterly.AI')
    assert.ok(tokens.some((t) => t.type === 'text' && String(t.value).includes('es buena')))
  })

  it('does not render leftover ** as text', () => {
    const tokens = tokenizeInlineMarkdown('**SE Ranking Es una. **Semrush Ofrece')
    assert.ok(!tokens.some((t) => t.type === 'text' && String(t.value).includes('**')))
  })

  it('does not let italic consume the first star of a following bold', () => {
    const tokens = tokenizeInlineMarkdown(
      '*Otterly note\n**Semrush AI Visibility Toolkit** Señalada como suite.',
    )
    assert.equal(tokens.find((t) => t.type === 'bold')?.value, 'Semrush AI Visibility Toolkit')
    assert.ok(!tokens.some((t) => t.type === 'text' && t.value === '**'))
  })

  it('does not hang on unmatched markdown markers', () => {
    const samples = ['***', '**', '*', '[broken', '`code', '--- intro *** rest']
    for (const sample of samples) {
      const started = Date.now()
      const tokens = tokenizeInlineMarkdown(sample)
      assert.ok(Date.now() - started < 50, `slow tokenize for ${sample}`)
      assert.ok(Array.isArray(tokens))
    }
  })

  it('tokenizes long bracket runs quickly', () => {
    const started = Date.now()
    const tokens = tokenizeInlineMarkdown('['.repeat(100000))
    assert.ok(Date.now() - started < 200)
    assert.equal(tokens.length, 1)
    assert.equal(tokens[0].value.length, 100000)
  })

  it('ignores huge data URLs in markdown links', () => {
    const href = `data:image/png;base64,${'A'.repeat(5000)}`
    const tokens = tokenizeInlineMarkdown(`Ver [img](${href}) fin`)
    assert.ok(tokens.some((t) => t.type === 'text' && t.value.includes('img')))
    assert.ok(!tokens.some((t) => t.type === 'link' && String(t.href).startsWith('data:')))
  })
})

describe('preprocessLlmMarkdownSource', () => {
  it('inserts breaks before headings in aggressive mode', () => {
    const out = preprocessLlmMarkdownSource('Intro larga.## Título', { aggressive: true })
    assert.match(out, /Intro larga\.\n+\s*## Título/)
  })

  it('normalizes Copilot tables glued to separator rows', () => {
    const raw =
      'Herramienta| Precio| Español ---|---|--- **CreceRank**| US$ 29| Sí Otterly| US$ 29| Limitado'
    const out = preprocessLlmMarkdownSource(raw, { aggressive: false })
    assert.match(out, /Herramienta\| Precio\| Español\n+---\|---\|---\n/)
    assert.match(out, /\*\*CreceRank\*\*\| US\$ 29\| Sí\n+Otterly\| US\$ 29\| Limitado/)
  })

  it('keeps ChatGPT pipe tables as one block (no mid-cell splits)', () => {
    const raw = `| Category | Best pick | Best for |
| --- | --- | --- |
| 🏆 Best overall | ASICS Megablast | One-shoe runners who want cushioning + speed |
| 👟 Best daily trainer | ASICS Novablast 5 | Everyday miles, easy runs, workouts |`
    const prepared = prepareLlmMarkdownForDisplay(raw, { provider: 'chatgpt' })
    assert.doesNotMatch(prepared, /Best\npick/)
    assert.doesNotMatch(prepared, /ASICS\nMegablast/)
    assert.doesNotMatch(prepared, /Novablast\n5/)
    const tables = parseLlmMarkdownBlocks(prepared).filter((b) => b.type === 'table')
    assert.equal(tables.length, 1)
    assert.equal(tables[0].header.length, 3)
    assert.equal(tables[0].rows.length, 2)
    assert.match(tables[0].header[1], /Best pick/)
    assert.match(tables[0].rows[0][1], /ASICS Megablast/)
  })

  it('keeps Copilot pipe table cells with spaces (Car accidents)', () => {
    const extracts = {
      map: [{ name: 'Lopez & Humphries', latitude: 28.04, longitude: -81.95 }],
    }
    const raw = `### Comparison

| Law Firm | Rating | Reviews | Specialty | Availability | Phone |
| --- | --- | --- | --- | --- | --- |
| Lopez & Humphries | [4.9 (108)](https://maps.google.com/?cid=1 "Rated 4.9 from 108 reviews on Google") | 108 | Car accidents | Open | (863) 251-9449 |
| Morgan & Morgan | [4.8 (200)](https://maps.google.com/?cid=2 "Rated 4.8") | 200 | Personal injury | Open | (800) 111-2222 |

Use Ctrl + scroll to zoom the map
© 2026 TomTom
[4.9 (108)](https://maps.google.com/?cid=1 "Rated 4.9")
(863) 251-9449
[Directions](https://www.bing.com/maps/directions?rtp=pos.28.04_-81.95_Lopez)
[Website](https://www.lopezandhumphries.com/?utm_source=copilot.com)`
    const prepared = prepareLlmMarkdownForDisplay(raw, { provider: 'copilot', extracts })
    assert.match(prepared, /Car accidents/)
    assert.match(prepared, /Personal injury/)
    assert.doesNotMatch(prepared, /Car\n+accidents/)
    assert.doesNotMatch(prepared, /Personal\n+injury/)
    assert.doesNotMatch(prepared, /TomTom/i)
    assert.doesNotMatch(prepared, /Ctrl \+ scroll/i)
    assert.doesNotMatch(prepared, /\[Directions\]/i)
    const tables = parseLlmMarkdownBlocks(prepared).filter((b) => b.type === 'table')
    assert.equal(tables.length, 1)
    assert.equal(tables[0].header.length, 6)
    assert.equal(tables[0].rows.length, 2)
    assert.equal(tables[0].rows[0][3], 'Car accidents')
  })

  it('keeps Copilot table links with P.A. - Title intact', () => {
    const raw = `### Comparison

| Law Firm | Rating | Reviews | Specialty | Availability | Phone |
| --- | --- | --- | --- | --- | --- |
| [Lopez & Humphries, P.A. - Car Accident Lawyers - Lakeland](https://lopezandhumphries.com) | 4.9 | 108 | Car accidents | Open | (863) 251-9449 |
| [Brooks Law Group](https://brookslawgroup.com) | 4.8 | 90 | Injury | Open | (863) 111-2222 |`
    const prepared = prepareLlmMarkdownForDisplay(raw, { provider: 'copilot', extracts: {} })
    assert.match(prepared, /P\.A\. - Car Accident/)
    assert.doesNotMatch(prepared, /P\.A\.\n+- Car/)
    assert.doesNotMatch(prepared, /P\.\s*\n+\s*A\./)
    const tables = parseLlmMarkdownBlocks(prepared).filter((b) => b.type === 'table')
    assert.equal(tables.length, 1)
    assert.equal(tables[0].rows.length, 2)
    assert.match(tables[0].rows[0][0], /Lopez & Humphries/)
    assert.match(tables[0].rows[0][3], /Car accidents/)
  })

  it('parses markdown links with optional title attributes', () => {
    const tokens = tokenizeInlineMarkdown(
      '[4.9 (108)](https://maps.google.com/?cid=1&utm_source=copilot.com "Rated 4.9 from 108 reviews")',
    )
    const link = tokens.find((t) => t.type === 'link')
    assert.equal(link?.text, 'maps.google.com')
    assert.equal(link?.title, '4.9 (108)')
    assert.match(link?.href || '', /maps\.google\.com/)
  })

  it('splits oversized glued pipe rows by separator column count', () => {
    const raw = '| A | B |\n| --- | --- |\n| 1 | 2 | 3 | 4 |'
    const blocks = parseLlmMarkdownBlocks(preprocessLlmMarkdownSource(raw, { aggressive: false }))
    const table = blocks.find((b) => b.type === 'table')
    assert.ok(table)
    assert.equal(table.rows.length, 2)
    assert.deepEqual(table.rows[0], ['1', '2'])
    assert.deepEqual(table.rows[1], ['3', '4'])
  })

  it('joins bold broken across lines before table parse', () => {
    const raw = 'Herramienta| Precio\n---|---\n**Otterly.\nAI**| US$ 29| Sí'
    const blocks = parseLlmMarkdownBlocks(preprocessLlmMarkdownSource(raw, { aggressive: false }))
    const table = blocks.find((b) => b.type === 'table')
    assert.ok(table)
    assert.match(table.rows[0][0], /Otterly\.AI/)
  })

  it('skips orphan table separator lines', () => {
    const blocks = parseLlmMarkdownBlocks('Intro\n\n---|---|---\n\nFin')
    assert.ok(!blocks.some((b) => b.type === 'p' && b.text.includes('---|---')))
  })
})

describe('splitBrandMentionParts', () => {
  it('identifies own-brand aliases and competitor brands with favicon metadata', () => {
    const parts = splitBrandMentionParts('Ranker compite con Evox y Ranker Studio.', [
      {
        name: 'Ranker',
        domain: 'ranker.com.uy',
        isOwnBrand: true,
        aliases: ['Ranker Studio'],
      },
      {
        name: 'Evox',
        domain: 'evox.com.uy',
        isOwnBrand: false,
      },
    ])
    const mentions = parts.filter((part) => part?.type === 'brand')

    assert.deepEqual(
      mentions.map(({ value, domain, isOwnBrand }) => ({ value, domain, isOwnBrand })),
      [
        { value: 'Ranker', domain: 'ranker.com.uy', isOwnBrand: true },
        { value: 'Evox', domain: 'evox.com.uy', isOwnBrand: false },
        { value: 'Ranker Studio', domain: 'ranker.com.uy', isOwnBrand: true },
      ],
    )
  })

  it('recognizes an own-brand domain when it is rendered as a link', () => {
    const brand = {
      name: 'Brooks Law Firm',
      domain: 'brookslawfirm.com',
      isOwnBrand: true,
      aliases: ['Brooks Law', 'brookslawfirm.com'],
    }
    const token = tokenizeInlineMarkdown(
      '[Brooks Law Firm](https://www.brookslawfirm.com/immigration)',
    ).find((item) => item.type === 'link')

    assert.equal(ownBrandForLink(token, [brand]), brand)
  })

  it('keeps unrelated source links out of the own-brand match', () => {
    const token = {
      type: 'link',
      text: 'example.com',
      title: 'Other law firm',
      href: 'https://example.com/article',
    }
    assert.equal(
      ownBrandForLink(token, [
        {
          name: 'Brooks Law Firm',
          domain: 'brookslawfirm.com',
          isOwnBrand: true,
        },
      ]),
      null,
    )
  })
})

describe('llmResponsePreviewHtml', () => {
  it('does not return only ellipsis for long unclosed bold', () => {
    const raw = '**' + 'Las herramientas GEO en español '.repeat(25)
    const html = llmResponsePreviewHtml(raw, { provider: 'copilot', maxLen: 240 })
    assert.ok(html.length > 3)
    assert.ok(!/^…+$/.test(html))
  })

  it('tokenizes inline code, citations and https links', () => {
    const tokens = tokenizeInlineMarkdown('See `geo` and [ok](https://crecerank.com)')
    assert.ok(tokens.some((t) => t.type === 'code'))
    assert.ok(tokens.some((t) => t.type === 'link'))
  })
})

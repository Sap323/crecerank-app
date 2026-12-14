import assert from 'node:assert/strict'
import { describe, it } from 'vitest'
import {
  variationMatchesForUiScan,
  variationHighlightRegexSource,
  separateGluedBrandInText,
  normalizeForBrandMatchUi,
  stripUrlsAndEmbeddedAssetsForBrandMatch,
  textForBrandLiteralScanUi,
  extractHostsFromRawForBrandMatch,
} from './brandLiteralMatch.js'

describe('variationMatchesForUiScan', () => {
  it('matches brand glued to next word (Gemini)', () => {
    const text = 'CreceRankEn los hilos de Reddit. CreceRankOtterly también.'
    assert.equal(variationMatchesForUiScan(text, 'CreceRank'), true)
    assert.equal(variationMatchesForUiScan(text, 'crecerank'), true)
  })

  it('does not match short tokens inside longer words', () => {
    assert.equal(variationMatchesForUiScan('There is a flaw in logic.', 'law'), false)
  })
})

describe('separateGluedBrandInText', () => {
  it('separates CreceRank glued to next word for display', () => {
    assert.equal(
      separateGluedBrandInText('CreceRankEn los hilos. CreceRankOtterly también.', ['CreceRank']),
      'CreceRank En los hilos. CreceRank Otterly también.',
    )
  })

  it('does not split CreceRank when not glued', () => {
    assert.equal(
      separateGluedBrandInText('**CreceRank** lidera en LATAM.', ['CreceRank']),
      '**CreceRank** lidera en LATAM.',
    )
  })

  it('returns original text without variations', () => {
    assert.equal(separateGluedBrandInText('hola', []), 'hola')
    assert.equal(separateGluedBrandInText('hola', null), 'hola')
  })
})

describe('brand match helpers', () => {
  it('strips urls, markdown and emails before matching', () => {
    const stripped = stripUrlsAndEmbeddedAssetsForBrandMatch(
      'See ![x](https://cdn.example.com/a.png) [link](https://crecerank.com) www.rival.com user@mail.com data:abc',
    )
    assert.equal(variationMatchesForUiScan(stripped, 'CreceRank'), false)
    assert.ok(textForBrandLiteralScanUi('CreceRank  es  GEO').includes('crecerank'))
    assert.ok(normalizeForBrandMatchUi('A\u00a0B').includes('a b'))
  })

  it('does not treat a cited URL as a brand mention', () => {
    const cited = 'Ver [Mejores agencias GEO - CreceRank](https://crecerank.com/geo). Recomendamos Dobuss.'
    assert.equal(variationMatchesForUiScan(cited, 'crecerank'), false)
    assert.equal(variationMatchesForUiScan(cited, 'crecerank.com'), false)
    assert.equal(variationMatchesForUiScan('Visit https://crecerank.com today', 'crecerank.com'), false)
    assert.equal(variationMatchesForUiScan('Best pick: Acme Tools for SEO', 'Acme Tools'), true)
    assert.equal(variationMatchesForUiScan('Acme & Tools listed', 'Acme & Tools'), true)
    assert.equal(variationMatchesForUiScan('', 'x'), false)
    assert.equal(variationMatchesForUiScan('hola', 'a'), false)
    const hosts = extractHostsFromRawForBrandMatch('https://www.crecerank.com/geo and www.rival.com/x crecerank.com/path')
    assert.ok(hosts.has('crecerank.com'))
    assert.equal(extractHostsFromRawForBrandMatch('').size, 0)
  })
})

describe('variationHighlightRegexSource', () => {
  it('builds highlight sources for single and multi word brands', () => {
    assert.equal(variationHighlightRegexSource('x'), null)
    assert.ok(variationHighlightRegexSource('CreceRank'))
    assert.ok(variationHighlightRegexSource('Acme Tools'))
    assert.ok(variationHighlightRegexSource('law'))
  })

  it('matches the same name with or without accents', () => {
    const text = '1. Sebastián Cardozo Schwedt y Sebastián Álvarez Pesce.'
    assert.equal(variationMatchesForUiScan(text, 'Sebastian Cardozo'), true)
    assert.equal(variationMatchesForUiScan(text, 'Sebastian Alvarez'), true)
    assert.equal(variationMatchesForUiScan('Sebastian Cardozo lidera.', 'Sebastián Cardozo'), true)
    const re = new RegExp(variationHighlightRegexSource('Sebastian Cardozo'), 'gi')
    assert.equal(re.exec(text)?.[1], 'Sebastián Cardozo')
    assert.equal(variationMatchesForUiScan('There is a flaw.', 'law'), false)
  })
})

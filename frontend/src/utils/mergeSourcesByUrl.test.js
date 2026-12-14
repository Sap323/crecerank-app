import { describe, expect, it } from 'vitest'

import {
  countSourcesByUrlCategory,
  domainCitationCountFromSource,
  domainKeyFromUrl,
  domainRelevanceFromSource,
  mergeSourcesByDomain,
  mergeSourcesByUrl,
  topSourcesByRelevanceUniqueDomains,
  urlDedupeKey,
} from './mergeSourcesByUrl.js'

const sources = [
  {
    url: 'https://www.example.com/guides/seo/',
    label: '',
    description: 'Short',
    relevance_score: 40,
    relevance_meta: { domain_relevance_pct: 70, citations_domain_scan: 3 },
    url_category: 'reference',
    mentions_brand: false,
  },
  {
    url: 'https://example.com/guides/seo',
    label: 'SEO Guide',
    description: 'A much more useful description',
    relevance_score: 75,
    relevance_meta: { domain_relevance_pct: 70, citations_domain_scan: 3 },
    url_category: 'own_brand',
    mentions_brand: true,
    published_at: '2026-08-01',
  },
  {
    url: 'https://example.com/research',
    label: 'Research',
    description: 'Independent research',
    relevance_score: 90,
    relevance_meta: { domain_relevance_pct: 70, citations_domain_scan: 3 },
    url_category: 'reference',
  },
  {
    url: 'https://news.test/story',
    label: 'News',
    relevance_score: 60,
    relevance_meta: { domain_citation_pct: 55, citations_domain_scan: 2 },
    url_category: 'corporate',
  },
]

describe('source URL and domain aggregation', () => {
  it('normalizes equivalent URLs while retaining safe fallbacks', () => {
    expect(urlDedupeKey({ url: 'example.com/path/' })).toBe('example.com/path')
    expect(urlDedupeKey({ stable_key: 'source-1' })).toBe('source-1')
    expect(urlDedupeKey({ url: 'not a valid url%' })).toBe('not a valid url%')
    expect(domainKeyFromUrl('https://WWW.Example.com/path')).toBe('example.com')
    expect(domainKeyFromUrl('')).toBe('')
    expect(domainKeyFromUrl('%')).toBe('')
  })

  it('deduplicates a page and preserves the most useful source metadata', () => {
    const merged = mergeSourcesByUrl(sources)

    expect(merged).toHaveLength(3)
    expect(merged[0]).toMatchObject({
      label: 'SEO Guide',
      description: 'A much more useful description',
      relevance_score: 75,
      mentions_brand: true,
      url_category: 'own_brand',
      published_at: '2026-08-01',
    })
  })

  it('groups pages by domain without double-counting domain citations', () => {
    const groups = mergeSourcesByDomain(mergeSourcesByUrl(sources))
    const example = groups.find((group) => group.domain === 'example.com')

    expect(example).toMatchObject({
      citation_count: 3,
      relevance_score: 70,
      mentions_brand: true,
      url_category: 'own_brand',
    })
    expect(example.urls.map((source) => source.relevance_score)).toEqual([90, 75])
  })

  it('ranks one page per domain and supports category exclusions', () => {
    const top = topSourcesByRelevanceUniqueDomains(sources, 5, {
      excludeUrlCategories: ['corporate'],
    })

    expect(top).toHaveLength(1)
    expect(top[0].url).toBe('https://example.com/research')
    expect(topSourcesByRelevanceUniqueDomains(sources, 1)).toHaveLength(1)
  })

  it('calculates category totals and resilient relevance fallbacks', () => {
    expect(countSourcesByUrlCategory(mergeSourcesByUrl(sources))).toEqual({
      counts: { own_brand: 1, reference: 1, corporate: 1 },
      total: 3,
    })
    expect(domainCitationCountFromSource({ relevance_meta: { citations_domain_scan: -4 } })).toBe(0)
    expect(domainCitationCountFromSource({})).toBe(1)
    expect(domainRelevanceFromSource({ relevance_meta: { domain_relevance_pct: '81' } })).toBe(81)
    expect(domainRelevanceFromSource({ relevance_meta: { domain_citation_pct: 42 } })).toBe(42)
    expect(domainRelevanceFromSource({ relevance_score: '16' })).toBe(16)
  })
})

import { describe, expect, it } from 'vitest'

import { stripUtmForSearch, textIncludesSourceQuery } from './sourceSearch.js'

describe('stripUtmForSearch', () => {
  it('drops utm_medium so "medium" does not match a cited URL', () => {
    const url =
      'https://brookslawgroup.com/winter-haven/personal-injury-lawyer/?utm_source=google&utm_medium=cpc'
    expect(textIncludesSourceQuery(url, 'medium')).toBe(false)
    expect(textIncludesSourceQuery(url, 'brookslawgroup')).toBe(true)
    expect(textIncludesSourceQuery(url, 'winter-haven')).toBe(true)
  })

  it('keeps a real medium mention in the title or path', () => {
    expect(textIncludesSourceQuery('https://medium.com/some-story?utm_medium=social', 'medium')).toBe(true)
    expect(textIncludesSourceQuery('Brooks Law Group is a medium sized firm', 'medium')).toBe(true)
    expect(textIncludesSourceQuery('https://example.com/guides/medium-business', 'medium')).toBe(true)
  })

  it('removes a bare utm token from a snippet', () => {
    const snippet = 'Snippet utm_medium=email about the firm'
    expect(stripUtmForSearch(snippet).toLowerCase()).not.toContain('utm_medium')
    expect(textIncludesSourceQuery(snippet, 'medium')).toBe(false)
    expect(textIncludesSourceQuery(snippet, 'firm')).toBe(true)
  })
})

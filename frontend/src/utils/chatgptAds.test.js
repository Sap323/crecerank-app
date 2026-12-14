import assert from 'node:assert/strict'
import { describe, it } from 'vitest'
import {
  chatgptAdsForDisplay,
  chatgptAdsFromExtracts,
  chatgptAdsWereShown,
} from './chatgptAds.js'

const sampleAds = [
  {
    brand: { name: 'Acme Shoes', url: 'https://acme.example' },
    cards: [{ title: 'A', body: 'B', url: 'https://acme.example/a' }],
    visibility: 'allowed',
    adsResponseIndex: 0,
    rendered: true,
  },
  {
    brand: { name: 'Other', url: 'https://other.example' },
    cards: [{ title: 'X', body: 'Y', url: 'https://other.example/x' }],
    visibility: 'allowed',
    adsResponseIndex: 1,
    rendered: false,
  },
]

describe('chatgptAds', () => {
  it('detects shown ads via rendered=true', () => {
    assert.equal(chatgptAdsWereShown({ ads: sampleAds }), true)
    assert.equal(chatgptAdsForDisplay({ ads: sampleAds }).length, 1)
    assert.equal(chatgptAdsForDisplay({ ads: sampleAds })[0].brand.name, 'Acme Shoes')
  })

  it('ignores hidden and non-rendered when rendered flag present', () => {
    const ads = [
      { brand: { name: 'H' }, cards: [], visibility: 'hidden', rendered: true },
      { brand: { name: 'S' }, cards: [], visibility: 'allowed', rendered: false },
    ]
    assert.equal(chatgptAdsWereShown({ ads }), false)
    // Detail modal still shows served non-hidden brands when none are rendered=true
    assert.equal(chatgptAdsForDisplay({ ads }).length, 1)
    assert.equal(chatgptAdsForDisplay({ ads })[0].brand.name, 'S')
  })

  it('falls back to brand presence when rendered is missing', () => {
    const ads = [{ brand: { name: 'Legacy', url: 'https://x.example' }, cards: [] }]
    assert.equal(chatgptAdsWereShown({ ads }), true)
    assert.equal(chatgptAdsFromExtracts({ ads }).length, 1)
  })

  it('returns false for empty extracts', () => {
    assert.equal(chatgptAdsWereShown(null), false)
    assert.equal(chatgptAdsWereShown({}), false)
    assert.deepEqual(chatgptAdsForDisplay({ ads: [] }), [])
  })
})

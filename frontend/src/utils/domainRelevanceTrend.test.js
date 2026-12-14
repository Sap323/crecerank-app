import { describe, expect, it } from 'vitest'
import { domainMetricTrend, metricValue } from './domainRelevanceTrend.js'

const scans = [
  { domains: { 'reddit.com': { citations: 8, url_count: 2, domain_relevance_pct: 50 } } },
  { domains: { 'reddit.com': { citations: 20, url_count: 5, domain_relevance_pct: 100 } } },
]

describe('domainMetricTrend', () => {
  it('counts citations vs urls independently', () => {
    expect(metricValue(scans[1].domains['reddit.com'], 'citations')).toBe(20)
    expect(metricValue(scans[1].domains['reddit.com'], 'urls')).toBe(5)
  })

  it('marks rising and falling series from first to last scan', () => {
    expect(domainMetricTrend(scans, 'reddit.com', 'citations')).toBe('up')
    expect(
      domainMetricTrend(
        [{ domains: { 'g2.com': { citations: 16 } } }, { domains: { 'g2.com': { citations: 10 } } }],
        'g2.com',
        'citations',
      ),
    ).toBe('down')
    expect(domainMetricTrend(scans.slice(0, 1), 'reddit.com', 'citations')).toBe('flat')
  })
})

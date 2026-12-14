import { describe, expect, it } from 'vitest'
import { attributeSignup, buildSignupSources, classifyChannel } from './signupSources.js'

describe('signupSources', () => {
  it('keeps a real ad UTM from the database', () => {
    const row = attributeSignup(
      { email: 'a@x.com', utm_source: 'google', utm_medium: 'cpc', created_at: '2026-10-01' },
      { email: 'a@x.com', source: 'facebook', medium: 'paid' },
    )
    expect(row.source).toBe('google')
    expect(row.channel).toBe('google_ads')
    expect(row.origin).toBe('bd')
  })

  it('skips the website CTA and uses PostHog ads instead', () => {
    const row = attributeSignup(
      { email: 'a@x.com', utm_source: 'crecerank', utm_medium: 'web' },
      { email: 'a@x.com', source: 'facebook', medium: 'paid' },
    )
    expect(row.source).toBe('facebook')
    expect(row.channel).toBe('meta_ads')
    expect(row.origin).toBe('posthog')
  })

  it('does not treat app.crecerank.com as an origin', () => {
    const row = attributeSignup({
      email: 'a@x.com',
      utm_source: 'crecerank',
      utm_medium: 'web',
      referrer: 'https://app.crecerank.com/signup',
    })
    expect(row.channel).toBe('sitio_web')
  })

  it('falls back to an external referrer', () => {
    const fromRef = attributeSignup({ email: 'a@x.com', referrer: 'https://www.linkedin.com/in/x' })
    expect(fromRef.source).toBe('linkedin.com')
    expect(fromRef.origin).toBe('referrer')
    expect(fromRef.channel).toBe('referral')
  })

  it('groups signups and GA4 into Meta Ads and Google Ads', () => {
    const out = buildSignupSources(
      [
        { email: 'a@x.com', utm_source: 'google', utm_medium: 'cpc', created_at: '2026-10-01' },
        { email: 'b@x.com', utm_source: 'crecerank', utm_medium: 'web', created_at: '2026-10-01' },
      ],
      [{ email: 'b@x.com', source: 'facebook', medium: 'paid' }],
      [],
      [
        { channel: 'Paid Search', sessions: 153, leads: 0 },
        { channel: 'Paid Social', sessions: 354, leads: 0 },
      ],
    )
    const byChannel = Object.fromEntries(out.summary.map((row) => [row.channel, row]))
    expect(byChannel.google_ads.signups).toBe(1)
    expect(byChannel.google_ads.ga4Sessions).toBe(153)
    expect(byChannel.meta_ads.signups).toBe(1)
    expect(byChannel.meta_ads.ga4Sessions).toBe(354)
    expect(byChannel.sitio_web).toBeUndefined()
  })

  it('maps paid google and meta source/medium to ads channels', () => {
    expect(classifyChannel({ source: 'google', medium: 'cpc' })).toBe('google_ads')
    expect(classifyChannel({ source: 'facebook', medium: 'paid' })).toBe('meta_ads')
    expect(classifyChannel({ source: 'crecerank', medium: 'web' })).toBe('sitio_web')
  })
})

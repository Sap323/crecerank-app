// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { captureReferral, getReferralCode } from './referralCapture.js'

const KEY = 'crece.referral.v1'

describe('referralCapture', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('keeps the first ref for 30 days', () => {
    const first = captureReferral({ search: '?ref=agencia-x' })
    expect(first).toEqual({ code: 'agencia-x', counted: true })
    const second = captureReferral({ search: '?ref=otro-link' })
    expect(second).toEqual({ code: 'agencia-x', counted: false })
    expect(getReferralCode()).toBe('agencia-x')
  })

  it('replaces an expired ref', () => {
    localStorage.setItem(KEY, JSON.stringify({ code: 'viejo-link', at: Date.now() - 31 * 24 * 60 * 60 * 1000 }))
    const next = captureReferral({ search: '?ref=nuevo-link' })
    expect(next).toEqual({ code: 'nuevo-link', counted: true })
    expect(getReferralCode()).toBe('nuevo-link')
  })

  it('ignores an invalid ref', () => {
    expect(captureReferral({ search: '?ref=A' }).counted).toBe(false)
    expect(getReferralCode()).toBe('')
  })
})

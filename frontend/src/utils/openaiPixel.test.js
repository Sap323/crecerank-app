// @vitest-environment jsdom
import assert from 'node:assert/strict'
import { afterEach, beforeEach, describe, test, vi } from 'vitest'

import {
  __resetOpenAiPixelForTests,
  getOpenAiPixelIdFromEnv,
  initOpenAiPixel,
  readOpenAiCookies,
  trackRegistrationCompleted,
} from './openaiPixel.js'

const INIT_KEY = '__creceOpenAiPixelInit'
const SCRIPT_ID = 'crece-oaiq-js'

function queued() {
  return (window.oaiq?.q || []).map((args) => Array.from(args))
}

function measures() {
  return queued().filter((a) => a[0] === 'measure')
}

function resetDom() {
  window[INIT_KEY] = undefined
  delete window.oaiq
  document.getElementById(SCRIPT_ID)?.remove()
  document.cookie
    .split(';')
    .map((c) => c.split('=')[0].trim())
    .filter(Boolean)
    .forEach((name) => {
      document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`
    })
}

beforeEach(() => {
  resetDom()
  sessionStorage.clear()
  __resetOpenAiPixelForTests()
})

afterEach(() => {
  resetDom()
  sessionStorage.clear()
  vi.unstubAllEnvs()
})

describe('openaiPixel', () => {
  test('default pixel id is the one configured in PixelYourSite, env can override', () => {
    vi.stubEnv('VITE_PUBLIC_OPENAI_ADS_PIXEL_ID', '')
    assert.equal(getOpenAiPixelIdFromEnv(), '')
    assert.equal(initOpenAiPixel(), true)
    assert.equal(window[INIT_KEY], 'NqrsnGQP2iuqYiCjzFcBP1')
    assert.deepEqual(queued()[0], ['init', { pixelId: 'NqrsnGQP2iuqYiCjzFcBP1' }])
  })

  test('init runs once: no duplicate script nor duplicate init call', () => {
    assert.equal(initOpenAiPixel('PIX1'), true)
    assert.equal(initOpenAiPixel('PIX1'), true)
    assert.equal(initOpenAiPixel(), true)
    assert.equal(document.querySelectorAll(`#${SCRIPT_ID}`).length, 1)
    assert.equal(document.getElementById(SCRIPT_ID).src, 'https://bzrcdn.openai.com/sdk/oaiq.min.js')
    assert.equal(queued().filter((a) => a[0] === 'init').length, 1)
  })

  test('init does not emit registration_completed', () => {
    initOpenAiPixel('PIX1')
    assert.equal(measures().length, 0)
  })

  test('registration_completed needs the server event id', () => {
    initOpenAiPixel('PIX1')
    assert.equal(trackRegistrationCompleted(), false)
    assert.equal(trackRegistrationCompleted({ eventId: '' }), false)
    assert.equal(trackRegistrationCompleted({ eventId: null }), false)
    assert.equal(measures().length, 0)
  })

  test('fires once per event id with the official customer_action shape', () => {
    initOpenAiPixel('PIX1')
    assert.equal(trackRegistrationCompleted({ eventId: 'signup_user-1' }), true)
    assert.equal(trackRegistrationCompleted({ eventId: 'signup_user-1' }), false)
    assert.equal(trackRegistrationCompleted({ eventId: ' signup_user-1 ' }), false)
    const m = measures()
    assert.equal(m.length, 1)
    assert.deepEqual(m[0], [
      'measure',
      'registration_completed',
      { type: 'customer_action' },
      { event_id: 'signup_user-1' },
    ])
  })

  test('does not fire again after a reload of the success page (sessionStorage guard)', () => {
    initOpenAiPixel('PIX1')
    assert.equal(trackRegistrationCompleted({ eventId: 'signup_user-2' }), true)
    // Simula recarga: se pierde la memoria del módulo y el stub del SDK, queda sessionStorage.
    __resetOpenAiPixelForTests()
    window[INIT_KEY] = undefined
    delete window.oaiq
    initOpenAiPixel('PIX1')
    assert.equal(trackRegistrationCompleted({ eventId: 'signup_user-2' }), false)
    assert.equal(measures().length, 0)
  })

  test('a different account (different id) does fire', () => {
    initOpenAiPixel('PIX1')
    assert.equal(trackRegistrationCompleted({ eventId: 'signup_a' }), true)
    assert.equal(trackRegistrationCompleted({ eventId: 'signup_b' }), true)
    assert.equal(measures().length, 2)
  })

  test('initialises lazily if the pixel was not booted yet', () => {
    assert.equal(window.oaiq, undefined)
    assert.equal(trackRegistrationCompleted({ eventId: 'signup_lazy' }), true)
    assert.equal(queued()[0][0], 'init')
    assert.equal(measures().length, 1)
  })

  test('reads the pixel cookies __oppref / __obref', () => {
    assert.deepEqual(readOpenAiCookies(), { oppref: '', obref: '' })
    document.cookie = '__oppref=oppref_abc; path=/'
    document.cookie = '__obref=123e4567-e89b-42d3-a456-426614174000; path=/'
    assert.deepEqual(readOpenAiCookies(), {
      oppref: 'oppref_abc',
      obref: '123e4567-e89b-42d3-a456-426614174000',
    })
  })
})

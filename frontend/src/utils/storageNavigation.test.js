// @vitest-environment jsdom
import assert from 'node:assert/strict'
import { afterEach, beforeEach, describe, test, vi } from 'vitest'

import {
  ONBOARDING_DASHBOARD_KEY,
  ONBOARDING_POST_REGISTRATION_KEY,
  ONBOARDING_RESET_EVENT,
  ONBOARDING_SETUP_LEGACY_KEY,
  ONBOARDING_SETUP_STEP1A_URL_KEY,
  ONBOARDING_SETUP_STEP1B_KW_KEY,
  ONBOARDING_SETUP_STEP1_MERGED_KEY,
  ONBOARDING_SETUP_STEP2_KEY,
  clearAllOnboardingFlags,
  clearSimPostRegPreviewDismissed,
  notifyOnboardingReset,
  readOnboardingDone,
  readPostRegistrationOnboardingDone,
  readSetupStep1TourDone,
  readSetupStep2TourDone,
  readSimPostRegPreviewDismissed,
  resetAllOnboarding,
  restartDashboardTourFromStorage,
  writeOnboardingDone,
  writePostRegistrationOnboardingDone,
  writeSimPostRegPreviewDismissed,
} from './onboardingStorage.js'
import {
  mergeAppendPending,
  readAppendPending,
  writeAppendPending,
} from './appendPendingStorage.js'
import {
  clearPersistedSources,
  readPersistedSources,
  writePersistedSources,
} from './sourcesPanelPersist.js'
import { brandSwitcherAfterPickPath } from './brandSwitcherPath.js'
import { isFirstTimeSetupPath } from './firstTimeSetupPath.js'
import { parseProfileTabFromSearchParams, profilePaymentsPath } from './profilePaymentsNav.js'
import { setupPathOrTrialPayments } from './trialScanNav.js'
import { scrollAppMainToTop } from './scrollAppMain.js'

function memoryStorage() {
  const data = new Map()
  return {
    get length() {
      return data.size
    },
    clear: () => data.clear(),
    getItem: (key) => data.get(String(key)) ?? null,
    key: (index) => [...data.keys()][index] ?? null,
    removeItem: (key) => data.delete(String(key)),
    setItem: (key, value) => data.set(String(key), String(value)),
  }
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('onboarding storage', () => {
  test('persists setup milestones and honors legacy migrations', () => {
    assert.equal(readOnboardingDone(ONBOARDING_DASHBOARD_KEY), false)
    writeOnboardingDone(ONBOARDING_DASHBOARD_KEY)
    assert.equal(readOnboardingDone(ONBOARDING_DASHBOARD_KEY), true)

    localStorage.setItem(ONBOARDING_SETUP_STEP1A_URL_KEY, '1')
    assert.equal(readSetupStep1TourDone(), false)
    localStorage.setItem(ONBOARDING_SETUP_STEP1B_KW_KEY, '1')
    assert.equal(readSetupStep1TourDone(), true)

    localStorage.clear()
    localStorage.setItem(ONBOARDING_SETUP_LEGACY_KEY, '1')
    assert.equal(readSetupStep1TourDone(), true)
    assert.equal(readSetupStep2TourDone(), true)

    localStorage.clear()
    localStorage.setItem(ONBOARDING_SETUP_STEP1_MERGED_KEY, '1')
    localStorage.setItem(ONBOARDING_SETUP_STEP2_KEY, '1')
    assert.equal(readSetupStep1TourDone(), true)
    assert.equal(readSetupStep2TourDone(), true)
  })

  test('scopes post-registration completion by trimmed user id', () => {
    writePostRegistrationOnboardingDone(' user-42 ')
    writePostRegistrationOnboardingDone(null)

    assert.equal(readPostRegistrationOnboardingDone('user-42'), true)
    assert.equal(readPostRegistrationOnboardingDone('other-user'), false)
    assert.equal(readPostRegistrationOnboardingDone(''), true)
    assert.equal(localStorage.getItem(`${ONBOARDING_POST_REGISTRATION_KEY}.user-42`), '1')
  })

  test('clears only CreceRank onboarding flags and session preview state', () => {
    localStorage.setItem(ONBOARDING_DASHBOARD_KEY, '1')
    localStorage.setItem(`${ONBOARDING_POST_REGISTRATION_KEY}.a`, '1')
    localStorage.setItem('unrelated', 'keep')
    writeSimPostRegPreviewDismissed()

    assert.equal(readSimPostRegPreviewDismissed(), true)
    clearSimPostRegPreviewDismissed()
    clearAllOnboardingFlags()

    assert.equal(readSimPostRegPreviewDismissed(), false)
    assert.equal(localStorage.getItem(ONBOARDING_DASHBOARD_KEY), null)
    assert.equal(localStorage.getItem(`${ONBOARDING_POST_REGISTRATION_KEY}.a`), null)
    assert.equal(localStorage.getItem('unrelated'), 'keep')
  })

  test('dispatches reset events for dashboard-only and full resets', () => {
    const dispatchEvent = vi.spyOn(window, 'dispatchEvent')
    localStorage.setItem(ONBOARDING_DASHBOARD_KEY, '1')
    localStorage.setItem(ONBOARDING_SETUP_STEP2_KEY, '1')

    restartDashboardTourFromStorage()
    assert.equal(localStorage.getItem(ONBOARDING_DASHBOARD_KEY), null)
    assert.equal(localStorage.getItem(ONBOARDING_SETUP_STEP2_KEY), '1')

    resetAllOnboarding()
    notifyOnboardingReset()
    assert.equal(dispatchEvent.mock.calls.length, 3)
    assert.equal(dispatchEvent.mock.calls[0][0].type, ONBOARDING_RESET_EVENT)
  })

  test('fails safely when browser storage is unavailable', () => {
    const denied = {
      getItem: () => {
        throw new Error('denied')
      },
      setItem: () => {
        throw new Error('denied')
      },
      removeItem: () => {
        throw new Error('denied')
      },
    }
    vi.stubGlobal('localStorage', denied)
    vi.stubGlobal('sessionStorage', denied)

    assert.equal(readOnboardingDone('key'), true)
    assert.doesNotThrow(() => writeOnboardingDone('key'))
    assert.equal(readSimPostRegPreviewDismissed(), false)
    assert.doesNotThrow(writeSimPostRegPreviewDismissed)
    assert.doesNotThrow(clearSimPostRegPreviewDismissed)
  })
})

describe('pending prompt and source storage', () => {
  test('merges appended prompts by id and drops invalid records', () => {
    writeAppendPending(' scan-7 ', [
      { prompt_id: 1, prompt_text: '¿Qué es CreceRank?' },
      { prompt_text: 'missing id' },
    ])
    mergeAppendPending('scan-7', [
      { prompt_id: 1, prompt_text: '¿Cómo funciona CreceRank?' },
      { prompt_id: '2', prompt_text: 'Mejores herramientas GEO' },
    ])

    assert.deepEqual(readAppendPending('scan-7'), [
      { prompt_id: 1, prompt_text: '¿Cómo funciona CreceRank?' },
      { prompt_id: '2', prompt_text: 'Mejores herramientas GEO' },
    ])

    writeAppendPending('scan-7', [])
    assert.deepEqual(readAppendPending('scan-7'), [])
    assert.deepEqual(readAppendPending(''), [])
  })

  test('ignores malformed pending JSON and unexpected payload shapes', () => {
    sessionStorage.setItem('crece_append_pending_v1:bad', '{not-json')
    sessionStorage.setItem('crece_append_pending_v1:shape', JSON.stringify({ items: {} }))
    assert.deepEqual(readAppendPending('bad'), [])
    assert.deepEqual(readAppendPending('shape'), [])
  })

  test('persists source snapshots by scan and provider selection', () => {
    const sources = { scan_id: 'scan-7', sources: [{ url: 'https://crecerank.com' }] }
    writePersistedSources('scan-7', ' token-a ', sources, 'chatgpt')

    assert.deepEqual(readPersistedSources('scan-7', 'token-a', 'chatgpt'), sources)
    assert.equal(readPersistedSources('scan-7', 'stale-token', 'chatgpt'), null)
    assert.equal(readPersistedSources('scan-7', 'token-a', 'gemini'), null)

    writePersistedSources(null, null, { latest: true })
    assert.deepEqual(readPersistedSources(undefined), { latest: true })
  })

  test('clears one provider, one scan, or every persisted source snapshot', () => {
    writePersistedSources('scan-a', 'v1', { provider: 'chatgpt' }, 'chatgpt')
    writePersistedSources('scan-a', 'v1', { provider: 'gemini' }, 'gemini')
    writePersistedSources('scan-b', 'v1', { provider: 'chatgpt' }, 'chatgpt')
    sessionStorage.setItem('unrelated', 'keep')

    clearPersistedSources('scan-a', 'chatgpt')
    assert.equal(readPersistedSources('scan-a', 'v1', 'chatgpt'), null)
    assert.ok(readPersistedSources('scan-a', 'v1', 'gemini'))

    clearPersistedSources('scan-a')
    assert.equal(readPersistedSources('scan-a', 'v1', 'gemini'), null)
    assert.ok(readPersistedSources('scan-b', 'v1', 'chatgpt'))

    clearPersistedSources()
    assert.equal(readPersistedSources('scan-b', 'v1', 'chatgpt'), null)
    assert.equal(sessionStorage.getItem('unrelated'), 'keep')
  })
})

describe('navigation helpers', () => {
  test('keeps prompt users in prompt context after switching brands', () => {
    assert.equal(brandSwitcherAfterPickPath('/prompts/p/123'), '/prompts')
    assert.equal(brandSwitcherAfterPickPath('/prompts/archived'), '/prompts')
    assert.equal(brandSwitcherAfterPickPath('/fuentes'), '/dashboard')
    assert.equal(brandSwitcherAfterPickPath(), '/dashboard')
  })

  test('recognizes only first-time setup routes', () => {
    for (const path of ['/setup', '/setup/providers', '/marcas/nueva', '/invitacion-marca']) {
      assert.equal(isFirstTimeSetupPath(path), true)
    }
    assert.equal(isFirstTimeSetupPath('/dashboard'), false)
    assert.equal(isFirstTimeSetupPath(''), false)
  })

  test('builds and parses profile payment tabs', () => {
    assert.equal(profilePaymentsPath(), '/perfil?tab=pagos')
    assert.equal(
      profilePaymentsPath({ reason: 'trial second scan' }),
      '/perfil?tab=pagos&reason=trial+second+scan',
    )
    assert.equal(parseProfileTabFromSearchParams(new URLSearchParams('tab=mcp')), 'mcp')
    assert.equal(parseProfileTabFromSearchParams(new URLSearchParams('tab=extras')), 'cuenta')
    assert.equal(parseProfileTabFromSearchParams(new URLSearchParams('tab= HISTORICO ')), 'historico')
    assert.equal(parseProfileTabFromSearchParams(new URLSearchParams('tab=admin')), null)
    assert.equal(parseProfileTabFromSearchParams(), null)
  })

  test('routes blocked web trials to payments but native accounts to setup', () => {
    assert.equal(setupPathOrTrialPayments({ trial_extra_scan_blocked: true }), '/perfil?tab=pagos&reason=trial_second_scan')
    assert.equal(
      setupPathOrTrialPayments({ native_app_free: true, trial_extra_scan_blocked: true }),
      '/setup',
    )
    assert.equal(setupPathOrTrialPayments(null), '/setup')
  })

  test('scrolls the application container with requested behavior', () => {
    const scrollTo = vi.fn()
    vi.stubGlobal('document', {
      getElementById: vi.fn(() => ({ scrollTo })),
    })
    scrollAppMainToTop('smooth')
    assert.deepEqual(scrollTo.mock.calls[0][0], { top: 0, left: 0, behavior: 'smooth' })

    document.getElementById.mockReturnValue(null)
    assert.doesNotThrow(() => scrollAppMainToTop())
  })
})

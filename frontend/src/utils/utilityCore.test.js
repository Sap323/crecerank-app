import assert from 'node:assert/strict'
import { afterEach, describe, test, vi } from 'vitest'

import { ADMIN_SCAN_PROVIDER_IDS, canFilterAnalysisProviders, defaultAdminScanProviderSelection, isAdminPlanUser, normalizeRunsPerLlm } from './adminScanProviders.js'
import { brandDisplayLabel } from './brandDisplayLabel.js'
import { svgPointTooltipStyle } from './chartTooltip.js'
import { cloroExtrasTableCell, cloroExtrasTableLabels, nonemptyBlockCount } from './cloroExtractsSummary.js'
import { buildCompetitorRows, domainFromBrandUrl } from './competitors.js'
import { sourceUrlWithUtm } from './sourceLinks.js'
import { highlightMentions, plainPreview } from './promptTable.js'
import {
  formatGlobalRelevanceTooltip,
  formatPromptRelevanceTooltip,
  RELEVANCE_GLOBAL_EXPLAINER,
  RELEVANCE_PROMPT_EXPLAINER,
} from './relevanceTooltip.js'
import { analysisProviderCacheKey, normalizeAnalysisProviders } from './analysisProviderCacheKey.js'
import {
  billingPersonProps,
  captureBillingCheckoutClosed,
  captureBillingCheckoutStarted,
  captureBillingCheckoutSuccess,
  captureBillingPageViewed,
  captureBillingPurchaseClicked,
  flushPosthog,
} from './posthogBilling.js'
import { mergePosthogAdminConfig, posthogPersonUrl, posthogPersonsSearchUrl } from './posthogAdminLink.js'
import {
  capturePosthogOnce,
  identifyCreceUser,
  identifyCreceUserByEmail,
} from './posthogUser.js'
import { attributionFromLocation, mergeAttribution } from './signupAttribution.js'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('brand and competitor presentation', () => {
  test('chooses the best available brand label', () => {
    assert.equal(brandDisplayLabel(null), '')
    assert.equal(brandDisplayLabel({ display_name: ' CreceRank ' }), 'CreceRank')
    assert.equal(brandDisplayLabel({ official_name: 'Crece Rank SAS' }), 'Crece Rank SAS')
    assert.equal(brandDisplayLabel({ variations: [{ variation: '' }, { variation: 'Crece' }] }), 'Crece')
    assert.equal(brandDisplayLabel({ url: 'https://mi-agencia.com.ar' }), 'Mi Agencia')
    assert.equal(brandDisplayLabel({ url: 'not a url' }), 'not a url')
  })

  test('normalizes domains, deduplicates icons, and sorts competitor rankings', () => {
    const rows = buildCompetitorRows(
      {
        brand_url: 'https://www.crecerank.com',
        competitors: [
          { name: 'CreceRank', visibility_pct: 55, domain_rating: '42', is_own_brand: true },
          { name: 'rival.com', visibility_pct: 70, domain: 'www.rival.com' },
          { name: 'Rival duplicate', visibility_pct: 20, domain: 'rival.com' },
          { name: 'Unknown Agency', visibility_pct: null, domain_rating: 'bad' },
        ],
      },
      'visibility',
      true,
    )
    assert.deepEqual(rows.map((r) => r.name), ['rival.com', 'CreceRank', 'Rival duplicate', 'Unknown Agency'])
    assert.equal(rows[0].domain, 'rival.com')
    assert.equal(rows[1].domain, 'crecerank.com')
    assert.equal(rows[2].domain, null)
    assert.equal(rows[1].domain_rating, 42)
    assert.equal(rows[3].domain_rating, null)
    assert.deepEqual(rows.map((r) => r.rank), [1, 2, 3, 4])
  })

  test('creates an own-brand fallback row and handles invalid inputs', () => {
    assert.deepEqual(buildCompetitorRows({}, 'visibility', true), [])
    const [row] = buildCompetitorRows(
      { visibility_pct: 33, brand_display_name: 'Acme', summary: { brand_url: 'acme.es' } },
      'name',
      false,
    )
    assert.equal(row.name, 'Acme')
    assert.equal(row.domain, 'acme.es')
    assert.equal(domainFromBrandUrl('www.example.org/path'), 'example.org')
    assert.equal(domainFromBrandUrl('://bad'), null)
    assert.equal(domainFromBrandUrl(null), null)
  })
})

describe('source links and prompt rendering', () => {
  test('adds attribution without overwriting or duplicating existing parameters', () => {
    const attributed = new URL(sourceUrlWithUtm('example.com/article?q=geo'))
    assert.equal(attributed.protocol, 'https:')
    assert.equal(attributed.searchParams.get('q'), 'geo')
    assert.equal(attributed.searchParams.get('utm_source'), 'crecerank.com')
    assert.equal(
      new URL(sourceUrlWithUtm('https://example.com/?utm_source=CRECERANK.COM')).searchParams.get('utm_source'),
      'CRECERANK.COM',
    )
    assert.equal(sourceUrlWithUtm('javascript:alert(1)'), 'javascript:alert(1)')
    assert.equal(sourceUrlWithUtm('#sources'), '#sources')
    assert.equal(sourceUrlWithUtm(''), '#')
    assert.equal(sourceUrlWithUtm('http://%'), 'http://%')
  })

  test('escapes response HTML before highlighting literal brand mentions', () => {
    const html = highlightMentions('<b>CreceRank & Acme</b>', ['CreceRank', 'Acme'])
    assert.ok(html.includes('&lt;b&gt;'))
    assert.ok(html.includes('&amp;'))
    assert.equal((html.match(/<mark/g) || []).length, 2)
    assert.ok(html.includes('bg-crece-mint-soft'))
    assert.equal(highlightMentions('<script>', []), '&lt;script&gt;')
  })

  test('creates compact plain-text previews', () => {
    assert.equal(plainPreview(' \n CreceRank   mide GEO \t '), 'CreceRank mide GEO')
    assert.equal(plainPreview('abcdef', 4), 'abcd…')
    assert.equal(plainPreview(''), '—')
  })
})

describe('small display helpers', () => {
  test('positions chart tooltips safely at both edges', () => {
    assert.equal(svgPointTooltipStyle(5, 20, 100, 100).transform, 'translate(0%, calc(-100% - 14px))')
    assert.equal(svgPointTooltipStyle(50, 20, 100, 100, 8).transform, 'translate(-50%, calc(-100% - 8px))')
    assert.equal(svgPointTooltipStyle(90, 20, 100, 100).transform, 'translate(-100%, calc(-100% - 14px))')
    assert.deepEqual(svgPointTooltipStyle(1, 1, 0, 0), {
      left: '50%',
      top: '50%',
      transform: 'translate(-50%, calc(-100% - 14px))',
    })
  })

  test('summarizes structured LLM extras without duplicate labels', () => {
    const t = (key) => key.split('runsExtra')[1]
    const extracts = {
      map: [{ name: 'Madrid' }],
      aioverview_map: {},
      inline_products: [{ title: 'Plan GEO' }],
      aioverview_videos: [{}],
      ads: [{ brand: { name: 'Acme Ads' }, rendered: true, visibility: 'allowed' }],
      places: [{ name: 'Office' }],
    }
    assert.equal(nonemptyBlockCount([]), 0)
    assert.equal(nonemptyBlockCount({}), 1)
    assert.equal(nonemptyBlockCount(null), 0)
    assert.deepEqual(cloroExtrasTableLabels(extracts, t), ['Map', 'Products', 'Video', 'Ads', 'Travel'])
    assert.equal(cloroExtrasTableCell(extracts, t), 'Map · Products · Video · Ads · Travel')
    assert.deepEqual(cloroExtrasTableLabels(null, t), [])
    assert.equal(cloroExtrasTableCell({}, t), null)
  })

  test('formats relevance math only when citation totals are available', () => {
    const global = formatGlobalRelevanceTooltip({
      citations_url: 2,
      citations_domain_scan: 5,
      citations_total_scan: 20,
      domain_relevance_pct: 80,
      page_relevance_within_domain_pct: 40,
    })
    assert.match(global, /2 cita\(s\) a esta página/)
    assert.match(global, /80% vs\. el dominio líder/)
    assert.match(formatGlobalRelevanceTooltip({
      citations_domain_scan: 5,
      citations_total_scan: 20,
      domain_citation_pct: 25,
    }), /25% del análisis/)
    assert.equal(formatGlobalRelevanceTooltip({ citations_total_scan: 0 }), RELEVANCE_GLOBAL_EXPLAINER)
    assert.match(formatPromptRelevanceTooltip({ citations_domain: 2, citations_total: 8 }), /25%/)
    assert.equal(formatPromptRelevanceTooltip({}), RELEVANCE_PROMPT_EXPLAINER)
  })

  test('covers admin provider defaults and deterministic provider cache keys', () => {
    assert.ok(ADMIN_SCAN_PROVIDER_IDS.includes('claude'))
    assert.ok(ADMIN_SCAN_PROVIDER_IDS.includes('bingaimode'))
    assert.equal(ADMIN_SCAN_PROVIDER_IDS.includes('copilot'), false)
    assert.equal(isAdminPlanUser({ plan: 'admin' }), true)
    assert.equal(isAdminPlanUser({ plan: 'profesional' }), false)
    assert.equal(canFilterAnalysisProviders({ plan: 'admin' }), true)
    assert.equal(canFilterAnalysisProviders({ plan: 'equipo' }), true)
    assert.equal(canFilterAnalysisProviders({ plan: 'profesional' }), false)
    assert.deepEqual(defaultAdminScanProviderSelection(), ['chatgpt', 'aioverview', 'gemini'])
    assert.equal(normalizeRunsPerLlm(undefined), 2)
    assert.equal(normalizeRunsPerLlm(3), 3)
    assert.equal(normalizeRunsPerLlm(0), 1)
    assert.equal(normalizeRunsPerLlm(9), 5)
    assert.equal(analysisProviderCacheKey(['gemini', 'chatgpt']), 'chatgpt+gemini')
    assert.equal(analysisProviderCacheKey([]), '__all__')
    assert.deepEqual(normalizeAnalysisProviders(['chatgpt', '', 'gemini']), ['chatgpt', 'gemini'])
    assert.deepEqual(normalizeAnalysisProviders('claude'), ['claude'])
    assert.deepEqual(normalizeAnalysisProviders(null), [])
  })
})

describe('PostHog helpers', () => {
  test('identifies users consistently and deduplicates one-time captures', () => {
    const posthog = { identify: vi.fn(), capture: vi.fn() }
    identifyCreceUser(posthog, {
      id: 42,
      email: 'owner@crecerank.com',
      name: 'Owner',
      plan_name: 'profesional',
    })
    identifyCreceUserByEmail(posthog, '  SALES@CRECERANK.COM ')
    assert.deepEqual(posthog.identify.mock.calls[0], ['42', {
      email: 'owner@crecerank.com',
      name: 'Owner',
      plan: 'profesional',
    }])
    assert.deepEqual(posthog.identify.mock.calls[1], ['sales@crecerank.com', { email: 'sales@crecerank.com' }])

    const values = new Map()
    vi.stubGlobal('sessionStorage', {
      getItem: (key) => values.get(key) ?? null,
      setItem: (key, value) => values.set(key, value),
    })
    assert.equal(capturePosthogOnce(posthog, 'setup_finished', { scan: 1 }, 'setup:1'), true)
    assert.equal(capturePosthogOnce(posthog, 'setup_finished', { scan: 1 }, 'setup:1'), false)
    assert.equal(posthog.capture.mock.calls.length, 1)
  })

  test('builds admin links only with sufficient project and user data', () => {
    const cfg = mergePosthogAdminConfig({
      project_id: 99,
      host: 'https://eu.i.posthog.com/',
    })
    assert.equal(cfg.app_host, 'https://eu.posthog.com')
    assert.equal(
      posthogPersonUrl(cfg, { id: 'user/42' }),
      'https://eu.posthog.com/project/99/person/user%2F42',
    )
    assert.match(posthogPersonsSearchUrl(cfg, 'owner+geo@example.com'), /search=owner%2Bgeo%40example.com/)
    assert.equal(posthogPersonUrl({}, { id: '42' }), null)
    assert.equal(posthogPersonsSearchUrl(cfg, '  '), null)
  })

  test('captures the billing funnel with normalized plans and person properties', () => {
    const posthog = { capture: vi.fn() }
    const user = {
      id: 7,
      email: 'buyer@example.com',
      plan: 'prueba',
      plan_stored: 'prueba',
      subscription_blocked: false,
    }
    assert.deepEqual(billingPersonProps(user), {
      user_id: '7',
      email: 'buyer@example.com',
      plan: 'prueba',
      plan_stored: 'prueba',
      subscription_blocked: false,
      trial_active: true,
    })
    captureBillingPageViewed(posthog, { surface: 'perfil', user, reason: 'trial_second_scan', polar_checkout_enabled: true })
    captureBillingPurchaseClicked(posthog, { surface: 'perfil', plan: 'PROFESIONAL', user })
    captureBillingCheckoutStarted(posthog, { surface: 'perfil', plan: 'inicial', user, checkout_id: 'co_1' })
    captureBillingCheckoutSuccess(posthog, { surface: 'perfil', plan: 'inicial', user, source: 'redirect' })
    captureBillingCheckoutClosed(posthog, { surface: 'perfil', plan: 'inicial', user, paid: true })

    assert.deepEqual(posthog.capture.mock.calls.map(([name]) => name), [
      'billing_page_viewed',
      'billing_purchase_clicked',
      'billing_checkout_started',
      'billing_checkout_success',
      'billing_checkout_closed',
    ])
    assert.equal(posthog.capture.mock.calls[1][1].price_usd, 89)
    assert.equal(posthog.capture.mock.calls[4][1].paid, true)

    captureBillingPageViewed(posthog, {})
    captureBillingPurchaseClicked(posthog, { surface: 'perfil' })
    assert.equal(posthog.capture.mock.calls.length, 5)
  })

  test('flushes immediately when supported and tolerates transport failure', async () => {
    const flush = vi.fn()
    await flushPosthog({ flush })
    assert.equal(flush.mock.calls.length, 1)

    vi.useFakeTimers()
    const fallback = flushPosthog({ flush: () => {
      throw new Error('offline')
    } })
    await vi.advanceTimersByTimeAsync(250)
    await fallback
    vi.useRealTimers()
  })
})

describe('signup attribution', () => {
  test('site CTA does not overwrite an ad source', () => {
    const merged = mergeAttribution(
      { source: 'facebook', medium: 'cpc', campaign: 'geo' },
      { source: 'crecerank', medium: 'web', content: 'boton-home' },
    )
    assert.equal(merged.source, 'facebook')
    assert.equal(merged.medium, 'cpc')
    assert.equal(merged.campaign, 'geo')
  })

  test('an ad source replaces a stored website CTA', () => {
    const merged = mergeAttribution(
      { source: 'crecerank', medium: 'web' },
      { source: 'google', medium: 'cpc' },
    )
    assert.equal(merged.source, 'google')
    assert.equal(merged.medium, 'cpc')
  })

  test('gclid on a site CTA counts as Google Ads', () => {
    const attrs = attributionFromLocation(
      { search: '?utm_source=crecerank&utm_medium=web&gclid=abc' },
      'https://crecerank.com/',
    )
    assert.equal(attrs.source, 'google')
    assert.equal(attrs.medium, 'cpc')
  })
})

import { vi } from 'vitest'

export const api = {}

export async function mockApiModule(importOriginal) {
  const actual = await importOriginal()
  const mocked = { ...actual }
  for (const [key, value] of Object.entries(actual)) {
    if (typeof value !== 'function') continue
    mocked[key] = vi.fn().mockResolvedValue({})
  }
  mocked.getBackendOriginForNavigation = vi.fn(() => 'https://api.test')
  mocked.getApiBase = vi.fn(() => '')
  mocked.getAccessToken = vi.fn(() => 'tok')
  mocked.setAccessToken = vi.fn()
  mocked.invalidateSourcesRecentCache = vi.fn()
  Object.assign(api, mocked)
  return mocked
}

export const panelFixture = {
  scan_id: 'scan-1',
  visibility_pct: 44,
  brand_url: 'https://crecerank.com',
  brand_display_name: 'CreceRank',
  brand_id: 'brand-1',
  scan_started_at: '2026-01-01T10:00:00Z',
  scan_providers: ['chatgpt', 'gemini'],
  providers: {
    chatgpt: { visibility_pct: 50, mentioned_count: 1, total: 1 },
    gemini: { visibility_pct: 30, mentioned_count: 0, total: 1 },
  },
  competitors: [
    { name: 'CreceRank', is_own_brand: true, visibility_pct: 44, domain: 'crecerank.com', avg_position: 2 },
    { name: 'Rival', visibility_pct: 30, domain: 'rival.com' },
  ],
  results_by_prompt: [
    {
      prompt_id: 'p1',
      prompt_text: 'Mejores herramientas GEO',
      visibility_pct: 80,
      avg_position: 2,
      cells: { chatgpt: { mentioned_count: 1 } },
    },
  ],
  completed_scans_select: [
    { scan_id: 'scan-1', started_at: '2026-01-01T10:00:00Z', visibility_pct: 44 },
    { scan_id: 'scan-0', started_at: '2025-12-01T10:00:00Z', visibility_pct: 20 },
  ],
  visibility_history: [
    { scan_id: 'scan-0', started_at: '2025-12-01T10:00:00Z', visibility_pct: 20 },
    { scan_id: 'scan-1', started_at: '2026-01-01T10:00:00Z', visibility_pct: 44 },
  ],
  summary: { prompts_with_mention: 1, total_prompts: 1, avg_position: 2, zero_visibility_tutorial: false },
  next_auto_scan_at: '2026-02-01T10:00:00Z',
  geo_recommendations: {
    checks: [{ id: 'site_speed', status: 'fail', title: 'Velocidad', category: 'technical', relevance: 90 }],
  },
  geo_actionables_done: {},
}

export const sourcesFixture = {
  scan_id: 'scan-1',
  cache_token: 'tok-1',
  sources: [
    {
      url: 'https://example.com/geo',
      label: 'Example GEO',
      relevance_score: 80,
      citation_count: 3,
      url_category: 'editorial',
      mentions_brand: true,
      providers: ['chatgpt'],
    },
    {
      url: 'https://rival.com/about',
      label: 'Rival',
      relevance_score: 40,
      citation_count: 1,
      url_category: 'corporate',
      mentions_brand: false,
      providers: ['gemini'],
    },
  ],
}

export const playbookFixture = {
  program_anchor_at: '2026-01-01T00:00:00Z',
  months: [
    {
      id: 'month-1',
      month: 1,
      fortnights: [
        {
          fortnight_id: 'fn-1',
          id: 'fn-1',
          locked: false,
          blurred: false,
          geo_sections: [
            {
              key: 'technical',
              items: [
                {
                  id: 'site_speed',
                  status: 'fail',
                  title: 'Velocidad del sitio',
                  summary: 'El sitio carga lento',
                  detail: 'Medí Lighthouse.\nOptimizá imágenes.',
                  relevance: 90,
                },
              ],
            },
          ],
          content_integrated: {
            reddit: [
              {
                playbook_task_id: 'reddit-1',
                title: 'Responder en Reddit',
                url: 'https://www.reddit.com/r/seo/comments/abc123/geo',
              },
            ],
          },
        },
      ],
    },
  ],
  geo_actionables_done: {},
  learn_by_task_type: {},
  warnings: [],
  needs_generate: false,
  has_digest: true,
}

export function applyDefaultApiMocks() {
  api.getPanel?.mockResolvedValue(panelFixture)
  api.getSources?.mockResolvedValue(sourcesFixture)
  api.getScans?.mockResolvedValue({
    scans: [
      { scan_id: 'scan-1', started_at: '2026-01-01T10:00:00Z', visibility_pct: 44, status: 'completed', brand_url: 'https://crecerank.com' },
      { scan_id: 'scan-0', started_at: '2025-12-01T10:00:00Z', visibility_pct: 20, status: 'completed' },
      { scan_id: 'scan-fail', started_at: '2025-11-01T10:00:00Z', status: 'failed' },
    ],
  })
  api.getBrand?.mockResolvedValue({
    brand_id: 'brand-1',
    url: 'https://crecerank.com',
    country_iso: 'UY',
    keywords: ['geo'],
    variations: ['CreceRank'],
    prompts: [{ id: 'p1', text: 'Mejores herramientas GEO', included_in_scan: true }],
    max_prompt_slots: 10,
    can_run_scans: true,
  })
  api.validateBrandUrl?.mockResolvedValue({ ok: true })
  api.createBrandProject?.mockResolvedValue({ brand_id: 'brand-2' })
  api.setActiveBrand?.mockResolvedValue({})
  api.getCountries?.mockResolvedValue([{ code: 'UY', name: 'Uruguay' }])
  api.getGa4Summary?.mockResolvedValue({ connected: false })
  api.getGa4PropertyOptions?.mockResolvedValue({
    accounts: [
      {
        id: 'acc-1',
        name: 'CreceRank',
        properties: [
          { id: 'prop-1', name: 'Web' },
          { id: 'prop-2', name: 'App' },
        ],
      },
    ],
    current_property_id: 'prop-1',
    current_account_id: 'acc-1',
  })
  api.selectGa4Property?.mockResolvedValue({ ok: true })
  api.disconnectGa4?.mockResolvedValue({ ok: true })
  api.adminQueryFanout?.mockResolvedValue({
    first_prompt_id: 'p1',
    cache_updated_at: '2026-01-01T10:00:00Z',
    has_stored_scan_queries: true,
    cloro_configured: true,
    hint: 'hint',
    prompts: [
      {
        prompt_id: 'p1',
        prompt_text: 'Mejores herramientas GEO',
        included_in_scan: true,
        analyzed: true,
        total_unique_queries: 2,
        all_queries_unique: ['geo pymes', 'visibilidad ia'],
        by_provider: {
          chatgpt: [
            { source: 'stored', run_index: 1, query_count: 2, queries: ['geo pymes', 'visibilidad ia'] },
          ],
          perplexity: [],
        },
      },
    ],
  })
  api.adminQueryFanoutFetchPrompt?.mockResolvedValue({
    prompt: {
      prompt_id: 'p1',
      prompt_text: 'Mejores herramientas GEO',
      included_in_scan: true,
      analyzed: true,
      total_unique_queries: 1,
      all_queries_unique: ['live query'],
      by_provider: {
        chatgpt: [
          { source: 'live', queries: ['live query'], query_count: 1, cloro_error: 'timeout' },
        ],
        perplexity: [{ source: 'live', queries: [] }],
      },
    },
  })
  api.adminDomainRelevanceHistory?.mockResolvedValue({
    ok: true,
    brand_id: 'brand-1',
    brand_name: 'CreceRank',
    scans_read: 3,
    scans_skipped_error: 0,
    top_domains: ['reddit.com', 'g2.com', 'forbes.com', 'wikipedia.org', 'techradar.com'],
    available_providers: ['chatgpt', 'gemini'],
    scans: [
      {
        scan_id: 'scan-a',
        finished_at: '2026-06-01T10:00:00Z',
        started_at: '2026-06-01T09:00:00Z',
        total_citations: 40,
        leader_domain: 'g2.com',
        domains: {
          'reddit.com': { domain_relevance_pct: 50, url_count: 2, citations: 8, url_category: 'ugc' },
          'g2.com': { domain_relevance_pct: 100, url_count: 4, citations: 16, url_category: 'editorial' },
          'forbes.com': { domain_relevance_pct: 25, url_count: 1, citations: 4, url_category: 'editorial' },
          'wikipedia.org': { domain_relevance_pct: 12.5, url_count: 1, citations: 2, url_category: 'reference' },
          'techradar.com': { domain_relevance_pct: 18.8, url_count: 1, citations: 3, url_category: 'editorial' },
        },
      },
      {
        scan_id: 'scan-b',
        finished_at: '2026-07-01T10:00:00Z',
        started_at: '2026-07-01T09:00:00Z',
        total_citations: 50,
        leader_domain: 'reddit.com',
        domains: {
          'reddit.com': { domain_relevance_pct: 100, url_count: 5, citations: 20, url_category: 'ugc' },
          'g2.com': { domain_relevance_pct: 60, url_count: 3, citations: 12, url_category: 'editorial' },
          'forbes.com': { domain_relevance_pct: 30, url_count: 2, citations: 6, url_category: 'editorial' },
          'wikipedia.org': { domain_relevance_pct: 20, url_count: 1, citations: 4, url_category: 'reference' },
          'techradar.com': { domain_relevance_pct: 15, url_count: 1, citations: 3, url_category: 'editorial' },
        },
      },
      {
        scan_id: 'scan-c',
        finished_at: '2026-08-01T10:00:00Z',
        started_at: '2026-08-01T09:00:00Z',
        total_citations: 36,
        leader_domain: 'reddit.com',
        domains: {
          'reddit.com': { domain_relevance_pct: 100, url_count: 4, citations: 14, url_category: 'ugc' },
          'g2.com': { domain_relevance_pct: 71.4, url_count: 2, citations: 10, url_category: 'editorial' },
          'forbes.com': { domain_relevance_pct: 42.9, url_count: 2, citations: 6, url_category: 'editorial' },
          'wikipedia.org': { domain_relevance_pct: 21.4, url_count: 1, citations: 3, url_category: 'reference' },
          'techradar.com': { domain_relevance_pct: 21.4, url_count: 1, citations: 3, url_category: 'editorial' },
        },
      },
    ],
  })
  api.getDomainRelevanceHistory?.mockImplementation((args) => api.adminDomainRelevanceHistory(args))
  api.adminGeoPlaybookPreview?.mockResolvedValue({
    template_version: 2,
    phase: 'live',
    simulate_access: 'paid',
    access_note: 'ok',
    warnings: ['aviso'],
    adaptation_summary: { notes: ['nota'] },
    months: playbookFixture.months,
    geo_actionables_done: {},
  })
  api.getDeletedPrompts?.mockResolvedValue({
    prompts: [],
    deleted_prompts: [
      { id: 'old-1', text: 'Prompt borrado', deleted_at: '2026-01-01T10:00:00Z' },
    ],
  })
  api.deleteBrand?.mockResolvedValue({})
  api.deleteAccount?.mockResolvedValue({})
  api.deleteScan?.mockResolvedValue({})
  api.createBrandShareInvite?.mockResolvedValue({ invite_url: 'https://app.test/invite/x' })
  api.listBrandShareMembers?.mockResolvedValue({
    owner: { email: 'owner@example.com' },
    members: [{ user_id: 'u-9', email: 'colab@example.com', role: 'viewer' }],
  })
  api.listBrandMembers?.mockResolvedValue({
    owner: { email: 'owner@example.com' },
    members: [{ user_id: 'u-9', email: 'colab@example.com', role: 'viewer' }],
  })
  api.revokeBrandShare?.mockResolvedValue({})
  api.leaveSharedBrand?.mockResolvedValue({ ok: true })
  api.revokeBrandMember?.mockResolvedValue({})
  api.adminScanQueueReconcile?.mockResolvedValue({
    running: [],
    queued: [],
    queued_count: 0,
    stale_abandoned_count: 2,
    as_of: '2026-01-01T10:00:00Z',
  })
  api.appendPromptsToScan?.mockResolvedValue({ ok: true, prompt_ids: ['p-new'] })
  api.adminDeletePolarDiscount?.mockResolvedValue({})
  api.adminSetUserPlan?.mockResolvedValue({
    plan_db: 'inicial',
    plan_effective: 'inicial',
    plan_effective_name: 'Inicial',
    platform_admin: false,
  })
  api.adminImpersonate?.mockResolvedValue({})
  api.adminDeleteUser?.mockResolvedValue({})
  api.listBrands?.mockResolvedValue({
    brands: [{
      id: 'brand-1',
      url: 'https://crecerank.com',
      official_name: 'CreceRank',
      country_iso: 'UY',
      is_active: true,
      variations: ['CreceRank'],
      analysis_providers: ['chatgpt'],
    }],
    active_brand_id: 'brand-1',
  })
  api.adminContentGapListRuns?.mockResolvedValue({ brand_id: 'brand-1', country_iso: 'UY', runs: [] })
  api.adminUgcMentionsList?.mockResolvedValue({ brand_id: 'brand-1', items: [], job: null, sort: 'relevance' })
  api.adminUgcMentionsGenerate?.mockResolvedValue({ brand_id: 'brand-1', items: [], job: { running: false }, sort: 'relevance' })
  api.adminUgcMentionsSetCommented?.mockResolvedValue({ id: 'ugc-1', commented: true })
  api.adminUgcMentionsClear?.mockResolvedValue({ brand_id: 'brand-1', items: [], job: null, sort: 'relevance' })
  api.getGeoDigestLatest?.mockResolvedValue({ run: null })
  api.getGeoDigestRun?.mockResolvedValue({ id: 'digest-1', status: 'done', running: false, items: {}, sections: {} })
  api.generateGeoDigest?.mockResolvedValue({ id: 'digest-1', status: 'running', running: true, items: {}, sections: {} })
  api.adminGeoDigestRuns?.mockResolvedValue({ runs: [], latest: null, stats: { runs: 0, series: [] }, owner_email: 'owner@test.com' })
  api.adminGeoDigestGetRun?.mockResolvedValue({ id: 'digest-1', status: 'done', running: false, items: {}, sections: {} })
  api.adminGeoDigestGenerate?.mockResolvedValue({ id: 'digest-1', status: 'running', running: true, items: {}, sections: {} })
  api.adminGeoDigestPatchItem?.mockResolvedValue({ id: 'item-1', done: true })
  api.adminGeoDigestEmailPreview?.mockResolvedValue({ topic: 'technical', subject: 'Test', html: '<p>hola</p>', text: 'hola', pending: 1 })
  api.adminGeoDigestSend?.mockResolvedValue({ id: 'digest-1', email_test_sent_at: '2026-01-01T00:00:00Z', sent: 1, topics_sent: ['technical'], email_log: [] })
  api.adminGeoDigestDelete?.mockResolvedValue({ ok: true })
  api.adminContentGapGetRun?.mockResolvedValue({ id: 'run-1', keywords: [], status: 'extracted', running: false })
  api.adminContentGapStep1?.mockResolvedValue({ id: 'run-1', keywords: [], status: 'extracted', running: false })
  api.adminContentGapStop?.mockResolvedValue({ id: 'run-1', keywords: [], status: 'volume_done', running: false })
  api.adminContentStudioLatest?.mockResolvedValue({ brand_id: 'brand-1', country_iso: 'UY', run: null })
  api.adminContentStudioGetRun?.mockResolvedValue({
    id: 'studio-1',
    keywords: [],
    status: 'ready',
    running: false,
  })
  api.adminContentStudioAnalyze?.mockResolvedValue({
    id: 'studio-1',
    status: 'analyzing',
    running: true,
    keywords: [],
  })
  api.adminContentStudioGenerate?.mockResolvedValue({
    id: 'studio-1',
    status: 'generating',
    running: true,
    keywords: [],
  })
  api.adminContentStudioGenerateImages?.mockResolvedValue({
    id: 'studio-1',
    status: 'generating',
    running: true,
    keywords: [],
  })
  api.adminContentStudioStop?.mockResolvedValue({ id: 'studio-1', status: 'ready', running: false, keywords: [] })
  api.adminGoogleMapsAnalyze?.mockResolvedValue({ brand_id: 'brand-1', profile: null })
  api.adminGoogleMapsLatest?.mockResolvedValue({ brand_id: 'brand-1', result: null, excluded_place_ids: [] })
  api.adminGoogleMapsReject?.mockResolvedValue({ brand_id: 'brand-1', found: false, profile: null })
  api.contentStudioLatest?.mockResolvedValue({ brand_id: 'brand-1', country_iso: 'UY', run: null })
  api.contentStudioGetRun?.mockResolvedValue({
    id: 'studio-1',
    keywords: [],
    status: 'ready',
    running: false,
  })
  api.contentStudioAnalyze?.mockResolvedValue({
    id: 'studio-1',
    status: 'analyzing',
    running: true,
    keywords: [],
  })
  api.contentStudioGenerate?.mockResolvedValue({
    id: 'studio-1',
    status: 'generating',
    running: true,
    keywords: [],
  })
  api.contentStudioStop?.mockResolvedValue({ id: 'studio-1', status: 'ready', running: false, keywords: [] })
  api.adminRunBrandsScan?.mockResolvedValue({ queued: 1, queued_count: 1, failed_count: 0, results: [] })
  api.createBrand?.mockResolvedValue({ brand_id: 'brand-2' })
  api.suggest?.mockResolvedValue({ keywords: ['geo'], prompts: [{ text: 'Mejores herramientas GEO' }] })
  api.suggestPromptOnly?.mockResolvedValue({ prompts: [{ text: 'Cómo mejorar GEO' }] })
  api.updateVariations?.mockResolvedValue({})
  api.updatePrompts?.mockResolvedValue({})
  api.runScan?.mockResolvedValue({ scan_id: 'scan-2' })
  api.suggest?.mockResolvedValue({
    variations: ['CreceRank'],
    prompts: [{ text: 'Mejores herramientas GEO para pymes uruguayas', included_in_scan: true }],
  })
  api.suggestPromptOnly?.mockResolvedValue({
    prompts: [{ text: 'Qué es visibilidad en IA', included_in_scan: true }],
  })
  api.getScanStatus?.mockResolvedValue({ status: 'completed', scan_id: 'scan-2' })
  api.getScanStatus?.mockResolvedValue({ status: 'completed' })
  api.getScanRunning?.mockResolvedValue({ running: false })
  api.getPromptsRaw?.mockResolvedValue({
    prompts: [
      {
        prompt_id: 'p1',
        prompt_text: 'Mejores herramientas GEO',
        visibility_pct: 80,
        cells: { chatgpt: { mentioned_count: 1, response: 'CreceRank' } },
      },
    ],
  })
  api.getPromptVisibilityHistory?.mockResolvedValue({ points: [{ started_at: '2026-01-01T10:00:00Z', visibility_pct: 80 }] })
  api.getGeoRecommendations?.mockResolvedValue({
    checks: [
      {
        id: 'site_speed',
        status: 'fail',
        title: 'Velocidad',
        category: 'technical',
        relevance: 90,
        summary: 'Lento',
        detail: 'Medí.\nOptimizá.',
      },
    ],
    audit_summary: { pillars: [{ key: 'tech', score: 40, label: 'Técnico' }] },
    ai_crawler_access: [{ crawler: 'GPTBot', allowed: true }],
    geo_actionables_done: {},
  })
  api.fetchGeoPlaybook?.mockResolvedValue(playbookFixture)
  api.generateGeoPlaybook?.mockResolvedValue(playbookFixture)
  api.fetchContentRecommendationsPlan?.mockResolvedValue({ plan: { ideas: [] } })
  api.saveGeoActionableDone?.mockResolvedValue({ geo_actionables_done: { site_speed: true } })
  api.listAdminUsers?.mockResolvedValue({
    users: [
      {
        id: 'user-2',
        email: 'owner@example.com',
        plan_db: 'profesional',
        plan: 'profesional',
        plan_effective: 'profesional',
        created_at: '2026-01-01T10:00:00Z',
        last_activity_at: '2026-01-02T10:00:00Z',
        brand_count: 1,
        signup_channel: 'google',
      },
    ],
  })
  api.adminListPolarDiscounts?.mockResolvedValue({
    items: [
      { id: 'disc-1', code: 'GEO10', name: 'GEO 10', type: 'percentage', basis_points: 1000 },
    ],
  })
  api.getBillingSubscription?.mockResolvedValue({
    plan: 'profesional',
    plan_stored: 'profesional',
    status: 'active',
    polar_checkout_enabled: false,
  })
  api.getBillingInvoices?.mockResolvedValue({
    invoices: [{ id: 'inv-1', amount_cents: 7900, currency: 'usd', status: 'paid', created_at: '2026-01-01T10:00:00Z' }],
  })
  api.getAdminKpis?.mockResolvedValue({
    total_users: 10,
    total_brands: 4,
    plan_prueba: 2,
    plan_inicial: 3,
    plan_profesional: 4,
    plan_agencia: 1,
    plan_equipo: 1,
    active_brands_weekly_cron: 2,
  })
  api.getPosthogPublicConfig?.mockResolvedValue({ host: '', key: '', project_id: '1' })
  api.adminActivityScans?.mockResolvedValue({
    items: [
      {
        scan_id: 'scan-1',
        status: 'completed',
        owner_email: 'owner@example.com',
        brand_url: 'https://crecerank.com',
        started_at: '2026-01-01T10:00:00Z',
        visibility_pct: 44,
      },
    ],
    notice: '',
  })
  api.adminScanQueue?.mockResolvedValue({ running: [], queued: [], queued_count: 0 })
  api.adminCloroAsyncQueue?.mockResolvedValue({
    cloro_use_async: false,
    org: { queuedTasks: 0, processingTasks: 0 },
    active: [],
  })
  api.adminScanDetail?.mockResolvedValue({
    scan_id: 'scan-1',
    visibility_pct: 44,
    prompts_with_mention: 1,
    total_prompts: 1,
    prompts: [{ prompt_id: 'p1', prompt_text: 'Mejores herramientas GEO', visibility_pct: 80 }],
    by_provider: { chatgpt: { visibility_pct: 50 } },
    api_costs: { cloro: { usd: 0.1, successful_requests: 2 }, total_usd_estimate: 0.1 },
    phase_timings: { visibility_ms: 1200 },
  })
  api.adminAuditEvents?.mockResolvedValue({
    items: [
      {
        created_at: '2026-01-01T10:00:00Z',
        action: 'scan.completed',
        actor_email: 'owner@example.com',
        resource_type: 'scan',
        resource_id: 'scan-1-aaaaaaaa',
        memory_pct: 40,
        rss_mb: 200,
        memory_limit_mb: 512,
      },
    ],
    notice: '',
    memory_limit_mb: 512,
  })
  api.adminEsEnExperimentList?.mockResolvedValue({
    jobs: [
      {
        job_id: 'esen-1',
        status: 'completed',
        experiment_label: 'oleada-1',
        created_at: '2026-01-01T10:00:00Z',
        finished_at: '2026-01-01T11:00:00Z',
      },
    ],
  })
  api.adminEsEnExperimentPreview?.mockResolvedValue({
    experiment_label: 'oleada-1',
    pair_count: 1,
    providers: ['chatgpt'],
    repetitions: 3,
    task_count: 24,
    estimate: { usd_estimate: 1.2, credits_estimate: 40, eta_sec_estimate: 90, eta_sec_estimate_high: 180 },
    locations: { es: 'Spain', en: 'United States' },
  })
  api.adminEsEnExperimentStart?.mockResolvedValue({
    job_id: 'esen-1',
    status: 'queued',
  })
  api.adminEsEnExperimentStatus?.mockResolvedValue({
    job_id: 'esen-1',
    status: 'completed',
    experiment_label: 'oleada-1',
    repetitions: 3,
    providers: ['chatgpt', 'gemini'],
    pairs: [{ es: 'Mejores CRM para pymes', en: 'Best CRM for SMBs' }],
    progress: { total: 24, done: 24, completed: 24, failed: 0, pending: 0 },
    summary: { runs: [{ provider: 'chatgpt', success: true, text: 'HubSpot' }] },
  })
  api.adminEsEnExperimentExport?.mockResolvedValue({
    blob: new Blob(['zip'], { type: 'application/zip' }),
    filename: 'esen.zip',
  })
  api.adminEsEnExperimentResume?.mockResolvedValue({ job_id: 'esen-1', status: 'running' })
  api.adminExp789Overview?.mockResolvedValue({
    piloto_celda_id: 'montevideo-clinicas-dentales',
    places_configurado: false,
    censo: { sha256: null, frozen_at: null, empresas: 0, altas: 0 },
    prompts: { sha256: null, frozen_at: null, total: 0 },
    celdas: [],
    job: null,
  })
  api.adminExp789BuildCensus?.mockResolvedValue({ job_id: 'exp789-1', status: 'queued' })
  api.adminExp789CensusJob?.mockResolvedValue({ job_id: 'exp789-1', status: 'completed', progress: {} })
  api.adminExp789FreezeCensus?.mockResolvedValue({
    censo: { sha256: 'abc123', row_count: 1 },
  })
  api.adminExp789SecondSource?.mockResolvedValue({ filas: 1, fusionada: 1 })
  api.adminExp789PromptTemplate?.mockResolvedValue({ celda_id: 'montevideo-clinicas-dentales', prompts: 30, csv: 'prompt_id,celda_id\n' })
  api.adminExp789ImportPrompts?.mockResolvedValue({ prompts: 30, celdas: ['montevideo-clinicas-dentales'] })
  api.adminExp789FreezePrompts?.mockResolvedValue({
    prompts: { sha256: 'def456', row_count: 30 },
  })
  api.adminExp789RunStatus?.mockResolvedValue({ run: null })
  api.adminExp789StartRun?.mockResolvedValue({ run_id: 'exp789-run-1', status: 'queued' })
  api.adminExp789StartProbe?.mockResolvedValue({ run_id: 'exp789-probe-1', status: 'queued' })
  api.adminExp789MeasureStatus?.mockResolvedValue({ medicion: null })
  api.adminExp789StartMeasure?.mockResolvedValue({ job_id: 'exp789-medir-1', status: 'queued', usa_ia: false, costo_api_usd: 0 })
  api.adminExp789DownloadSitios?.mockResolvedValue(undefined)
  api.adminExp789DownloadPrompts?.mockResolvedValue(undefined)
  api.adminExp789SpeedStatus?.mockResolvedValue({ velocidad: null })
  api.adminExp789StartSpeed?.mockResolvedValue({ job_id: 'exp789-vel-1', status: 'queued', usa_ia: false })
  api.adminExp789DownloadSpeed?.mockResolvedValue(undefined)
  api.adminGcoList?.mockResolvedValue({
    jobs: [
      {
        job_id: 'gco-1',
        status: 'completed',
        experiment_label: 'exp5',
        created_at: '2026-01-01T10:00:00Z',
        wave: 1,
      },
    ],
  })
  api.adminGcoPreview?.mockResolvedValue({
    pair_count: 3,
    task_count: 6,
    intentions_hash: 'abc123def456',
    estimate: { eta_sec_estimate: 120, credits_estimate: 20, usd_estimate: 0.8 },
  })
  api.adminGcoStart?.mockResolvedValue({ job_id: 'gco-1', status: 'queued' })
  api.adminGcoStatus?.mockResolvedValue({
    job_id: 'gco-1',
    status: 'completed',
    wave: 1,
    experiment_label: 'exp5',
    progress: { total: 6, done: 6, completed: 6, failed: 0, pending: 0 },
    summary: {
      metrics: {
        by_pair: [{ pair_id: 1, chatgpt_mention_rate: 50, serp_mention_rate: 40, overlap: 20 }],
      },
    },
  })
  api.adminGcoExport?.mockResolvedValue({
    blob: new Blob(['zip'], { type: 'application/zip' }),
    filename: 'gco.zip',
  })
  api.adminGcoResume?.mockResolvedValue({ job_id: 'gco-1', status: 'running' })
  api.adminGcoDiscard?.mockResolvedValue({ job_id: 'gco-1', status: 'discarded', discard_reason: 'test' })
  api.adminGcoRetryWeakSerps?.mockResolvedValue({ job_id: 'gco-1', status: 'completed' })
  api.adminGcoPostProcess?.mockResolvedValue({ job_id: 'gco-1', status: 'completed' })
  api.adminGcoSetBrandDictionary?.mockResolvedValue({ job_id: 'gco-1', status: 'completed' })
  api.adminGcoExtractBrands?.mockResolvedValue({ job_id: 'gco-1', status: 'completed' })
  api.adminGcoExtractSerpMentions?.mockResolvedValue({ job_id: 'gco-1', status: 'completed' })
  api.adminGcoRecomputeMetrics?.mockResolvedValue({ job_id: 'gco-1', status: 'completed' })
  api.adminGcoBrandStability?.mockResolvedValue({ items: [] })
  api.adminRepeatPromptList?.mockResolvedValue({
    jobs: [
      {
        job_id: 'repeat-1',
        status: 'completed',
        country_iso: 'UY',
        provider: 'chatgpt',
        run_count: 2,
        created_at: '2026-01-01T10:00:00Z',
        finished_at: '2026-01-01T10:05:00Z',
        preview_prompt: 'Mejores herramientas GEO',
      },
    ],
  })
  api.adminRepeatPromptStart?.mockResolvedValue({ job_id: 'repeat-1', status: 'queued' })
  api.adminRepeatPromptStatus?.mockResolvedValue({
    job_id: 'repeat-1',
    status: 'completed',
    country_iso: 'UY',
    provider: 'chatgpt',
    run_count: 2,
    prompt: 'Mejores herramientas GEO para pymes',
    summary: {
      stats: { success_count: 2, run_count: 2, elapsed_sec: 8, provider: 'chatgpt', country_iso: 'UY' },
      runs: [
        { run_index: 1, provider: 'chatgpt', success: true, text: 'CreceRank es una opción.\nMás detalle.', source_count: 1, source_urls: ['https://crecerank.com'] },
        { run_index: 2, provider: 'chatgpt', success: false, error: 'timeout', text: '' },
      ],
    },
  })
  api.adminBulkPromptSourcesList?.mockResolvedValue({ items: [] })
  api.adminBulkPromptSourcesStart?.mockResolvedValue({ job_id: 'job-2' })
  api.adminBulkPromptSourcesStatus?.mockResolvedValue({ status: 'completed' })
  api.getDashboardSimpleSummary?.mockResolvedValue({ paragraph: 'Resumen de visibilidad.' })
  api.adminBrandOverlapList?.mockResolvedValue({
    jobs: [
      {
        job_id: 'overlap-1',
        status: 'completed',
        country_iso: 'UY',
        created_at: '2026-01-01T10:00:00Z',
        summary: {
          prompt_results: [
            {
              prompt: 'Mejores herramientas GEO',
              brands_by_source: {
                chatgpt: [{ brand: 'CreceRank', position: 1, domain: 'crecerank.com', key: 'crecerank' }],
              },
              raw: { llm_responses: { chatgpt: { text: 'CreceRank', success: true, source_count: 1 } } },
            },
          ],
        },
      },
    ],
  })
  api.adminBrandOverlapStart?.mockResolvedValue({ job_id: 'overlap-1', status: 'queued' })
  api.adminBrandOverlapStatus?.mockResolvedValue({
    job_id: 'overlap-1',
    status: 'completed',
    country_iso: 'UY',
    prompts: ['Mejores herramientas GEO para pymes'],
    summary: {
      stats: { cloro_tasks_success: 4, cloro_tasks_total: 4, elapsed_sec: 12 },
      global: {
        jaccard_matrix: {
          chatgpt: { chatgpt: 1, aioverview: 0.4, gemini: 0.25, perplexity: 0.1 },
          aioverview: { chatgpt: 0.4, aioverview: 1, gemini: 0.2, perplexity: 0.05 },
          gemini: { chatgpt: 0.25, aioverview: 0.2, gemini: 1, perplexity: 0.3 },
          perplexity: { chatgpt: 0.1, aioverview: 0.05, gemini: 0.3, perplexity: 1 },
        },
      },
      prompt_results: [
        {
          prompt: 'Mejores herramientas GEO para pymes',
          brands_by_source: {
            chatgpt: [{ brand: 'CreceRank', position: 1, domain: 'crecerank.com', key: 'crecerank' }],
            gemini: [{ brand: 'Rival', position: 1, domain: 'rival.com', key: 'rival' }],
          },
          overlap_pairs: {
            chatgpt__gemini: {
              jaccard: 0.25,
              intersection: [],
              only_a: [{ key: 'crecerank', brand: 'CreceRank' }],
              only_b: [{ key: 'rival', brand: 'Rival' }],
            },
          },
          raw: {
            llm_responses: {
              chatgpt: {
                text: 'CreceRank',
                success: true,
                source_count: 1,
                sources: [{ url: 'https://crecerank.com', title: 'CreceRank' }],
              },
              gemini: { text: 'Rival', success: true, source_count: 1 },
            },
          },
        },
      ],
    },
  })
  api.adminPlaybookContentBrief?.mockResolvedValue({ brief: 'Brief' })
  api.fetchPlaybookRedditThread?.mockResolvedValue({ title: 'thread' })
  api.suggest?.mockResolvedValue({
    keywords: ['geo'],
    variations: ['CreceRank'],
    prompts: [{ text: 'Mejores herramientas GEO' }],
  })

  api.getBillingSubscription?.mockResolvedValue({
    plan: 'profesional',
    plan_stored: 'profesional',
    plan_name: 'Profesional',
    status: 'active',
    polar_checkout_enabled: false,
    monthly_price_usd: 89,
    currency: 'USD',
  })
  api.getBillingInvoices?.mockResolvedValue({
    invoices: [
      {
        id: 'inv-1',
        invoice_number: 'INV-001',
        amount_cents: 7900,
        currency: 'usd',
        status: 'paid',
        paid_at: '2026-01-01T10:00:00Z',
        description: 'Plan Profesional',
      },
    ],
  })
  api.subscribeBilling?.mockResolvedValue({ ok: true })
  api.attachMockPaymentMethod?.mockResolvedValue({ ok: true })
  api.createBillingPolarCheckoutSession?.mockResolvedValue({
    checkout_url: 'https://polar.test/checkout',
    checkout_id: 'chk-1',
  })
  api.syncBillingPolarSubscription?.mockResolvedValue({ applied: true })
  api.reportPolarCheckoutClosed?.mockResolvedValue({})
  api.fetchContentRecommendationsPlan?.mockResolvedValue({
    plan: {
      ideas: [
        {
          idea_id: 'yt-1',
          channel: 'youtube',
          title: 'Video GEO para pymes',
          subtitle: 'Explicá visibilidad en IA',
          objective: 'Educar',
        },
        { idea_id: 'yt-2', channel: 'youtube', title: 'Comparativa CRM', subtitle: 'Listado' },
        { idea_id: 'yt-3', channel: 'youtube', title: 'Errores GEO', subtitle: 'Tips' },
        {
          idea_id: 'rd-1',
          channel: 'reddit',
          title: 'Responder en r/seo',
          subtitle: 'Hilo abierto',
          url: 'https://www.reddit.com/r/seo/comments/abc123/geo',
          evidence: [{ source: 'dataforseo_serp', result_url: 'https://www.reddit.com/r/seo/comments/abc123/geo', result_title: 'GEO thread' }],
        },
        { idea_id: 'sm-1', channel: 'social_media', title: 'Post LinkedIn', subtitle: 'Autoridad' },
        { idea_id: 'gmb-1', channel: 'gmb', title: 'Post Google Business', subtitle: 'Local' },
        { idea_id: 'blog-1', channel: 'owned_blog', title: 'Guía en el blog', subtitle: 'SEO' },
      ],
    },
    meta: { cache_outdated_vs_latest_scan: false },
  })
  api.adminListUserBrands?.mockResolvedValue({ brands: [{ id: 'brand-1', url: 'https://crecerank.com' }] })
  api.mcpAccountDiscovery?.mockResolvedValue({
    mcp_url: 'https://app.crecerank.com/mcp',
    docs: 'https://app.crecerank.com/integrations/mcp/docs',
  })
  api.mcpListGrants?.mockResolvedValue({
    grants: [{ id: 'g1', client_name: 'Claude', client_id: 'dcr_1', scope: ['mcp.read', 'mcp.write'] }],
  })
  api.mcpListCalls?.mockResolvedValue({
    calls: [{ id: 'c1', tool_name: 'crecerank_whoami', ok: true, created_at: '2026-01-01T10:00:00Z' }],
  })
  api.mcpRevokeGrant?.mockResolvedValue({ ok: true })
  api.mcpPending?.mockResolvedValue({
    rid: 'rid-1',
    client_name: 'Claude',
    redirect_host: 'claude.ai',
    loopback: false,
    authenticated: false,
    email: null,
  })
  api.mcpConsent?.mockResolvedValue({ redirect_to: 'https://claude.ai/api/mcp/auth_callback?code=abc' })
  api.mcpPublicDiscovery?.mockResolvedValue({ mcp_url: 'https://app.crecerank.com/mcp' })
  api.adminMcpCalls?.mockResolvedValue({ connected_grants: 1, total: 1, by_tool: [], calls: [] })
}

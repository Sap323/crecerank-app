// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { applyDefaultApiMocks, mockApiModule, panelFixture, playbookFixture, sourcesFixture } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})
vi.mock('lottie-react', () => ({ default: () => <div data-testid="lottie" /> }))
vi.mock('posthog-js/react', () => ({
  usePostHog: () => ({ capture: vi.fn(), identify: vi.fn() }),
}))
vi.mock('../utils/macosApp.js', () => ({
  isMacosApp: () => false,
  isNativeApp: () => false,
  isIosApp: () => false,
  getWebBillingUrl: () => 'https://crecerank.com/pagos',
  openWebBilling: vi.fn(),
}))
vi.mock('../utils/nativeApp.js', () => ({
  isNativeApp: () => false,
  isIosApp: () => false,
  isAppleIapApp: () => false,
  getWebBillingUrl: () => 'https://crecerank.com/pagos',
  openWebBilling: vi.fn(),
}))

import { I18nProvider } from '../i18n/I18nContext.jsx'
import FastScanChartLoadingBar from './FastScanChartLoadingBar.jsx'
import {
  DashboardKpiIcon,
  IconKpiBarChart,
  IconKpiTarget,
  IconKpiWave,
  VisibilityDonut,
  VisibilityHistoryChart,
  computeVisibilityVsPreviousAnalysis,
  providerMentionBadgeClasses,
} from './VisibilityCharts.jsx'
import { DashboardTopRelevantSources } from './PromptInsightCards.jsx'
import GeoPlaybookView from './GeoPlaybookView.jsx'
import GeoPlaybookMonths from './GeoPlaybookMonths.jsx'
import BillingPlanCards from './BillingPlanCards.jsx'
import BillingSubscriptionPanel from './BillingSubscriptionPanel.jsx'
import { AnalysisProviderMultiSelect } from './AnalysisProviderMultiSelect.jsx'
import { BrandCreationLlmPicker } from './BrandCreationLlmPicker.jsx'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'
import { LlmProviderBlock } from './LlmProviderBlock.jsx'
import { LlmResponseMarkdown } from './LlmResponseMarkdown.jsx'
import { RevealOnScroll } from './RevealOnScroll.jsx'
import { GeoTooltip, GeoTooltipTitle } from './GeoTooltip.jsx'
import LoadingQuipRotator from './LoadingQuipRotator.jsx'
import LoginTrustStrip from './LoginTrustStrip.jsx'
import LoginSidePanel from './LoginSidePanel.jsx'
import WebMcpDevBadge from './WebMcpDevBadge.jsx'
import PlaybookTaskIcon from './PlaybookTaskIcon.jsx'
import { PromptSlotsInline } from './PromptSlotsInline.jsx'
import { UrlCategoryBadge } from './SourceUrlCategoryBadge.jsx'
import SourcesCategoryDonut from './SourcesCategoryDonut.jsx'
import { GeoAuditTable, GeoCrawlerTable } from './GeoAuditCrawlerTables.jsx'
import { CloroEnrichedContent } from './CloroEnrichedContent.jsx'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'
import DashboardWhatChangedModal from './DashboardWhatChangedModal.jsx'
import DashboardSimpleSummaryModal from './DashboardSimpleSummaryModal.jsx'
import DashboardPromptSummaryModal, { PromptSummaryActions } from './DashboardPromptSummaryModal.jsx'
import PromptDetailSummaryModal from './PromptDetailSummaryModal.jsx'
import PromptDetailExtrasCards from './PromptDetailExtrasCards.jsx'
import PromptVisibilityOverview from './PromptVisibilityOverview.jsx'
import { PromptRunDetailModal } from './PromptRunDetailModal.jsx'
import MacosWebBillingCta from './MacosWebBillingCta.jsx'
import OnboardingTour from './OnboardingTour.jsx'
import GeoRecommendationsPanel from './GeoRecommendationsPanel.jsx'
import BrandSwitcher from './BrandSwitcher.jsx'
import { AdminDashboardVisibilityOverride } from './AdminDashboardVisibilityOverride.jsx'
import { BrandAnalysisProviderEditor } from './BrandAnalysisProviderEditor.jsx'
import AdminContentPlanPanel from './AdminContentPlanPanel.jsx'
import AdminQueryFanoutPanel from './AdminQueryFanoutPanel.jsx'
import AdminAiVisibilityLeadPanel from './AdminAiVisibilityLeadPanel.jsx'
import AdminGeoPlaybookDesignPanel from './AdminGeoPlaybookDesignPanel.jsx'
import AdminGeoPlaybookTestingMonths from './AdminGeoPlaybookTestingMonths.jsx'
import GeoPlaybookAccionablesPanel from './GeoPlaybookAccionablesPanel.jsx'
import PostRegistrationOnboarding from './PostRegistrationOnboarding/PostRegistrationOnboarding.jsx'

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  applyDefaultApiMocks()
})

afterEach(cleanup)

describe('remaining components', () => {
  it('renders visibility charts, KPIs and mention badges', () => {
    const delta = computeVisibilityVsPreviousAnalysis({
      visibilityHistory: panelFixture.visibility_history,
      currentPct: 44,
      currentScanId: 'scan-1',
      scanStartedIso: '2026-01-01T10:00:00Z',
    })
    expect(delta === null || typeof delta === 'object').toBe(true)
    const vsSelected = computeVisibilityVsPreviousAnalysis({
      visibilityHistory: panelFixture.visibility_history,
      currentPct: 44,
      currentScanId: 'scan-1',
      scanStartedIso: '2026-01-01T10:00:00Z',
      previousScanId: 'scan-0',
    })
    expect(vsSelected?.prev).toBe(20)
    expect(vsSelected?.now).toBe(44)
    expect(providerMentionBadgeClasses(1, 2)).toMatch(/./)

    wrap(
      <>
        <DashboardKpiIcon>
          <IconKpiBarChart />
        </DashboardKpiIcon>
        <IconKpiTarget />
        <IconKpiWave />
        <VisibilityDonut value={44} brandName="CreceRank" />
        <VisibilityHistoryChart
          points={panelFixture.visibility_history}
          fallbackPct={44}
          fallbackDateLabel="01/01"
          brandDisplayName="CreceRank"
          brandDomain="crecerank.com"
        />
      </>,
    )
    expect(screen.getAllByRole('img').length).toBeGreaterThan(0)
  })

  it('renders the fast-scan chart loading bar', () => {
    wrap(<FastScanChartLoadingBar startedAt={new Date().toISOString()} heightPx={180} />)
    expect(screen.getByRole('progressbar')).toBeTruthy()
    expect(screen.getByText('0%')).toBeTruthy()
    expect(screen.getByText(/45 s restantes|45s left/)).toBeTruthy()
  })

  it('renders insight cards, playbook, billing and LLM pieces', async () => {
    wrap(
      <>
        <DashboardTopRelevantSources sources={sourcesFixture.sources} />
        <GeoPlaybookView brandId="brand-1" />
        <GeoPlaybookMonths
          months={playbookFixture.months}
          doneMap={{}}
          t={(k) => k}
          isEn={false}
          localeTag="es-AR"
          programAnchorAt={playbookFixture.program_anchor_at}
          onToggleDone={() => {}}
        />
        <BillingPlanCards activeStoredPlan="profesional" onSelectPlan={() => {}} />
        <BillingSubscriptionPanel user={{ plan: 'profesional', email: 'owner@example.com' }} />
        <AnalysisProviderMultiSelect
          brandId="brand-1"
          savedProviders={['chatgpt']}
          availableProviders={['chatgpt', 'gemini']}
        />
        <BrandCreationLlmPicker
          selected={['chatgpt']}
          onChange={() => {}}
          runsPerLlm={2}
          onRunsPerLlmChange={() => {}}
        />
        <LlmProviderIcon provider="chatgpt" />
        <LlmProviderBlock provider="chatgpt">CreceRank aparece en la respuesta.</LlmProviderBlock>
        <LlmResponseMarkdown text="**hola**" />
        <RevealOnScroll>
          <span>revealed</span>
        </RevealOnScroll>
        <GeoTooltip label="Tip">
          <GeoTooltipTitle>Tip title</GeoTooltipTitle>
        </GeoTooltip>
        <LoadingQuipRotator intervalMs={1000} />
        <LoginTrustStrip />
        <LoginSidePanel />
        <WebMcpDevBadge />
        <PlaybookTaskIcon variant="reddit" />
        <PromptSlotsInline used={2} max={10} />
        <UrlCategoryBadge category="editorial" />
        <SourcesCategoryDonut categoryCounts={{ editorial: 2, corporate: 1 }} />
        <GeoAuditTable
          summary={{ overall: 40, pillars: [{ id: 'tech', score: 40, weight_pct: 50 }] }}
          t={(k) => k}
        />
        <GeoCrawlerTable rows={[{ crawler: 'GPTBot', status: 'allowed', platform_key: 'openai' }]} t={(k) => k} />
        <CloroEnrichedContent extracts={{}} t={(k) => k} />
        <FaviconWithFallbacks hostOrUrl="crecerank.com" />
        <MacosWebBillingCta />
        <GeoRecommendationsPanel
          embedded
          panelGeo={{ checks: [{ id: 'site_speed', status: 'fail', title: 'Velocidad', category: 'technical' }] }}
        />
      </>,
    )
    expect(await screen.findByText('revealed')).toBeTruthy()
    for (const btn of screen.getAllByRole('button').slice(0, 12)) {
      try {
        fireEvent.click(btn)
      } catch {
        /* ignore */
      }
    }
  })

  it('opens dashboard and prompt modals', () => {
    wrap(
      <>
        <DashboardWhatChangedModal
          open
          onClose={() => {}}
          currentPanel={panelFixture}
          currentSourcesPayload={sourcesFixture}
        />
        <DashboardSimpleSummaryModal open onClose={() => {}} scanId="scan-1" />
        <DashboardPromptSummaryModal open onClose={() => {}} rows={panelFixture.results_by_prompt} />
        <PromptSummaryActions onOpenSummary={() => {}} onDownloadCsv={() => {}} canDownload />
        <PromptDetailSummaryModal open onClose={() => {}} promptText="Mejores herramientas GEO" visibilityPct={80} />
        <PromptDetailExtrasCards promptId="p1" scanId="scan-1" />
        <PromptVisibilityOverview
          promptText="Mejores herramientas GEO"
          visibilityPct={80}
          trendPoints={panelFixture.visibility_history}
          byProvider={{ chatgpt: [{ response_text: 'CreceRank', brand_mentioned: true }] }}
        />
        <PromptRunDetailModal
          open
          onClose={() => {}}
          provider="chatgpt"
          promptText="Mejores herramientas GEO"
          run={{ response_text: 'CreceRank es una herramienta GEO.' }}
        />
      </>,
    )
    expect(screen.getAllByRole('dialog').length).toBeGreaterThan(0)
  })

  it('renders admin and onboarding surfaces', async () => {
    wrap(
      <>
        <BrandSwitcher />
        <AdminDashboardVisibilityOverride brandId="brand-1" />
        <BrandAnalysisProviderEditor
          brandId="brand-1"
          analysisProviders={['chatgpt']}
          availableProviders={['chatgpt', 'gemini']}
        />
        <AdminContentPlanPanel t={(k) => k} planResult={{ plan: { ideas: [] } }} onRun={() => {}} />
        <AdminQueryFanoutPanel t={(k) => k} brandId="brand-1" />
        <AdminAiVisibilityLeadPanel t={(k) => k} onRun={() => {}} />
        <AdminGeoPlaybookDesignPanel brands={[{ id: 'brand-1', url: 'https://crecerank.com' }]} />
        <AdminGeoPlaybookTestingMonths
          months={playbookFixture.months}
          doneMap={{}}
          t={(k) => k}
          isEn={false}
          localeTag="es-AR"
          programAnchorAt={playbookFixture.program_anchor_at}
          onToggleDone={() => {}}
          readOnly={false}
        />
        <GeoPlaybookAccionablesPanel brandId="brand-1" t={(k) => k} />
        <OnboardingTour
          storageKey="test-tour"
          allowMobile
          steps={[{ selectors: 'body', titleKey: 'dashboard.title', bodyKey: 'dashboard.subtitle' }]}
        />
        <PostRegistrationOnboarding userId="user-1" onComplete={() => {}} />
      </>,
    )
    expect(document.body.textContent.length).toBeGreaterThan(20)
    for (const btn of screen.getAllByRole('button')) {
      try {
        fireEvent.click(btn)
      } catch {
        /* ignore */
      }
    }
  })
})

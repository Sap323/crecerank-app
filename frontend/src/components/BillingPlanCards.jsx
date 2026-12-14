import { useState } from 'react'
import { useI18n } from '../i18n/I18nContext.jsx'

/** Alineado con app/plans.py (precios y límites). Anual = 9 meses (3 de regalo). */
export const PLAN_SPECS = {
  inicial: {
    prices: { usd: { month: 49, year: 441 }, eur: { month: 44, year: 396 } },
    maxBrands: 1,
    maxPrompts: 10,
    llmCount: 3,
    runsPerProvider: 2,
    providers: ['chatgpt', 'aioverview', 'gemini'],
  },
  profesional: {
    prices: { usd: { month: 89, year: 801 }, eur: { month: 78, year: 702 } },
    maxBrands: 2,
    maxPrompts: 20,
    llmCount: 5,
    runsPerProvider: 3,
    providers: ['chatgpt', 'aioverview', 'gemini', 'perplexity', 'aimode'],
  },
  agencia: {
    prices: { usd: { month: 299, year: 2691 }, eur: { month: 261, year: 2349 } },
    maxBrands: 5,
    maxPrompts: 20,
    llmCount: 5,
    runsPerProvider: 3,
    providers: ['chatgpt', 'aioverview', 'gemini', 'perplexity', 'aimode'],
  },
}

const PLAN_NAME_KEYS = {
  inicial: 'nameInicial',
  profesional: 'nameProfesional',
  agencia: 'nameAgencia',
}

const PLAN_FOOTER_KEYS = {
  inicial: ['featWeeklyAuto', 'featContentRecs', 'featMentionSites'],
  profesional: [
    'featWeeklyAuto',
    'featContentRecs',
    'featMentionSites',
    'featTechnicalFixes',
    'featReadyToPublish',
    'featAdvisoryMeeting',
  ],
  agencia: [
    'featWeeklyAuto',
    'featContentRecs',
    'featMentionSites',
    'featTechnicalFixes',
    'featReadyToPublish',
    'featAdvisoryMeeting',
  ],
}

const PAID_PLAN_IDS = ['inicial', 'profesional', 'agencia']

function requestsPerScan(spec) {
  return spec.maxPrompts * spec.llmCount * spec.runsPerProvider
}

const SPAIN_TIMEZONES = new Set(['Europe/Madrid', 'Atlantic/Canary', 'Africa/Ceuta'])

export function currencyForTimeZone(timeZone) {
  return SPAIN_TIMEZONES.has(timeZone) ? 'eur' : 'usd'
}

export function viewerBillingCurrency() {
  try {
    return currencyForTimeZone(Intl.DateTimeFormat().resolvedOptions().timeZone)
  } catch {
    return 'usd'
  }
}

function priceFor(spec, currency, interval) {
  const cur = currency === 'eur' ? 'eur' : 'usd'
  const iv = interval === 'year' ? 'year' : 'month'
  return spec.prices[cur][iv]
}

/** En anual, el número grande es el equivalente mensual (año / 12, redondeado). */
export function monthlyHeadlineAmount(prices, currency, interval) {
  const cur = currency === 'eur' ? 'eur' : 'usd'
  const row = prices[cur]
  if (interval === 'year') return Math.round(row.year / 12)
  return row.month
}

function IconBuilding({ className }) {
  return (
    <svg className={className} width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
      <path strokeLinecap="round" strokeLinejoin="round" d="M3 21h18M5 21V7l8-4v18M19 21V11l-6-4M9 9v.01M9 12v.01M9 15v.01M9 18v.01" />
    </svg>
  )
}

function IconPrompt({ className }) {
  return (
    <svg className={className} width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
      <path strokeLinecap="round" strokeLinejoin="round" d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
    </svg>
  )
}

function IconRefresh({ className }) {
  return (
    <svg className={className} width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
      <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
    </svg>
  )
}

function IconCpu({ className }) {
  return (
    <svg className={className} width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
      <path strokeLinecap="round" strokeLinejoin="round" d="M9 3v2m6-2v2M9 19v2m6-2v2M5 9H3m2 6H3m18-6h-2m2 6h-2M7 19h10a2 2 0 002-2V7a2 2 0 00-2-2H7a2 2 0 00-2 2v10a2 2 0 002 2zM9 9h6v6H9V9z" />
    </svg>
  )
}

function IconCheckBadge({ className }) {
  return (
    <svg className={className} width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
      <circle cx="12" cy="12" r="9" />
      <path d="m8 12 2.5 2.5L16 9.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function SegmentedControl({ options, value, onChange, disabled, ariaLabel }) {
  return (
    <div
      role="group"
      aria-label={ariaLabel}
      className="inline-flex rounded-xl border border-zinc-200 bg-zinc-100/80 p-0.5 dark:border-white/12 dark:bg-zinc-950/60"
    >
      {options.map((opt) => {
        const active = value === opt.value
        return (
          <button
            key={opt.value}
            type="button"
            disabled={disabled}
            onClick={() => onChange(opt.value)}
            className={`relative rounded-[10px] px-3 py-1.5 text-xs font-semibold transition disabled:opacity-50 sm:px-3.5 ${
              active
                ? 'bg-white text-zinc-950 shadow-sm dark:bg-zinc-800 dark:text-white'
                : 'text-zinc-500 hover:text-zinc-800 dark:text-zinc-400 dark:hover:text-zinc-200'
            }`}
          >
            {opt.label}
            {opt.badge ? (
              <span
                className={`ml-1.5 rounded-full px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide ${
                  active
                    ? 'bg-emerald-500/15 text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-200'
                    : 'bg-zinc-200/80 text-zinc-600 dark:bg-white/10 dark:text-zinc-400'
                }`}
              >
                {opt.badge}
              </span>
            ) : null}
          </button>
        )
      })}
    </div>
  )
}

function LlmLogos({ t, providers = [] }) {
  const items = []
  if (providers.includes('chatgpt')) {
    items.push({ src: '/llm/openai.svg', label: t('perfil.billing.planCard.modelChatgpt') })
  }
  if (providers.includes('aioverview')) {
    items.push({ src: '/llm/google.svg', label: t('perfil.billing.planCard.modelOverview') })
  }
  if (providers.includes('gemini')) {
    items.push({ src: '/llm/gemini.svg', label: t('perfil.billing.planCard.modelGemini') })
  }
  if (providers.includes('perplexity')) {
    items.push({ src: '/llm/perplexity.png', label: t('perfil.billing.planCard.modelPerplexity') })
  }
  if (providers.includes('aimode')) {
    items.push({ src: '/llm/google.svg', label: t('perfil.billing.planCard.modelAimode') })
  }
  return (
    <div className="mt-3 flex flex-wrap items-start gap-4 sm:gap-5">
      {items.map(({ src, label }) => (
        <div key={label} className="flex w-[4.5rem] flex-col items-center gap-1.5">
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-zinc-200 bg-white p-2 shadow-sm dark:border-white/10 dark:bg-zinc-900">
            <img src={src} alt={label} width={32} height={32} className="h-8 w-8 object-contain" />
          </div>
          <span className="flex h-8 w-full items-start justify-center text-center text-[10px] font-medium leading-tight text-zinc-600 dark:text-zinc-400">
            {label}
          </span>
        </div>
      ))}
    </div>
  )
}

function PlanCard({
  planId,
  spec,
  recommended,
  isCurrentPlan,
  contractingPlan,
  parentDisabled,
  interval,
  currency,
  onSelectPlan,
  t,
  money,
  footerKeys,
  appleMode = false,
  appleOffers = null,
}) {
  const busy = contractingPlan === planId
  const anyBusy = !!contractingPlan || parentDisabled
  const reqs = requestsPerScan(spec)
  const isYear = interval === 'year'
  const offer = appleMode ? appleOffers?.[`${planId}:${interval}`] || null : null
  const offerAmount = offer ? Number(offer.price) : NaN
  const offerCurrency = (offer?.currency || currency || 'usd').toLowerCase()
  const amount = appleMode ? null : priceFor(spec, currency, interval)
  // App Store: el importe que cobra Apple es el precio grande; el equivalente mensual va en chico.
  const applePrice = appleMode ? offer?.displayPrice || (Number.isFinite(offerAmount) ? money(offerAmount, offerCurrency) : '') : ''
  const appleMonthlyEquivalent =
    appleMode && isYear && Number.isFinite(offerAmount) && offerAmount > 0
      ? money(Math.round((offerAmount / 12) * 100) / 100, offerCurrency)
      : ''
  const priceFmt = appleMode
    ? applePrice || t('perfil.billing.apple.pricePending')
    : money(monthlyHeadlineAmount(spec.prices, currency, interval), currency)
  const billedFmt = !appleMode && isYear ? money(amount, currency) : null

  const metrics = [
    { Icon: IconBuilding, label: t('perfil.billing.planCard.metricBrands'), value: String(spec.maxBrands) },
    { Icon: IconPrompt, label: t('perfil.billing.planCard.metricPrompts'), value: String(spec.maxPrompts) },
    { Icon: IconRefresh, label: t('perfil.billing.planCard.metricRequests'), value: String(reqs) },
    { Icon: IconCpu, label: t('perfil.billing.planCard.metricModels'), value: String(spec.llmCount) },
  ]

  const borderClass = isCurrentPlan
    ? 'border-emerald-500 dark:border-emerald-500 ring-1 ring-emerald-500/30 shadow-[0_0_0_1px_rgba(16,185,129,0.12)]'
    : recommended
      ? 'border-blue-500 dark:border-blue-500 ring-1 ring-blue-500/25 shadow-[0_0_0_1px_rgba(59,130,246,0.12)]'
      : 'border-zinc-200/90 dark:border-white/12'

  const ctaClass = recommended
    ? 'rounded-xl bg-zinc-900 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-zinc-800 disabled:opacity-50 dark:bg-crece-mint dark:text-zinc-950 dark:hover:bg-crece-mint-hover'
    : 'rounded-xl border border-zinc-200 bg-white px-4 py-2.5 text-sm font-semibold text-zinc-700 shadow-sm transition hover:bg-zinc-50 disabled:opacity-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:bg-zinc-800'

  return (
    <div
      className={`flex flex-col rounded-2xl border bg-white p-5 sm:p-6 dark:bg-zinc-900/80 ${borderClass}`}
    >
      <div className="space-y-1">
        <p className="text-xs font-medium uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
          {t(`perfil.billing.planCard.${PLAN_NAME_KEYS[planId] || 'nameInicial'}`)}
        </p>
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0">
          <span className="text-3xl font-bold tracking-tight text-zinc-950 dark:text-white">{priceFmt}</span>
          {appleMode && !applePrice ? null : (
            <span className="text-sm text-zinc-500 dark:text-zinc-400">
              {t(appleMode && isYear ? 'perfil.billing.planCard.perYear' : 'perfil.billing.planCard.perMonth')}
            </span>
          )}
        </div>
        {appleMode ? (
          <>
            <p className="text-xs text-zinc-500 dark:text-zinc-400">
              {t(isYear ? 'perfil.billing.apple.termYear' : 'perfil.billing.apple.termMonth')}
            </p>
            {appleMonthlyEquivalent ? (
              <p className="text-xs text-zinc-500 dark:text-zinc-400">
                {t('perfil.billing.apple.monthlyEquivalent', { amount: appleMonthlyEquivalent })}
              </p>
            ) : null}
          </>
        ) : isYear ? (
          <p className="text-xs text-zinc-500 dark:text-zinc-400">
            {t('perfil.billing.planCard.billedYearly', { amount: billedFmt })}
          </p>
        ) : null}
        {appleMode ? null : isYear ? (
          <p className="text-xs font-medium text-emerald-700 dark:text-emerald-300">
            {t('perfil.billing.planCard.threeMonthsFree')}
          </p>
        ) : (
          <p className="text-xs text-zinc-500 dark:text-zinc-400">{t('perfil.billing.planCard.cancelAnytime')}</p>
        )}
        {isCurrentPlan ? (
          <span className="inline-block rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-200">
            {t('perfil.billing.planCard.currentPlan')}
          </span>
        ) : recommended ? (
          <span className="inline-block rounded-full bg-blue-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-blue-700 dark:bg-blue-500/20 dark:text-blue-300">
            {t('perfil.billing.planCard.recommended')}
          </span>
        ) : null}
      </div>

      <div className="my-5 border-t border-zinc-100 dark:border-white/10" />

      <ul className="space-y-0">
        {metrics.map(({ Icon, label, value }, i) => (
          <li
            key={i}
            className="flex items-center gap-3 border-b border-zinc-100 py-3 last:border-b-0 dark:border-white/[0.06]"
          >
            <Icon className="shrink-0 text-zinc-400 dark:text-zinc-500" />
            <span className="min-w-0 flex-1 text-sm text-zinc-500 dark:text-zinc-400">{label}</span>
            <span className="shrink-0 text-sm font-semibold tabular-nums text-zinc-950 dark:text-zinc-100">{value}</span>
          </li>
        ))}
      </ul>

      <div className="mt-5 rounded-xl border border-zinc-100 bg-zinc-50/80 p-4 dark:border-white/10 dark:bg-zinc-950/50">
        <ul className="space-y-0">
          {footerKeys.map((key) => (
            <li
              key={key}
              className="flex items-center gap-3 border-b border-zinc-100 py-3 last:border-b-0 dark:border-white/[0.06]"
            >
              <IconCheckBadge className="shrink-0 text-zinc-400 dark:text-zinc-500" />
              <span className="min-w-0 flex-1 text-sm text-zinc-800 dark:text-zinc-200">
                {t(`perfil.billing.planCard.${key}`)}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div className="mt-5">
        <button
          type="button"
          disabled={isCurrentPlan || anyBusy || (appleMode && !offer)}
          onClick={() => onSelectPlan(planId, { interval, currency })}
          className={`w-full ${isCurrentPlan ? 'rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm font-semibold text-emerald-900 opacity-100 dark:border-emerald-800/50 dark:bg-emerald-950/40 dark:text-emerald-100' : ctaClass}`}
        >
          {isCurrentPlan
            ? t('perfil.billing.planCard.currentPlan')
            : busy
              ? t('perfil.billing.contratarBusy')
              : appleMode
                ? t('perfil.billing.apple.subscribe')
                : t('perfil.billing.contratar')}
        </button>
      </div>

      <div className="mt-5 rounded-xl border border-zinc-100 bg-zinc-50/80 p-4 dark:border-white/10 dark:bg-zinc-950/50">
        <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
          {t('perfil.billing.planCard.modelsSectionTitle')}
        </p>
        <div className="mt-2 flex flex-wrap gap-2">
          <span className="rounded-full border border-zinc-200 bg-white px-2 py-0.5 text-[10px] font-medium text-zinc-600 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-300">
            {t('perfil.billing.planCard.badgeRuns', { n: String(spec.runsPerProvider) })}
          </span>
          <span className="rounded-full bg-blue-500 px-2 py-0.5 text-[10px] font-semibold text-white">
            {t('perfil.billing.planCard.badgeWebUi')}
          </span>
        </div>
        <p className="mt-2 text-xs text-zinc-500 dark:text-zinc-400">{t('perfil.billing.planCard.modelsPick')}</p>
        <LlmLogos t={t} providers={spec.providers} />
      </div>
    </div>
  )
}

/**
 * Tarjetas de planes Inicial / Profesional / Agencia (estilo comparación: métricas, modelos, checklist).
 * @param {(plan: string, opts?: { interval?: string, currency?: string }) => void} onSelectPlan
 */
export default function BillingPlanCards({
  activeStoredPlan = null,
  contractingPlan,
  onSelectPlan,
  disabled: parentDisabled = false,
  currency: currencyProp = null,
  appleMode = false,
  appleOffers = null,
}) {
  const { t, localeTag } = useI18n()
  const [billingInterval, setBillingInterval] = useState('year')
  const [currency, setCurrency] = useState(() =>
    currencyProp === 'eur' || currencyProp === 'usd' ? currencyProp : viewerBillingCurrency(),
  )

  const money = (amount, cur) =>
    new Intl.NumberFormat(localeTag || 'es', {
      style: 'currency',
      currency: (cur || 'usd').toUpperCase(),
      maximumFractionDigits: amount % 1 === 0 ? 0 : 2,
    }).format(amount)

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl
          ariaLabel={t('perfil.billing.planCard.intervalLabel')}
          disabled={parentDisabled || !!contractingPlan}
          value={billingInterval}
          onChange={setBillingInterval}
          options={[
            { value: 'month', label: t('perfil.billing.planCard.intervalMonth') },
            {
              value: 'year',
              label: t('perfil.billing.planCard.intervalYear'),
              // El "3 meses gratis" sale de los precios web; los de App Store pueden no coincidir.
              badge: appleMode ? null : t('perfil.billing.planCard.intervalYearBadge'),
            },
          ]}
        />
        {appleMode ? null : (
          <SegmentedControl
            ariaLabel={t('perfil.billing.planCard.currencyLabel')}
            disabled={parentDisabled || !!contractingPlan}
            value={currency}
            onChange={setCurrency}
            options={[
              { value: 'usd', label: 'USD' },
              { value: 'eur', label: 'EUR' },
            ]}
          />
        )}
      </div>

      <div className="grid gap-5 lg:grid-cols-3 lg:gap-5">
        {PAID_PLAN_IDS.map((planId) => (
          <PlanCard
            key={planId}
            planId={planId}
            spec={PLAN_SPECS[planId]}
            recommended={planId === 'profesional'}
            isCurrentPlan={activeStoredPlan === planId}
            contractingPlan={contractingPlan}
            parentDisabled={parentDisabled}
            interval={billingInterval}
            currency={currency}
            onSelectPlan={onSelectPlan}
            t={t}
            money={money}
            footerKeys={PLAN_FOOTER_KEYS[planId]}
            appleMode={appleMode}
            appleOffers={appleOffers}
          />
        ))}
      </div>
    </div>
  )
}

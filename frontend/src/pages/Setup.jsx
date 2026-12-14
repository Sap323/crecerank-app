import { useState, useEffect, useMemo, useRef } from 'react'
import { useNavigate, useOutletContext, useSearchParams } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'
import {
  getBrand,
  getCountries,
  createBrand,
  suggest,
  suggestPromptOnly,
  fetchCorpusPrompts,
  updateVariations,
  updatePrompts,
  runScan,
  getScanStatus,
  markPostRegistrationOnboardingSeen,
} from '../api'
import {
  FALLBACK_COUNTRIES,
  countryCodeForTypedInitial,
  countryFlagEmoji,
  dialCodeForCountry,
} from '../countriesData'
import { useScanRunning } from '../ScanRunningContext.jsx'
import {
  celebrateScanComplete,
  dispatchScanCompletedEvent,
} from '../utils/scanCompleteCelebration.js'
import { isAppleIapApp, isIosApp, isNativeApp } from '../utils/nativeApp.js'
import { capturePosthogOnce } from '../utils/posthogUser.js'
import { trackGaEvent, trackMetaCustom } from '../utils/googleTag.js'
import { normalizeBrandUrl, useBrandUrlValidation } from '../utils/brandUrlValidation.js'
import { useI18n } from '../i18n/I18nContext.jsx'
import PostRegistrationOnboarding from '../components/PostRegistrationOnboarding/PostRegistrationOnboarding.jsx'
import {
  readPostRegistrationOnboardingDone,
  readSimPostRegPreviewDismissed,
} from '../utils/onboardingStorage.js'
import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from '../constants/promptLimits.js'
import { profilePaymentsPath } from '../utils/profilePaymentsNav.js'
import { estimatedScanMinutes, scanLlmCountForBrand } from '../utils/scanEstimates.js'
import { applyCorpusPrompt } from '../utils/corpusPrompt.js'
import {
  DEFAULT_RUNS_PER_LLM,
  defaultAdminScanProviderSelection,
  isAdminPlanUser,
} from '../utils/adminScanProviders.js'

const GlobeIcon = () => (
  <svg className="w-5 h-5 text-crece-muted shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 12a9 9 0 01-9 9m9-9a9 9 0 00-9-9m9 9H3m9 9a9 9 0 01-9-9m9 9c1.657 0 3-4.03 3-9s-1.343-9-3-9m0 18c-1.657 0-3-4.03-3-9s1.343-9 3-9m-9 9a9 9 0 019-9" />
  </svg>
)
function linesFromApiPrompts(prompts, maxSlots, { unlimited = false } = {}) {
  const raw = prompts || []
  const arr = raw.map((p) => ({
    text: typeof p === 'string' ? p : p?.text || '',
    included:
      typeof p === 'string' ? true : p.included_in_scan === true,
    promptSet: typeof p === 'string' || p?.prompt_set !== 'secondary' ? 'primary' : 'secondary',
  }))
  if (unlimited) {
    if (!arr.length) arr.push({ text: '', included: true, promptSet: 'primary' })
    return arr
  }
  const n = Math.max(1, maxSlots || 1)
  while (arr.length < n) arr.push({ text: '', included: true, promptSet: 'primary' })
  return arr.slice(0, n)
}

function mapSuggestToLines(pr, maxSlots, { unlimited = false } = {}) {
  const arr = (pr || []).map((x) => ({
    text: typeof x === 'string' ? x : x?.text || '',
    included: typeof x === 'string' ? true : x?.included_in_scan !== false,
    promptSet: typeof x === 'object' && x?.prompt_set === 'secondary' ? 'secondary' : 'primary',
  }))
  if (unlimited) {
    if (!arr.length) arr.push({ text: '', included: true, promptSet: 'primary' })
    return arr
  }
  const n = Math.max(1, maxSlots || 1)
  while (arr.length < n) arr.push({ text: '', included: true, promptSet: 'primary' })
  return arr.slice(0, n)
}

export default function Setup({ onFirstScanDone }) {
  const { t } = useI18n()
  const { user, simulateFirstTimeUser } = useOutletContext() || {}
  const posthog = usePostHog()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const fromNuevaMarca = searchParams.get('from') === 'nueva'
  const { notifyScanStarted, refreshScanRunning } = useScanRunning()
  const [step, setStep] = useState(1)
  const [countries, setCountries] = useState([])
  const [url, setUrl] = useState('https://')
  const [countryIso, setCountryIso] = useState('AR')
  const [phoneLocal, setPhoneLocal] = useState('')
  const [phoneCountryIso, setPhoneCountryIso] = useState('AR')
  const phoneCountrySyncedRef = useRef(true)
  const [brand, setBrand] = useState(null)
  const [variations, setVariations] = useState([])
  const [variationInput, setVariationInput] = useState('')
  const [promptLines, setPromptLines] = useState([{ text: '', included: true, promptSet: 'primary' }])
  const [corpusOffer, setCorpusOffer] = useState(null)
  const [corpusNotice, setCorpusNotice] = useState('')
  const [running, setRunning] = useState(false)
  const [runProgress, setRunProgress] = useState(0)
  const [starting, setStarting] = useState(false)
  /** Lugar en cola mostrado al usuario: queue_index del API + 1; null si ejecuta o aún no hay dato. */
  const [queuePlace, setQueuePlace] = useState(null)
  const runIntervalsRef = useRef({ progress: null, poll: null })
  const overlayDoneRef = useRef(false)

  const clearRunIntervals = () => {
    const { progress, poll } = runIntervalsRef.current
    if (progress != null) clearInterval(progress)
    if (poll != null) clearInterval(poll)
    runIntervalsRef.current = { progress: null, poll: null }
  }

  /** Cerrar el modal sin cancelar el análisis en el servidor (sigue en background + email). */
  const dismissRunOverlay = () => {
    overlayDoneRef.current = true
    clearRunIntervals()
    setRunning(false)
    setQueuePlace(null)
    void refreshScanRunning()
  }

  useEffect(() => {
    if (!running) return
    const onBeforeUnload = (e) => {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [running])

  useEffect(() => () => clearRunIntervals(), [])
  const [suggesting, setSuggesting] = useState(false)
  const [showPromptBulk, setShowPromptBulk] = useState(false)
  const [promptBulk, setPromptBulk] = useState('')
  const [idealExamplesOpen, setIdealExamplesOpen] = useState(false)
  const [error, setError] = useState('')
  const [brandLoaded, setBrandLoaded] = useState(false)
  const [showPostRegOnboarding, setShowPostRegOnboarding] = useState(false)

  const { ensureValid: ensureBrandUrlValid } = useBrandUrlValidation(url, {
    enabled: step === 1,
  })

  const brandDomainKey = (raw) => {
    const value = (raw || '').trim()
    if (!value) return ''
    try {
      return new URL(value.includes('://') ? value : `https://${value}`).hostname.replace(/^www\./i, '').toLowerCase()
    } catch {
      return value.toLowerCase()
    }
  }

  const willCreateNewBrandOnStep1 =
    !brand?.brand_id || brandDomainKey(url) !== brandDomainKey(brand?.url)

  const maxSlots = brand?.max_prompt_slots || 1
  const isAdminPlan = !!brand?.is_admin_plan
  const companionIos = (isIosApp() || user?.ios_companion) && !isAppleIapApp()
  const isTrialPlan = !isAdminPlan && (user?.plan === 'prueba' || companionIos)

  useEffect(() => {
    if (!isTrialPlan || step !== 2 || !brand?.brand_id) {
      setCorpusOffer(null)
      return undefined
    }
    let cancel = false
    fetchCorpusPrompts()
      .then((data) => {
        if (!cancel) setCorpusOffer(data && data.ready ? data : null)
      })
      .catch(() => {
        if (!cancel) setCorpusOffer(null)
      })
    return () => {
      cancel = true
    }
  }, [isTrialPlan, step, brand?.brand_id])

  const selectedPromptCount = useMemo(() => {
    const withText = promptLines.filter((p) => (p.text || '').trim())
    return withText.filter((p) => p.included).length
  }, [promptLines])

  const overlayLlmCount = useMemo(() => scanLlmCountForBrand(brand), [brand])
  const overlayEstimatedMinutes = useMemo(
    () => estimatedScanMinutes(selectedPromptCount),
    [selectedPromptCount],
  )

  /** Si nunca terminó un análisis: mostramos video intro en el overlay; sin botón de cerrar (el scan corre en background). */
  const pastFirstRunGate =
    !simulateFirstTimeUser && Boolean(user?.has_any_completed_scan || user?.has_shared_brand_access)
  const showFirstRunIntroVideo = !pastFirstRunGate
  const needsPhone =
    Boolean(simulateFirstTimeUser) || (!pastFirstRunGate && !(user?.phone || '').trim())
  const phoneCountryList = countries.length ? countries : FALLBACK_COUNTRIES

  useEffect(() => {
    if (phoneCountrySyncedRef.current) {
      setPhoneCountryIso(countryIso)
    }
  }, [countryIso])

  useEffect(() => {
    if ((user?.phone || '').trim()) {
      setPhoneLocal('')
    }
  }, [user?.phone])

  useEffect(() => {
    if ((isNativeApp() || user?.native_app_free) && !isAppleIapApp()) return
    if (user?.trial_extra_scan_blocked) {
      navigate(profilePaymentsPath({ reason: 'trial_second_scan' }), { replace: true })
    }
  }, [user?.trial_extra_scan_blocked, user?.native_app_free, navigate])

  useEffect(() => {
    getCountries()
      .then((list) => {
        if (Array.isArray(list) && list.length > 0) setCountries(list)
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    getBrand()
      .then((b) => {
        if (b) {
          setBrand(b)
          const u = (b.url || '').trim()
          setUrl(u || 'https://')
          setCountryIso(b.country_iso || 'AR')
          setVariations(b.variations || [])
          setPromptLines(linesFromApiPrompts(b.prompts, b.max_prompt_slots, { unlimited: !!b.is_admin_plan }))
          if (b.brand_id) {
            capturePosthogOnce(posthog, 'brand_created', {
              brand_id: b.brand_id,
              url: b.url,
              country_iso: b.country_iso,
              source: 'existing',
            }, `brand_created.${b.brand_id}`)
          }
        }
      })
      .finally(() => setBrandLoaded(true))
  }, [posthog])

  const userId = user?.id ?? user?.user_id
  const isSimPreview = Boolean(simulateFirstTimeUser && user?.is_platform_admin)

  const postRegOnboardingSeen =
    Boolean(user?.post_registration_onboarding_done) ||
    readPostRegistrationOnboardingDone(userId)

  useEffect(() => {
    if (!brandLoaded || !user || pastFirstRunGate) {
      setShowPostRegOnboarding(false)
      return
    }

    if (isSimPreview) {
      setShowPostRegOnboarding(!readSimPostRegPreviewDismissed())
      return
    }

    if (postRegOnboardingSeen || brand?.brand_id) {
      setShowPostRegOnboarding(false)
      return
    }

    setShowPostRegOnboarding(true)
  }, [
    brandLoaded,
    user,
    pastFirstRunGate,
    brand?.brand_id,
    isSimPreview,
    postRegOnboardingSeen,
  ])

  /** Si ya creó marca sin pasar por el onboarding, marcarlo visto en servidor (una sola vez). */
  useEffect(() => {
    if (!brandLoaded || !userId || !brand?.brand_id) return
    if (isSimPreview || postRegOnboardingSeen) return
    writePostRegistrationOnboardingDone(userId)
    void markPostRegistrationOnboardingSeen().catch(() => {})
  }, [brandLoaded, brand?.brand_id, userId, postRegOnboardingSeen, isSimPreview])

  const addVariation = () => {
    const v = variationInput.trim()
    if (v && !variations.includes(v)) {
      setVariations([...variations, v])
      setVariationInput('')
    }
  }

  const removeVariation = (v) => setVariations(variations.filter((x) => x !== v))

  const setLineText = (idx, text) => {
    const capped = String(text ?? '').slice(0, ANALYSIS_PROMPT_MAX_LEN)
    setPromptLines((prev) => prev.map((l, i) => (i === idx ? { ...l, text: capped } : l)))
  }

  const toggleLineIncluded = (idx) => {
    setPromptLines((prev) => prev.map((l, i) => (i === idx ? { ...l, included: !l.included } : l)))
  }

  const setLinePromptSet = (idx, promptSet) => {
    const value = promptSet === 'secondary' ? 'secondary' : 'primary'
    setPromptLines((prev) => prev.map((l, i) => (i === idx ? { ...l, promptSet: value } : l)))
  }

  const visiblePromptLines = isAdminPlan ? promptLines : promptLines.slice(0, maxSlots)

  const placeCorpusPrompt = (text) => {
    const { lines, placed } = applyCorpusPrompt(promptLines, text, maxSlots)
    if (!placed) {
      setCorpusNotice(t('setup.corpusFull'))
      return
    }
    setCorpusNotice('')
    setPromptLines(lines)
  }
  const allPromptsIncluded =
    visiblePromptLines.length > 0 && visiblePromptLines.every((l) => l.included)

  const setAllPromptsIncluded = (included) => {
    setPromptLines((prev) =>
      prev.map((l, i) => (isAdminPlan || i < maxSlots ? { ...l, included } : l)),
    )
  }

  const clearAllPrompts = () => {
    const n = isAdminPlan ? 1 : Math.max(1, maxSlots || 1)
    setPromptLines(Array.from({ length: n }, () => ({ text: '', included: true, promptSet: 'primary' })))
    setPromptBulk('')
  }

  const applyPromptBulkPaste = () => {
    const lines = promptBulk
      .split(/\r?\n/)
      .map((s) => s.trim().slice(0, ANALYSIS_PROMPT_MAX_LEN))
      .filter(Boolean)
    if (!lines.length) return
    setPromptLines((prev) => {
      const n = isAdminPlan ? Math.max(prev.length, lines.length, 1) : Math.max(1, maxSlots || 1)
      const base = prev.map((p) => ({ ...p }))
      while (base.length < n) base.push({ text: '', included: true, promptSet: 'primary' })
      const capped = isAdminPlan ? base : base.slice(0, n)
      return capped.map((row, i) => (i < lines.length ? { ...row, text: lines[i] } : row))
    })
    setPromptBulk('')
    setShowPromptBulk(false)
  }

  const handleStep1 = async () => {
    setError('')
    if (needsPhone && !phoneLocal.trim()) {
      setError(t('setup.errors.phoneRequired'))
      return
    }
    setSuggesting(true)
    try {
      const normalizedUrl = await ensureBrandUrlValid(url)
      setUrl(normalizedUrl)
      const createPayload = { url: normalizedUrl, country_iso: countryIso, keywords: [] }
      if (needsPhone) {
        createPayload.phone = phoneLocal.trim()
        createPayload.phone_country_iso = phoneCountryIso
      }
      if (isAdminPlanUser(user) && willCreateNewBrandOnStep1) {
        createPayload.analysis_providers = defaultAdminScanProviderSelection()
        createPayload.runs_per_llm = DEFAULT_RUNS_PER_LLM
      }
      const createRes = await createBrand(createPayload)
      setBrand((prev) => ({ ...prev, brand_id: createRes.brand_id, ...createRes }))
      const b = await getBrand()
      if (!b) throw new Error(t('setup.errors.loadBrand'))
      setBrand(b)
      setVariations(b.variations || [])
      setPromptLines(linesFromApiPrompts(b.prompts, b.max_prompt_slots, { unlimited: !!b.is_admin_plan }))

      const hasSavedConfig = (b.variations?.length ?? 0) > 0 || (b.prompts?.length ?? 0) > 0
      if (!hasSavedConfig) {
        const suggestRes = await suggest()
        setVariations(suggestRes.variations || [])
        const pr = suggestRes.prompts || []
        setPromptLines(mapSuggestToLines(pr, b.max_prompt_slots, { unlimited: !!b.is_admin_plan }))
      } else if (
        !(b.prompts || []).some((p) => (typeof p === 'string' ? p : p?.text || '').trim())
      ) {
        const res = await suggestPromptOnly()
        const pr = res.prompts || []
        setPromptLines(mapSuggestToLines(pr, b.max_prompt_slots, { unlimited: !!b.is_admin_plan }))
      }
      capturePosthogOnce(
        posthog,
        'brand_created',
        {
          brand_id: createRes.brand_id,
          url,
          country_iso: countryIso,
          keyword_count: (createRes.keywords || b.keywords || []).length,
          source: 'setup_step1',
        },
        `brand_created.${createRes.brand_id}`,
      )
      trackGaEvent('crea_marca_nueva')
      trackMetaCustom('CreaMarcaNueva')
      setStep(2)
    } catch (e) {
      setError(e.message)
    } finally {
      setSuggesting(false)
    }
  }

  const handleRun = async () => {
    setError('')
    if (brand?.can_run_scans === false) {
      setError(t('setup.errors.notBrandOwnerRun'))
      return
    }
    const slice = isAdminPlan ? promptLines : promptLines.slice(0, maxSlots)
    const adminUser = isAdminPlanUser(user)
    const prepared = slice.map((p) => ({
      text: (p.text || '').trim(),
      included_in_scan: !!p.included,
      prompt_set: adminUser && p.promptSet === 'secondary' ? 'secondary' : 'primary',
    }))
    const withText = prepared.filter((p) => p.text)
    if (!withText.length) {
      setError(t('setup.errors.needPrompt'))
      return
    }
    if (!withText.some((p) => p.included_in_scan)) {
      setError(t('setup.errors.needIncludedInScan'))
      return
    }
    for (let i = 0; i < withText.length; i++) {
      const tx = withText[i].text
      if (
        tx.length < ANALYSIS_PROMPT_MIN_LEN ||
        tx.length > ANALYSIS_PROMPT_MAX_LEN
      ) {
        setError(
          t('setup.errors.promptLength', {
            n: i + 1,
            min: ANALYSIS_PROMPT_MIN_LEN,
            max: ANALYSIS_PROMPT_MAX_LEN,
          }),
        )
        return
      }
    }

    const nRun = withText.filter((p) => p.included_in_scan).length
    const useFastScan = true
    const skipOverlay = useFastScan
    overlayDoneRef.current = false
    setStarting(true)
    setRunProgress(0)
    setQueuePlace(null)
    if (!skipOverlay) setRunning(true)

    const startTime = Date.now()
    const totalRequests = Math.max(1, nRun) * 9
    const estimatedMs = totalRequests * 66 * 1000
    let pollInterval = null

    const cleanup = () => {
      clearRunIntervals()
      setRunning(false)
      setStarting(false)
      setQueuePlace(null)
      void refreshScanRunning()
    }

    const goToLiveDashboard = () => {
      overlayDoneRef.current = true
      clearRunIntervals()
      setRunning(false)
      setStarting(false)
      setQueuePlace(null)
      onFirstScanDone?.()
      void refreshScanRunning()
      navigate('/dashboard', { replace: true })
    }

    if (!skipOverlay) {
      const progressInterval = setInterval(() => {
        if (overlayDoneRef.current) {
          clearInterval(progressInterval)
          return
        }
        const elapsed = Date.now() - startTime
        const pct = Math.min(89, Math.round((elapsed / estimatedMs) * 89))
        setRunProgress(pct)
      }, 100)
      runIntervalsRef.current.progress = progressInterval
    }

    try {
      const bid = brand?.brand_id
      if (!bid) throw new Error(t('setup.errors.noBrand'))
      await updateVariations(bid, variations)
      await updatePrompts(bid, prepared)
      const res = await runScan(bid, { fastScan: useFastScan })
      if (!res.scan_id) throw new Error(t('setup.errors.startScan'))
      notifyScanStarted(res.scan_id)
      posthog?.capture('scan_started', { brand_id: bid, prompt_count: nRun, fast_scan: Boolean(res.fast_scan) })
      if (res.fast_scan || skipOverlay) {
        goToLiveDashboard()
        return
      }

      pollInterval = setInterval(async () => {
        try {
          const s = await getScanStatus(res.scan_id)
          if (s.status === 'queued' && typeof s.queue_index === 'number') {
            setQueuePlace(s.queue_index + 1)
          } else if (s.status === 'running') {
            setQueuePlace(null)
          }
          if (s.status === 'failed') {
            overlayDoneRef.current = true
            cleanup()
            posthog?.capture('scan_failed', { scan_id: res.scan_id, error: s.error })
            setError(s.error || t('setup.errors.scanFailed'))
            return
          }
          if (s.status === 'completed') {
            overlayDoneRef.current = true
            clearRunIntervals()
            setRunning(false)
            setStarting(false)
            void refreshScanRunning()
            celebrateScanComplete({
              scanId: res.scan_id,
              brandUrl: brand?.url,
              source: 'setup-poll',
            })
            dispatchScanCompletedEvent({ scanId: res.scan_id, brandUrl: brand?.url })
            setRunProgress(100)
            onFirstScanDone?.()
            setTimeout(() => navigate('/dashboard', { replace: true }), 100)
          }
        } catch (e) {
          overlayDoneRef.current = true
          cleanup()
          setError(e.message || t('common.error'))
        }
      }, 2000)
      runIntervalsRef.current.poll = pollInterval
    } catch (e) {
      overlayDoneRef.current = true
      cleanup()
      if (e?.code === 'TRIAL_ONE_SCAN_LIMIT' && !isNativeApp()) {
        navigate(profilePaymentsPath({ reason: 'trial_second_scan' }))
        return
      }
      if (e?.code === 'SCAN_LLM_NOT_CONFIGURED') {
        setError(t('setup.errors.scanLlmNotConfigured'))
        return
      }
      setError(e.message)
    }
  }

  if (showPostRegOnboarding) {
    return (
      <PostRegistrationOnboarding
        userId={userId}
        simulatePreview={isSimPreview}
        onComplete={() => setShowPostRegOnboarding(false)}
      />
    )
  }

  return (
    <div className="w-full max-w-4xl mx-auto">
      <div className="flex items-center gap-2 mb-8">
        <div className="flex items-center gap-2">
          <span
            className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold ${
              step === 1 ? 'bg-crece-mint text-zinc-950' : 'bg-crece-mint-soft text-zinc-950 dark:text-zinc-950'
            }`}
          >
            {step === 2 ? '✓' : '1'}
          </span>
          <span className="text-sm font-semibold text-crece-ink">{t('setup.stepBrand')}</span>
        </div>
        <div className="flex-1 h-px bg-gray-200 dark:bg-zinc-600 mx-1" />
        <div className="flex items-center gap-2">
          <span
            className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold ${
              step === 2
                ? 'bg-crece-mint text-zinc-950'
                : 'bg-gray-200 text-gray-600 dark:bg-zinc-600 dark:text-zinc-200'
            }`}
          >
            2
          </span>
          <span className="text-sm text-crece-muted">{t('setup.stepConfig')}</span>
        </div>
      </div>

      <h1 className="text-2xl sm:text-3xl font-bold text-crece-ink tracking-tight mb-1">{t('setup.title')}</h1>
      <p className="text-crece-muted mb-8">{t('setup.intro')}</p>

      {error && (
        <div className="mb-6 p-4 bg-red-50 text-red-800 border border-red-100 dark:bg-red-950/50 dark:text-red-100 dark:border-red-500/30 rounded-xl text-sm">
          {error}
        </div>
      )}

      {step === 1 && (
        <>
          <div className="space-y-5">
            <div data-onboarding="setup-url">
              <label className="block text-sm font-medium text-crece-ink mb-1.5">{t('setup.urlLabel')}</label>
              <div className="flex items-center gap-2 border border-black/10 dark:border-white/15 rounded-xl px-3 py-2.5 bg-white dark:bg-zinc-900/90 shadow-sm">
                <GlobeIcon />
                <input
                  type="text"
                  inputMode="url"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  onBlur={() => setUrl((current) => normalizeBrandUrl(current))}
                  placeholder="https://tumarca.com"
                  className="flex-1 min-w-0 border-0 p-0 focus:ring-0 text-crece-ink placeholder:text-crece-muted/60 dark:placeholder:text-zinc-500"
                />
              </div>
            </div>
            <div>
              <label className="block text-sm font-medium text-crece-ink mb-1.5">{t('setup.countryLabel')}</label>
              <select
                value={countryIso}
                onChange={(e) => setCountryIso(e.target.value)}
                onKeyDown={(e) => {
                  if (e.altKey || e.ctrlKey || e.metaKey) return
                  const nextCode = countryCodeForTypedInitial(
                    countries.length ? countries : FALLBACK_COUNTRIES,
                    e.key,
                    countryIso,
                  )
                  if (!nextCode) return
                  e.preventDefault()
                  setCountryIso(nextCode)
                }}
                className="w-full border border-black/10 dark:border-white/15 rounded-xl px-3 py-2.5 bg-white dark:bg-zinc-900/90 text-crece-ink shadow-sm focus:outline-none focus:ring-2 focus:ring-crece-mint/40"
              >
                {(countries.length ? countries : FALLBACK_COUNTRIES).map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.name} {countryFlagEmoji(c.code)}
                  </option>
                ))}
              </select>
            </div>
            {needsPhone && (
              <div>
                <label className="block text-sm font-medium text-crece-ink mb-1.5">
                  <span>{t('setup.phoneLabel')}</span>
                  <span className="text-red-600" aria-hidden="true"> *</span>
                </label>
                <div className="flex items-center gap-2 border border-black/10 dark:border-white/15 rounded-xl px-3 py-2.5 bg-white dark:bg-zinc-900/90 shadow-sm">
                  <select
                    value={phoneCountryIso}
                    onChange={(e) => {
                      phoneCountrySyncedRef.current = false
                      setPhoneCountryIso(e.target.value)
                    }}
                    aria-label={t('setup.phoneCountryLabel')}
                    className="shrink-0 max-w-[7.5rem] border-0 bg-transparent py-0 pl-0 pr-1 text-sm font-medium text-crece-muted tabular-nums focus:outline-none focus:ring-0 dark:text-zinc-400"
                  >
                    {phoneCountryList.map((c) => {
                      const dial = c.dial_code || dialCodeForCountry(c.code)
                      return (
                        <option key={c.code} value={c.code}>
                          {countryFlagEmoji(c.code)} +{dial}
                        </option>
                      )
                    })}
                  </select>
                  <span className="h-5 w-px shrink-0 bg-black/10 dark:bg-white/15" aria-hidden />
                  <input
                    type="tel"
                    inputMode="numeric"
                    autoComplete="tel-national"
                    required
                    aria-required="true"
                    value={phoneLocal}
                    onChange={(e) => setPhoneLocal(e.target.value.replace(/[^\d\s()-]/g, ''))}
                    placeholder={t('setup.phonePlaceholder')}
                    className="flex-1 min-w-0 border-0 p-0 focus:ring-0 text-crece-ink placeholder:text-crece-muted/60 dark:placeholder:text-zinc-500"
                  />
                </div>
              </div>
            )}
          </div>
          <div
            className={`mt-8 flex items-center gap-3 flex-wrap ${
              fromNuevaMarca ? 'justify-between' : 'justify-end'
            }`}
          >
            {fromNuevaMarca ? (
              <button
                type="button"
                onClick={() => navigate('/marcas/nueva?edit=1')}
                className="self-start text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100 hover:underline text-sm font-medium"
              >
                {t('setup.back')}
              </button>
            ) : null}
            <button
              onClick={handleStep1}
              disabled={suggesting}
              className="px-6 py-3 bg-crece-mint text-zinc-950 rounded-xl hover:bg-crece-mint-hover font-semibold shadow-sm ring-1 ring-black/10 dark:ring-white/20 disabled:opacity-50 transition-colors"
            >
              {suggesting ? t('setup.analyzingBtn') : t('setup.continue')}
            </button>
          </div>
        </>
      )}

      {step === 2 && (
        <>
          <div className="space-y-6">
            <div>
              <h2 className="text-lg font-semibold text-crece-ink mb-1 flex items-center gap-2">
                <span className="text-lg">🧠</span> {t('setup.variationsTitle')}
              </h2>
              <p className="text-sm text-crece-muted mb-2">{t('setup.variationsHint')}</p>
              <div className="flex flex-wrap gap-2 mb-2">
                {variations.map((v) => (
                  <span
                    key={v}
                    className="inline-flex items-center gap-1.5 pl-2.5 pr-1.5 py-1 border border-emerald-500/35 dark:border-emerald-400/40 bg-crece-mint-soft/50 dark:bg-emerald-950/55 text-zinc-900 dark:text-emerald-50 rounded-xl text-sm"
                  >
                    {v}
                    <button
                      type="button"
                      onClick={() => removeVariation(v)}
                      className="text-zinc-600 dark:text-emerald-200/90 hover:text-zinc-950 dark:hover:text-white"
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
              <input
                type="text"
                value={variationInput}
                onChange={(e) => setVariationInput(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addVariation())}
                placeholder={t('setup.variationPlaceholder')}
                className="border border-black/10 dark:border-white/15 dark:bg-zinc-900/90 rounded-xl px-2 py-1.5 text-sm mr-2 text-crece-ink placeholder:text-crece-muted/60 dark:placeholder:text-zinc-500 focus:outline-none focus:ring-2 focus:ring-crece-mint/40"
              />
              <button
                type="button"
                onClick={addVariation}
                className="text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:text-crece-mint-hover dark:hover:text-crece-mint-muted hover:underline"
              >
                {t('setup.variationAdd')}
              </button>
            </div>

            <div data-onboarding="setup-prompts">
              <div className="flex flex-wrap items-center justify-between gap-3 mb-2">
                <h2 className="text-lg font-semibold text-crece-ink flex flex-wrap items-center gap-2 min-w-0">
                  <span className="text-lg shrink-0">💬</span>
                  <span>{t('setup.promptsTitle')}</span>
                  <button
                    type="button"
                    onClick={() => {
                      setIdealExamplesOpen(true)
                      posthog?.capture('setup_ideal_prompt_examples_opened')
                    }}
                    className="rounded-xl border border-black/10 dark:border-white/15 bg-white/80 dark:bg-zinc-900/80 px-3 py-1.5 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800 transition-colors"
                  >
                    {t('setup.idealExamplesOpen')}
                  </button>
                </h2>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={clearAllPrompts}
                    className="rounded-xl border border-black/10 dark:border-white/15 bg-white/80 dark:bg-zinc-900/80 px-3 py-1.5 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800 transition-colors"
                  >
                    {t('setup.clearPrompts')}
                  </button>
                  {!isTrialPlan ? (
                    <button
                      type="button"
                      onClick={() => setShowPromptBulk((v) => !v)}
                      className="rounded-xl border border-black/10 dark:border-white/15 bg-white/80 dark:bg-zinc-900/80 px-3 py-1.5 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800 transition-colors"
                    >
                      {showPromptBulk ? t('setup.hideBulk') : t('setup.pasteBulk')}
                    </button>
                  ) : null}
                </div>
              </div>
              {isAdminPlan ? null : (
              <p className="text-sm text-crece-muted mb-2">
                {t('setup.planLimitBefore')}
                <strong className="text-crece-ink dark:text-zinc-100">{maxSlots}</strong>
                {t('setup.planLimitAfter')}
              </p>
              )}
              <p className="text-xs text-crece-muted mb-2">{t('setup.includeInScanHint')}</p>
              {!isTrialPlan && showPromptBulk ? (
                <div className="rounded-xl border border-dashed border-black/15 dark:border-white/20 p-3 mb-4 bg-gray-50/50 dark:bg-zinc-900/40">
                  <label className="block text-xs font-medium text-crece-muted mb-1.5">
                    {t('setup.bulkLabel')}
                  </label>
                  <textarea
                    value={promptBulk}
                    onChange={(e) => setPromptBulk(e.target.value)}
                    rows={4}
                    placeholder={t('setup.bulkPlaceholder')}
                    className="w-full border border-black/10 dark:border-white/15 rounded-lg px-3 py-2 text-sm text-crece-ink bg-white dark:bg-zinc-900 focus:outline-none focus:ring-2 focus:ring-crece-mint/50 mb-2"
                  />
                  <button
                    type="button"
                    onClick={applyPromptBulkPaste}
                    className="text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:text-crece-mint-hover dark:hover:text-crece-mint-muted hover:underline"
                  >
                    {t('setup.applyBulk')}
                  </button>
                </div>
              ) : null}
              <div className="flex justify-end mb-2">
                <label className="flex items-center gap-2 text-xs text-crece-ink dark:text-zinc-200 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={allPromptsIncluded}
                    onChange={(e) => setAllPromptsIncluded(e.target.checked)}
                    className="rounded border-gray-300 text-crece-mint focus:ring-crece-mint"
                  />
                  {t('setup.selectAllPrompts')}
                </label>
              </div>
              {isTrialPlan && corpusOffer?.prompts?.length ? (
                <div className="rounded-xl border border-black/10 dark:border-white/15 bg-gray-50/70 dark:bg-zinc-900/40 p-3 mb-4">
                  <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100 mb-1">
                    {t('setup.corpusTitle')}
                    {corpusOffer.rubro ? ` · ${corpusOffer.rubro}` : ''}
                  </p>
                  <p className="text-xs text-crece-muted mb-3">
                    {t('setup.corpusHint', { periodo: corpusOffer.prompts[0]?.periodo_label || '' })}
                  </p>
                  <div className="flex flex-col gap-2">
                    {corpusOffer.prompts.map((item) => (
                      <div key={item.text} className="flex items-start justify-between gap-3">
                        <span className="text-sm text-crece-ink dark:text-zinc-100">{item.text}</span>
                        <button
                          type="button"
                          onClick={() => placeCorpusPrompt(item.text)}
                          className="shrink-0 rounded-lg border border-black/10 dark:border-white/15 px-2.5 py-1 text-xs font-semibold text-crece-ink dark:text-zinc-100 hover:bg-white dark:hover:bg-zinc-800"
                        >
                          {t('setup.corpusUse')}
                        </button>
                      </div>
                    ))}
                  </div>
                  {corpusNotice ? (
                    <p className="text-xs text-crece-muted mt-2">{corpusNotice}</p>
                  ) : null}
                </div>
              ) : null}
              <div className="space-y-3">
                {visiblePromptLines.map((line, idx) => (
                  <div key={idx} className="rounded-xl border border-black/10 dark:border-white/15 p-3 bg-white/80 dark:bg-zinc-900/60">
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <span className="text-xs font-semibold uppercase tracking-wide text-crece-muted">
                        {t('setup.promptN', { n: idx + 1 })}
                      </span>
                      <div className="flex items-center gap-3">
                        {isAdminPlanUser(user) ? (
                          <select
                            value={line.promptSet === 'secondary' ? 'secondary' : 'primary'}
                            onChange={(e) => setLinePromptSet(idx, e.target.value)}
                            aria-label={t('dashboard.promptSetAria')}
                            className="rounded-lg border border-gray-200 bg-white px-2 py-1 text-[11px] font-semibold text-crece-ink dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-100"
                          >
                            <option value="primary">{t('dashboard.promptSetPrimary')}</option>
                            <option value="secondary">{t('dashboard.promptSetSecondary')}</option>
                          </select>
                        ) : null}
                        <label className="flex items-center gap-2 text-xs text-crece-ink dark:text-zinc-200 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={line.included}
                            onChange={() => toggleLineIncluded(idx)}
                            className="rounded border-gray-300 text-crece-mint focus:ring-crece-mint"
                          />
                          {t('setup.includeInScan')}
                        </label>
                      </div>
                    </div>
                    <textarea
                      value={line.text}
                      onChange={(e) => setLineText(idx, e.target.value)}
                      rows={3}
                      maxLength={ANALYSIS_PROMPT_MAX_LEN}
                      className="w-full border border-black/10 dark:border-white/10 rounded-lg px-3 py-2 text-sm text-crece-ink bg-white dark:bg-zinc-900 focus:outline-none focus:ring-2 focus:ring-crece-mint/50"
                      placeholder={t('setup.promptPlaceholder')}
                    />
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="mt-8 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row sm:items-stretch sm:justify-end sm:order-2">
              <button
                onClick={() => handleRun()}
                disabled={running || starting}
                className="flex-1 sm:flex-none px-6 py-2.5 bg-crece-mint text-zinc-950 rounded-xl hover:bg-crece-mint-hover font-semibold shadow-sm ring-1 ring-black/10 dark:ring-white/20 disabled:opacity-50 transition-colors text-center"
              >
                {running || starting ? t('setup.executing') : t('setup.runAnalysis')}
              </button>
            </div>
            <button
              type="button"
              onClick={() => setStep(1)}
              className="self-start text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100 hover:underline text-sm font-medium sm:order-1"
            >
              {t('setup.back')}
            </button>
          </div>
        </>
      )}

      {idealExamplesOpen ? (
        <div
          className="fixed inset-0 z-[170] flex items-center justify-center bg-black/50 dark:bg-black/60 p-4 backdrop-blur-[2px]"
          role="dialog"
          aria-modal="true"
          aria-labelledby="setup-ideal-examples-title"
        >
          <div className="crece-card max-w-lg w-full max-h-[min(90vh,520px)] overflow-y-auto p-6 sm:p-8 shadow-xl">
            <h3
              id="setup-ideal-examples-title"
              className="text-lg font-bold text-crece-ink dark:text-zinc-100 mb-5"
            >
              {t('setup.idealExamplesTitle')}
            </h3>
            <ol className="space-y-4 list-decimal list-inside marker:font-bold marker:text-crece-mint text-sm text-crece-ink dark:text-zinc-100">
              <li className="pl-1">
                <span className="block sm:inline font-medium leading-snug">{t('setup.idealExample1')}</span>
              </li>
              <li className="pl-1">
                <span className="block sm:inline font-medium leading-snug">{t('setup.idealExample2')}</span>
              </li>
              <li className="pl-1">
                <span className="block sm:inline font-medium leading-snug">{t('setup.idealExample3')}</span>
              </li>
            </ol>
            <button
              type="button"
              onClick={() => setIdealExamplesOpen(false)}
              className="mt-6 w-full rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-crece-mint-hover shadow-sm ring-1 ring-black/10 dark:ring-white/20"
            >
              {t('common.close')}
            </button>
          </div>
        </div>
      ) : null}

      {running && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 dark:bg-black/60 p-4">
          <div className="crece-card p-8 max-w-sm w-full">
            <h3 className="text-lg font-bold text-crece-ink mb-2">{t('setup.overlayTitle')}</h3>
            <p className="text-sm text-crece-muted mb-3 leading-relaxed whitespace-pre-line">
              {t('setup.overlayBody', { llmCount: overlayLlmCount })}
            </p>
            <p className="text-sm font-medium text-crece-ink dark:text-zinc-100 mb-4">
              {t('setup.overlayTime', { minutes: overlayEstimatedMinutes })}
            </p>
            {queuePlace != null ? (
              <p className="text-xs font-medium text-crece-ink mb-4">
                {t('setup.overlayQueuePosition', { position: queuePlace })}
              </p>
            ) : null}
            <div className="h-2.5 bg-gray-100 dark:bg-zinc-700 rounded-full overflow-hidden">
              <div
                className="h-full bg-crece-mint rounded-full transition-all duration-500"
                style={{ width: `${runProgress}%` }}
              />
            </div>
            <p className="text-xs text-crece-muted mt-2 tabular-nums">{runProgress}%</p>
            {showFirstRunIntroVideo ? (
              <div className="mt-4 rounded-xl border border-black/15 dark:border-white/20 bg-black/5 dark:bg-white/5 p-2">
                <div className="relative aspect-video w-full overflow-hidden rounded-lg bg-black">
                  <iframe
                    title="Introducción a CreceRank"
                    src="https://www.youtube.com/embed/KCycO6mjSjM"
                    className="absolute inset-0 h-full w-full border-0"
                    allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                    allowFullScreen
                  />
                </div>
              </div>
            ) : null}
            {!showFirstRunIntroVideo ? (
              <button
                type="button"
                onClick={dismissRunOverlay}
                className="mt-5 w-full rounded-xl border border-black/12 dark:border-white/18 py-2.5 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-black/5 dark:hover:bg-white/10"
              >
                {t('setup.dismissOverlay')}
              </button>
            ) : null}
            {isTrialPlan ? (
              <p className="mt-4 border-t border-black/8 pt-4 text-center text-xs leading-relaxed text-crece-muted dark:border-white/10">
                {t('setup.overlayTrialEmailNote')}
              </p>
            ) : null}
          </div>
        </div>
      )}
    </div>
  )
}

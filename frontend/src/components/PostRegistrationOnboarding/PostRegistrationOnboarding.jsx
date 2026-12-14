import { useCallback, useEffect, useRef, useState } from 'react'
import { usePostHog } from 'posthog-js/react'
import BrandLogo from '../BrandLogo.jsx'
import { useI18n } from '../../i18n/I18nContext.jsx'
import { writePostRegistrationOnboardingDone, writeSimPostRegPreviewDismissed } from '../../utils/onboardingStorage.js'
import { markPostRegistrationOnboardingSeen } from '../../api.js'
import { StepIllustration } from './StepIllustrations.jsx'
import './postRegistrationOnboarding.css'

const STEP_COUNT = 3
const GHOST_NUMS = ['01', '02', '03']
const RING_C = 62.83
const MOBILE_BREAKPOINT_PX = 768

function clamp(v, min, max) {
  return Math.max(min, Math.min(max, v))
}

function stg(p, off) {
  return clamp((p - off) / (1 - off), 0, 1)
}

function useIsMobileLayout() {
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth < MOBILE_BREAKPOINT_PX : false,
  )

  useEffect(() => {
    const mq = window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT_PX - 1}px)`)
    const fn = () => setIsMobile(mq.matches)
    fn()
    mq.addEventListener('change', fn)
    return () => mq.removeEventListener('change', fn)
  }, [])

  return isMobile
}

function ProgressRing({ stepIndex, label, large = false }) {
  const offset = RING_C * (1 - (stepIndex + 1) / STEP_COUNT)
  const size = large ? 36 : 28
  return (
    <div className="flex items-center gap-2.5">
      <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden className="shrink-0">
        <circle cx="14" cy="14" r="10" fill="none" stroke="rgba(0,0,0,0.08)" strokeWidth="3" className="dark:stroke-white/10" />
        <circle
          cx="14"
          cy="14"
          r="10"
          transform="rotate(-90 14 14)"
          fill="none"
          stroke="#2AFEB7"
          strokeWidth="3"
          strokeLinecap="round"
          strokeDasharray={RING_C}
          strokeDashoffset={offset}
          style={{ transition: 'stroke-dashoffset 400ms cubic-bezier(0.22, 1, 0.32, 1)' }}
        />
      </svg>
      <span
        className={`font-semibold tabular-nums text-crece-ink dark:text-zinc-100 ${large ? 'text-base' : 'text-[13px]'}`}
      >
        {label}
      </span>
    </div>
  )
}

function StepBullets() {
  const { t } = useI18n()
  const bullets = [
    t('onboarding.postRegistration.bullet1'),
    t('onboarding.postRegistration.bullet2'),
    t('onboarding.postRegistration.bullet3'),
  ]
  return (
    <div className="mt-3.5 flex flex-col gap-2">
      {bullets.map((text) => (
        <div key={text} className="flex items-center gap-2">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#2AFEB7]" aria-hidden />
          <span className="text-sm font-medium text-gray-700 dark:text-zinc-300">{text}</span>
        </div>
      ))}
    </div>
  )
}

function NavButtons({ stepIndex, onPrev, onNext, onFinish, layout }) {
  const { t } = useI18n()
  const isLast = stepIndex >= STEP_COUNT - 1
  const isFirst = stepIndex <= 0
  const compact = layout === 'mobile'

  return (
    <div className={`flex gap-2.5 sm:gap-3 ${compact ? 'w-full' : 'justify-end'}`}>
      {!isFirst ? (
        <button
          type="button"
          onClick={onPrev}
          className="rounded-xl border border-black/10 bg-white px-4 py-2.5 text-sm font-semibold text-crece-ink transition hover:bg-black/5 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800 sm:px-[22px] sm:py-3 sm:text-[15px]"
        >
          {t('onboarding.postRegistration.back')}
        </button>
      ) : null}
      {!isLast ? (
        <button
          type="button"
          onClick={onNext}
          className={`rounded-xl bg-[#2AFEB7] px-5 py-2.5 text-sm font-semibold text-[#023635] transition hover:bg-[#1FE0A8] sm:px-[26px] sm:py-3 sm:text-[15px] ${compact ? 'flex-1' : ''}`}
        >
          {t('onboarding.next')}
        </button>
      ) : (
        <button
          type="button"
          onClick={onFinish}
          className={`rounded-xl bg-[#2AFEB7] px-5 py-2.5 text-sm font-semibold text-[#023635] shadow-[0_0_0_5px_rgba(42,254,183,0.25)] transition hover:bg-[#1FE0A8] sm:px-[26px] sm:py-3 sm:text-[15px] sm:shadow-[0_0_0_6px_rgba(42,254,183,0.25)] ${compact ? 'flex-1' : ''}`}
        >
          {t('onboarding.postRegistration.cta')}
        </button>
      )}
    </div>
  )
}

export default function PostRegistrationOnboarding({ userId, onComplete, simulatePreview = false }) {
  const { t } = useI18n()
  const posthog = usePostHog()
  const isMobile = useIsMobileLayout()
  const rootRef = useRef(null)
  const scrollRef = useRef(null)
  const [stepIndex, setStepIndex] = useState(0)
  const [pageSize, setPageSize] = useState(1)
  const [scrollPos, setScrollPos] = useState(0)

  const steps = [
    {
      eyebrow: t('onboarding.postRegistration.step1.eyebrow'),
      title: t('onboarding.postRegistration.step1.title'),
      body: t('onboarding.postRegistration.step1.body'),
      showBullets: false,
    },
    {
      eyebrow: t('onboarding.postRegistration.step2.eyebrow'),
      title: t('onboarding.postRegistration.step2.title'),
      body: t('onboarding.postRegistration.step2.body'),
      showBullets: true,
    },
    {
      eyebrow: t('onboarding.postRegistration.step3.eyebrow'),
      title: t('onboarding.postRegistration.step3.title'),
      body: t('onboarding.postRegistration.step3.body'),
      showBullets: false,
    },
  ]

  const persistSeen = useCallback(async () => {
    if (simulatePreview) {
      writeSimPostRegPreviewDismissed()
      return
    }
    writePostRegistrationOnboardingDone(userId)
    try {
      await markPostRegistrationOnboardingSeen()
    } catch {
      /* localStorage evita repetir en este navegador si falla la API */
    }
  }, [userId, simulatePreview])

  const finish = useCallback(() => {
    void persistSeen()
    posthog?.capture('post_registration_onboarding_completed', { step_count: STEP_COUNT })
    onComplete?.()
  }, [persistSeen, onComplete, posthog])

  const skip = useCallback(() => {
    void persistSeen()
    posthog?.capture('post_registration_onboarding_skipped', { step_index: stepIndex })
    onComplete?.()
  }, [persistSeen, onComplete, posthog, stepIndex])

  const syncFromScroll = useCallback(() => {
    const el = scrollRef.current
    if (!el) return
    const size = isMobile ? el.clientHeight : el.clientWidth
    if (size > 0) setPageSize(size)
    const pos = isMobile ? el.scrollTop : el.scrollLeft
    setScrollPos(pos)
    const idx = clamp(Math.round(pos / Math.max(size, 1)), 0, STEP_COUNT - 1)
    setStepIndex(idx)
  }, [isMobile])

  useEffect(() => {
    syncFromScroll()
    const el = scrollRef.current
    if (!el) return undefined
    let raf = null
    const onScroll = () => {
      if (raf != null) cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => {
        raf = null
        syncFromScroll()
      })
    }
    el.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      el.removeEventListener('scroll', onScroll)
      if (raf != null) cancelAnimationFrame(raf)
    }
  }, [syncFromScroll, isMobile])

  useEffect(() => {
    const onResize = () => syncFromScroll()
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [syncFromScroll])

  /** Desktop: rueda vertical → desplazamiento horizontal (captura en todo el overlay). */
  useEffect(() => {
    if (isMobile) return undefined
    const root = rootRef.current
    const scroller = scrollRef.current
    if (!root || !scroller) return undefined

    let wheelAcc = 0
    let wheelLockUntil = 0

    const onWheel = (e) => {
      if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return
      e.preventDefault()
      e.stopPropagation()

      const now = Date.now()
      if (now < wheelLockUntil) return

      const size = scroller.clientWidth
      if (size <= 0) return

      wheelAcc += e.deltaY
      const threshold = 48
      if (Math.abs(wheelAcc) < threshold) return

      const current = clamp(Math.round(scroller.scrollLeft / size), 0, STEP_COUNT - 1)
      const next = clamp(current + (wheelAcc > 0 ? 1 : -1), 0, STEP_COUNT - 1)
      wheelAcc = 0

      if (next === current) return
      wheelLockUntil = now + 420
      scroller.scrollTo({ left: next * size, behavior: 'smooth' })
    }

    root.addEventListener('wheel', onWheel, { passive: false, capture: true })
    return () => root.removeEventListener('wheel', onWheel, { capture: true })
  }, [isMobile])

  const go = useCallback(
    (dir) => {
      const el = scrollRef.current
      if (!el) return
      const size = isMobile ? el.clientHeight : el.clientWidth
      const cur = isMobile ? el.scrollTop : el.scrollLeft
      const next = clamp(Math.round(cur / Math.max(size, 1)) + dir, 0, STEP_COUNT - 1)
      el.scrollTo(
        isMobile
          ? { top: next * size, behavior: 'smooth' }
          : { left: next * size, behavior: 'smooth' },
      )
    },
    [isMobile],
  )

  const progressPct = clamp((stepIndex / (STEP_COUNT - 1)) * 100, 0, 100)
  const progressLabel = t('onboarding.progress', { current: stepIndex + 1, total: STEP_COUNT })

  const desktopFx = (i, pos, size) => {
    const d = clamp((i * size - pos) / Math.max(size, 1), -1, 1)
    const p = 1 - Math.abs(d)
    const rise = (q) => ({
      opacity: q,
      transform: `translateY(${(1 - q) * 28}px) translateX(${d * 70}px)`,
    })
    return {
      fx0: rise(stg(p, 0)),
      fx1: rise(stg(p, 0.15)),
      fx2: rise(stg(p, 0.3)),
      visFx: {
        transform: `perspective(1200px) rotateY(${d * -16}deg) scale(${0.82 + 0.18 * p}) translateX(${d * 40}px)`,
        opacity: 0.08 + 0.92 * p,
        transformStyle: 'preserve-3d',
      },
      ghostFx: {
        transform: `translateX(${d * 250}px)`,
        opacity: 0.06 + 0.17 * p,
      },
    }
  }

  const mobileFx = (i, pos, size) => {
    const d = clamp((i * size - pos) / Math.max(size, 1), -1, 1)
    const p = 1 - Math.abs(d)
    return {
      opacity: 0.1 + 0.9 * p,
      transform: `translateY(${d * 30}px) scale(${0.94 + 0.06 * p})`,
    }
  }

  return (
    <div
      ref={rootRef}
      className="post-reg-onboarding fixed inset-0 z-[120] flex flex-col overscroll-none bg-[#F4F5F3] text-crece-ink dark:bg-zinc-950 dark:text-zinc-100"
    >
      <header
        className={`flex shrink-0 items-center justify-between ${
          isMobile ? 'h-14 px-5' : 'h-[72px] px-7 sm:px-10'
        }`}
      >
        {isMobile ? (
          <BrandLogo variant="mark" className="!h-7 !w-auto" />
        ) : (
          <BrandLogo className="!h-9 !max-w-[220px] sm:!h-10" />
        )}
        <div className={`flex items-center ${isMobile ? 'gap-3' : 'gap-5'}`}>
          {!isMobile ? <ProgressRing stepIndex={stepIndex} label={progressLabel} large /> : null}
          <button
            type="button"
            onClick={skip}
            className={`rounded-lg font-semibold text-gray-500 transition hover:text-crece-ink dark:text-zinc-400 dark:hover:text-zinc-100 ${
              isMobile ? 'px-1 py-1 text-sm' : 'px-2 py-1.5 text-base'
            }`}
          >
            {t('onboarding.skip')}
          </button>
        </div>
      </header>

      {isMobile ? (
        <div className="mx-5 mb-1 h-[3px] overflow-hidden rounded-full bg-black/6 dark:bg-white/10">
          <div
            className="h-full rounded-full bg-[#2AFEB7] transition-[width] duration-300"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      ) : null}

      <div className="relative min-h-0 flex-1">
        <div
          ref={scrollRef}
          data-hidescroll
          className={
            isMobile
              ? 'flex h-full flex-col overflow-y-auto scroll-smooth snap-y snap-mandatory'
              : 'flex h-full overflow-x-auto overflow-y-hidden overscroll-x-contain scroll-smooth snap-x snap-mandatory'
          }
        >
          {steps.map((step, i) => {
            const fx = isMobile ? mobileFx(i, scrollPos, pageSize) : desktopFx(i, scrollPos, pageSize)

            if (isMobile) {
              return (
                <section
                  key={step.eyebrow}
                  className="flex min-h-full shrink-0 snap-start snap-always flex-col overflow-hidden px-5 pb-5 pt-4"
                >
                  <div className="flex min-h-0 flex-1 flex-col" style={fx}>
                    <div className="flex-1" />
                    <div className="text-center text-[11px] font-semibold tracking-[0.1em] text-[#126F5C]">{step.eyebrow}</div>
                    <h2 className="mt-2 px-2 text-center text-2xl font-extrabold leading-[1.12] tracking-[-0.02em] text-balance text-crece-ink dark:text-zinc-50">
                      {step.title}
                    </h2>
                    <p className="mt-2 px-2 text-center text-[13px] leading-snug text-balance text-gray-500 dark:text-zinc-400">
                      {step.body}
                    </p>
                    {step.showBullets ? (
                      <div className="mx-auto mt-1 max-w-sm">
                        <StepBullets />
                      </div>
                    ) : null}
                    <div className="mt-4 flex justify-center">
                      <StepIllustration stepIndex={i} compact />
                    </div>
                    <div className="flex-1" />
                    <NavButtons stepIndex={i} onPrev={() => go(-1)} onNext={() => go(1)} onFinish={finish} layout="mobile" />
                  </div>
                </section>
              )
            }

            return (
              <section
                key={step.eyebrow}
                className="box-border flex h-full min-h-full w-full shrink-0 snap-start snap-always items-center px-10 pb-24 pt-2 sm:px-14"
              >
                <div className="mx-auto grid w-full max-w-[1240px] grid-cols-1 items-center gap-10 md:grid-cols-[minmax(0,420px)_minmax(0,1fr)] md:gap-14 lg:gap-16">
                  <div className="flex flex-col justify-center gap-4 md:min-h-[420px] md:py-6">
                    <div style={fx.fx0}>
                      <div className="text-xs font-semibold tracking-[0.1em] text-[#126F5C] sm:text-[13px]">
                        {step.eyebrow}
                      </div>
                    </div>
                    <div style={fx.fx1}>
                      <h2 className="text-[32px] font-extrabold leading-[1.1] tracking-[-0.02em] text-balance text-crece-ink dark:text-zinc-50 sm:text-[38px]">
                        {step.title}
                      </h2>
                    </div>
                    <div style={fx.fx2}>
                      <p className="text-base leading-relaxed text-gray-500 dark:text-zinc-400 sm:text-[17px]">
                        {step.body}
                      </p>
                      {step.showBullets ? <StepBullets /> : null}
                    </div>
                  </div>

                  <div className="relative flex min-h-[320px] items-center justify-center md:min-h-[480px]">
                    <div className="pointer-events-none absolute -right-2 -top-8 hidden md:block" style={fx.ghostFx}>
                      <div className="text-[120px] font-extrabold leading-none tracking-[-0.04em] text-[#023635] xl:text-[200px]">
                        {GHOST_NUMS[i]}
                      </div>
                    </div>
                    <div
                      className="pointer-events-none absolute hidden h-[200px] w-[200px] rounded-full shadow-[0_0_140px_70px_rgba(42,254,183,0.28)] anim-o2Glow md:block"
                      aria-hidden
                    />
                    <div className="relative mx-auto w-full max-w-[560px]" style={fx.visFx}>
                      <StepIllustration stepIndex={i} compact={false} />
                    </div>
                  </div>
                </div>
              </section>
            )
          })}
        </div>

        {!isMobile ? (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 px-10 pb-8 sm:px-14">
            <div className="pointer-events-auto mx-auto flex max-w-[1240px] justify-end">
              <NavButtons
                stepIndex={stepIndex}
                onPrev={() => go(-1)}
                onNext={() => go(1)}
                onFinish={finish}
                layout="desktop"
              />
            </div>
          </div>
        ) : null}
      </div>
    </div>
  )
}

import { useState, useLayoutEffect, useRef, useCallback, useEffect } from 'react'
import { createPortal } from 'react-dom'
import { useI18n } from '../i18n/I18nContext.jsx'
import {
  readOnboardingDone,
  writeOnboardingDone,
  ONBOARDING_RESET_EVENT,
} from '../utils/onboardingStorage.js'
import { scrollAppMainToTop } from '../utils/scrollAppMain.js'

/** Mismo breakpoint que Tailwind `md:` — por defecto el tour solo corre en desktop (overlays en iOS). Con `allowMobile` (p. ej. «Ver mini tutorial») también en viewport estrecho. */
const ONBOARDING_MIN_WIDTH_PX = 768

/** Aire entre el borde del componente y donde empieza el velo (hueco “respirable”). */
const HALO_PAD_PX = 32
const HALO_RADIUS_PX = 22

/**
 * Ancla del tour: basta con que exista y tenga tamaño (no exigir que esté en el viewport).
 * Exigir bottom/right > 0 dejaba fuera targets arriba del área visible al estar el main scrolleado abajo.
 */
function pickTourAnchorElement(selectors) {
  const list = Array.isArray(selectors) ? selectors : [selectors]
  for (const sel of list) {
    const el = document.querySelector(sel)
    if (!el) continue
    const r = el.getBoundingClientRect()
    if (r.width >= 4 && r.height >= 4) return el
  }
  return null
}

/**
 * Sombras sobre un rectángulo vacío más grande que el target: el hueco queda con margen interno.
 * Capas con blur grande para bordes muy suaves antes del velo 9999px.
 */
function haloBoxShadow(isDark) {
  if (isDark) {
    return [
      'inset 0 0 40px 20px rgba(46,254,183,0.07)',
      '0 0 88px 52px rgba(46,254,183,0.12)',
      '0 0 160px 96px rgba(46,254,183,0.045)',
      '0 0 260px 140px rgba(0,0,0,0.07)',
      '0 0 0 9999px rgba(0,0,0,0.40)',
    ].join(', ')
  }
  return [
    'inset 0 0 48px 24px rgba(255,255,255,0.07)',
    '0 0 96px 56px rgba(255,255,255,0.18)',
    '0 0 168px 100px rgba(46,254,183,0.065)',
    '0 0 280px 160px rgba(15,23,42,0.04)',
    '0 0 0 9999px rgba(15,23,42,0.26)',
  ].join(', ')
}

function readIsDark() {
  return typeof document !== 'undefined' && document.documentElement.classList.contains('dark')
}

/**
 * Tour tipo tooltip con spotlight. Pasos: { selectors: string | string[], titleKey, bodyKey }.
 * stepIndex / onStepIndexChange: modo controlado (p. ej. Setup al pasar al paso 2).
 * onNext: si devuelve false, no se aplica el avance por defecto (el padre ya movió el paso).
 */
export default function OnboardingTour({
  storageKey,
  steps,
  enabled = true,
  stepIndex: controlledIndex,
  onStepIndexChange,
  onNext,
  /** Tras marcar la guía como hecha (Listo / Saltar / toque fuera); útil para que el padre relea localStorage. */
  onDismissed,
  /** Antes de medir el último paso: sube el scroll del main (p. ej. toolbar arriba del dashboard). */
  scrollAppMainToTopOnLastStep = true,
  /** Si true, el tour corre también en móvil (solo dashboard «mini tutorial» manual). */
  allowMobile = false,
}) {
  const { t } = useI18n()
  const [dismissed, setDismissed] = useState(() => readOnboardingDone(storageKey))
  const [internalIndex, setInternalIndex] = useState(0)
  const [isDesktop, setIsDesktop] = useState(
    () => typeof window !== 'undefined' && window.matchMedia(`(min-width: ${ONBOARDING_MIN_WIDTH_PX}px)`).matches,
  )
  const tourViewportOk = allowMobile || isDesktop
  const isControlled = controlledIndex !== undefined && typeof onStepIndexChange === 'function'
  const index = isControlled ? controlledIndex : internalIndex
  const setIndex = isControlled ? onStepIndexChange : setInternalIndex

  useEffect(() => {
    const mq = window.matchMedia(`(min-width: ${ONBOARDING_MIN_WIDTH_PX}px)`)
    const fn = () => setIsDesktop(mq.matches)
    fn()
    mq.addEventListener('change', fn)
    return () => mq.removeEventListener('change', fn)
  }, [])

  const popRef = useRef(null)
  const [box, setBox] = useState({ top: 24, left: 24, maxW: 360 })
  /** Rect del halo (viewport px), más grande que el target gracias a HALO_PAD_PX */
  const [halo, setHalo] = useState(null)

  const reposition = useCallback(() => {
    if (dismissed || !enabled || !steps?.length) {
      setHalo(null)
      return
    }
    if (!tourViewportOk) {
      setHalo(null)
      return
    }

    const pop = popRef.current
    const popW = Math.min(360, Math.max(280, pop?.offsetWidth || 320))
    const popH = pop?.offsetHeight || 200

    const step = steps[Math.min(index, steps.length - 1)]
    if (!step) return
    const isLastStep = index === steps.length - 1
    const isFirstStep = index === 0
    if (isFirstStep || (scrollAppMainToTopOnLastStep && isLastStep)) {
      scrollAppMainToTop('auto')
    }

    const el = pickTourAnchorElement(step.selectors)

    const margin = 12
    const dPad = 8

    if (!el) {
      setHalo(null)
      setBox({
        top: Math.max(dPad, (window.innerHeight - popH) / 2),
        left: Math.max(dPad, (window.innerWidth - popW) / 2),
        maxW: popW,
      })
      return
    }

    if (!isFirstStep) {
      el.scrollIntoView({
        block: isLastStep ? 'start' : 'nearest',
        behavior: 'auto',
      })
    }

    const applyHaloAndTooltip = () => {
      const rect = el.getBoundingClientRect()
      setHalo({
        top: rect.top - HALO_PAD_PX,
        left: rect.left - HALO_PAD_PX,
        width: rect.width + 2 * HALO_PAD_PX,
        height: rect.height + 2 * HALO_PAD_PX,
        borderRadius: HALO_RADIUS_PX,
      })

      let top = rect.bottom + margin
      if (top + popH > window.innerHeight - dPad) {
        top = rect.top - popH - margin
        if (top < dPad) top = dPad
      }
      let left = rect.left + rect.width / 2 - popW / 2
      left = Math.max(dPad, Math.min(left, window.innerWidth - popW - dPad))
      setBox({ top, left, maxW: popW })
    }

    applyHaloAndTooltip()
    requestAnimationFrame(() => {
      requestAnimationFrame(applyHaloAndTooltip)
    })
  }, [tourViewportOk, dismissed, enabled, steps, index, scrollAppMainToTopOnLastStep])

  useLayoutEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- sincroniza halo y tooltip con el DOM
    reposition()
  }, [reposition])

  useEffect(() => {
    if (dismissed || !enabled) return
    const onResize = () => reposition()
    window.addEventListener('resize', onResize)
    if (tourViewportOk) {
      window.addEventListener('scroll', onResize, true)
    }
    return () => {
      window.removeEventListener('resize', onResize)
      window.removeEventListener('scroll', onResize, true)
    }
  }, [tourViewportOk, dismissed, enabled, reposition])

  /** Tras pintar el diálogo, su altura real cambia → recolocar tooltip. */
  useEffect(() => {
    if (dismissed || !enabled || !tourViewportOk) return
    const el = popRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => reposition())
    ro.observe(el)
    return () => ro.disconnect()
  }, [dismissed, enabled, tourViewportOk, reposition, index])

  useEffect(() => {
    return () => setHalo(null)
  }, [])

  useEffect(() => {
    if (dismissed || !enabled) {
      setHalo(null)
    }
  }, [dismissed, enabled])

  useEffect(() => {
    const onReset = () => {
      setHalo(null)
      const done = readOnboardingDone(storageKey)
      setDismissed(done)
      if (!done && !isControlled) {
        setInternalIndex(0)
      }
    }
    window.addEventListener(ONBOARDING_RESET_EVENT, onReset)
    return () => window.removeEventListener(ONBOARDING_RESET_EVENT, onReset)
  }, [storageKey, isControlled])

  const finish = useCallback(() => {
    setHalo(null)
    writeOnboardingDone(storageKey)
    setDismissed(true)
    onDismissed?.()
  }, [storageKey, onDismissed])

  if (dismissed || !enabled || !steps?.length || !tourViewportOk) return null

  const step = steps[Math.min(index, steps.length - 1)]
  if (!step) return null

  const last = index >= steps.length - 1
  const title = t(step.titleKey)
  const body = t(step.bodyKey)
  const isDark = readIsDark()

  const handleNext = () => {
    const goTo = (n) => setIndex(Math.max(0, Math.min(n, steps.length - 1)))
    const next = () => goTo(index + 1)
    const prevented = onNext?.({ index, finish, goTo, next }) === false
    if (prevented) return
    if (last) finish()
    else next()
  }

  const tourUi = (
    <div className="fixed inset-0 z-[150]" aria-hidden={false}>
      {halo ? (
        <div
          className="pointer-events-none fixed z-[142] will-change-[box-shadow]"
          style={{
            top: halo.top,
            left: halo.left,
            width: halo.width,
            height: halo.height,
            borderRadius: halo.borderRadius,
            boxShadow: haloBoxShadow(isDark),
          }}
          aria-hidden
        />
      ) : null}
      <button
        type="button"
        className="absolute inset-0 z-[155] cursor-default border-0 bg-transparent p-0"
        aria-label={t('onboarding.closeGuide')}
        onClick={finish}
      />
      <div
        ref={popRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="crece-onboarding-title"
        className="pointer-events-auto fixed z-[160] rounded-2xl border border-black/10 bg-white p-4 shadow-2xl shadow-black/20 dark:border-white/15 dark:bg-zinc-900 dark:shadow-black/50"
        style={{
          top: box.top,
          left: box.left,
          width: `min(${box.maxW}px, calc(100vw - 24px))`,
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <p
          id="crece-onboarding-title"
          className="text-sm font-bold text-crece-ink dark:text-zinc-100"
        >
          {title}
        </p>
        <p className="mt-2 text-sm leading-relaxed text-crece-muted dark:text-zinc-300">{body}</p>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs text-crece-muted tabular-nums">
            {t('onboarding.progress', { current: index + 1, total: steps.length })}
          </span>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={finish}
              className="rounded-xl px-3 py-2 text-sm font-medium text-crece-muted hover:bg-black/5 dark:hover:bg-white/10"
            >
              {t('onboarding.skip')}
            </button>
            <button
              type="button"
              onClick={handleNext}
              className="rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 hover:bg-crece-mint-hover dark:ring-white/20"
            >
              {last ? t('onboarding.done') : t('onboarding.next')}
            </button>
          </div>
        </div>
      </div>
    </div>
  )

  if (typeof document === 'undefined') return null
  return createPortal(tourUi, document.body)
}

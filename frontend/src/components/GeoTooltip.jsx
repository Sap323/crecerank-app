import { useState, useRef, useEffect, useId, useCallback } from 'react'
import { createPortal } from 'react-dom'
import { useI18n } from '../i18n/I18nContext.jsx'

/** Botón circular «i» neutro (sin fondo verde). */
export const GEO_TOOLTIP_INFO_BUTTON_CLASS =
  'inline-flex h-6 w-6 shrink-0 touch-manipulation items-center justify-center rounded-full border border-gray-200 bg-white p-0 text-[11px] font-semibold leading-none text-zinc-600 transition-colors hover:border-gray-300 hover:bg-gray-50 hover:text-zinc-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-gray-300/80 focus-visible:ring-offset-1 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-400 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 dark:hover:text-zinc-200'

const TITLE_TRIGGER_CLASS =
  'inline max-w-full cursor-help rounded-sm text-left font-inherit leading-inherit transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-gray-300/80 focus-visible:ring-offset-1'

/**
 * Ayuda contextual GEO.
 * Con `triggerContent` el título es el disparador (hover en desktop, clic/tap en móvil).
 * Sin `triggerContent` se muestra el botón circular «i» (clic).
 */
export function GeoTooltip({
  label,
  children,
  className = '',
  buttonClassName = '',
  /** Si se pasa, el título/texto reemplaza el botón circular con la “i”. */
  triggerContent = null,
  /** Legacy: ya no cambia el estilo; todos los íconos usan el mismo botón neutro. */
  readExplanation: _readExplanation = false,
  /** @deprecated Usar el estilo por defecto. */
  readExplanationProminent: _readExplanationProminent = false,
  /** Por defecto: `common.readExplanation` según locale. */
  readExplanationLabel,
  /** ancho máximo del panel en px (responsive) */
  maxWidth = 320,
}) {
  const { t } = useI18n()
  const explainText = readExplanationLabel ?? t('common.readExplanation')
  const uid = useId().replace(/:/g, '')
  const panelId = `geo-tip-${uid}`
  const btnRef = useRef(null)
  const panelRef = useRef(null)
  const closeTimerRef = useRef(null)
  const [open, setOpen] = useState(false)
  const [box, setBox] = useState({ top: 0, left: 0, w: maxWidth })
  const hoverEnabled = Boolean(triggerContent)

  const updatePosition = useCallback(() => {
    const el = btnRef.current
    if (!el) return
    const r = el.getBoundingClientRect()
    const vw = typeof window !== 'undefined' ? window.innerWidth : 400
    const margin = 8
    const panelW = Math.min(maxWidth, vw - margin * 2)
    let left = r.left + r.width / 2 - panelW / 2
    left = Math.max(margin, Math.min(left, vw - panelW - margin))
    const top = r.bottom + margin
    setBox({ top, left, w: panelW })
  }, [maxWidth])

  const clearCloseTimer = useCallback(() => {
    if (closeTimerRef.current) {
      clearTimeout(closeTimerRef.current)
      closeTimerRef.current = null
    }
  }, [])

  const openTip = useCallback(() => {
    clearCloseTimer()
    setOpen(true)
    queueMicrotask(() => updatePosition())
  }, [clearCloseTimer, updatePosition])

  const scheduleClose = useCallback(() => {
    clearCloseTimer()
    closeTimerRef.current = setTimeout(() => setOpen(false), 160)
  }, [clearCloseTimer])

  const toggleTip = useCallback(() => {
    setOpen((current) => {
      const next = !current
      if (next) queueMicrotask(() => updatePosition())
      return next
    })
  }, [updatePosition])

  useEffect(() => () => clearCloseTimer(), [clearCloseTimer])

  useEffect(() => {
    if (!open) return
    updatePosition()
    const onScroll = () => updatePosition()
    window.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', onScroll)
    return () => {
      window.removeEventListener('scroll', onScroll, true)
      window.removeEventListener('resize', onScroll)
    }
  }, [open, updatePosition])

  useEffect(() => {
    if (!open) return
    const close = (e) => {
      const target = e.target
      if (btnRef.current?.contains(target)) return
      if (panelRef.current?.contains(target)) return
      setOpen(false)
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('touchstart', close, { passive: true })
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('touchstart', close)
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    const onKey = (e) => {
      if (e.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  const panel =
    open &&
    createPortal(
      <div
        ref={panelRef}
        id={panelId}
        role="tooltip"
        className="fixed z-[200] rounded-xl border border-gray-200 bg-white p-3 text-left text-sm leading-snug text-crece-ink shadow-xl ring-1 ring-black/5 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-100 dark:ring-white/10"
        style={{
          top: box.top,
          left: box.left,
          width: box.w,
          maxHeight: 'min(70vh, 420px)',
          overflowY: 'auto',
        }}
        onMouseEnter={hoverEnabled ? openTip : undefined}
        onMouseLeave={hoverEnabled ? scheduleClose : undefined}
      >
        <div className="space-y-2 [&_p]:text-sm [&_p]:leading-snug [&_p]:text-crece-ink dark:[&_p]:text-zinc-200 [&_strong]:font-semibold [&_strong]:text-crece-ink dark:[&_strong]:text-zinc-50">
          {children}
        </div>
      </div>,
      document.body,
    )

  const infoButtonClass = `${GEO_TOOLTIP_INFO_BUTTON_CLASS} ${buttonClassName}`.trim()
  const titleTriggerClass = `${TITLE_TRIGGER_CLASS} ${buttonClassName}`.trim()
  const triggerProps = {
    ref: btnRef,
    'aria-label': label || explainText,
    'aria-expanded': open,
    'aria-controls': panelId,
    onClick: toggleTip,
    onMouseEnter: hoverEnabled ? openTip : undefined,
    onMouseLeave: hoverEnabled ? scheduleClose : undefined,
  }

  return (
    <>
      <span className={`inline-flex items-center self-center ${className}`}>
        {triggerContent ? (
          <span
            {...triggerProps}
            role="button"
            tabIndex={0}
            className={titleTriggerClass}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                toggleTip()
              }
            }}
          >
            {triggerContent}
          </span>
        ) : (
          <button type="button" {...triggerProps} className={infoButtonClass}>
            <span aria-hidden className="select-none leading-none">
              i
            </span>
          </button>
        )}
      </span>
      {panel}
    </>
  )
}

/** Título opcional dentro del tooltip */
export function GeoTooltipTitle({ children }) {
  return <p className="text-xs font-bold uppercase tracking-wide text-crece-muted dark:text-zinc-400">{children}</p>
}

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { patchBrandAnalysisProvider, providerLabels } from '../api'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import { normalizeAnalysisProviders } from '../utils/analysisProviderCacheKey.js'

function providerLabel(provider, t) {
  const key = `prompts.providerLabels.${provider}`
  const tr = t(key)
  if (tr !== key) return tr
  return providerLabels[provider] || provider
}

function sameProviders(a, b) {
  const left = normalizeAnalysisProviders(a)
    .slice()
    .sort()
    .join('+')
  const right = normalizeAnalysisProviders(b)
    .slice()
    .sort()
    .join('+')
  return left === right
}

function FilterIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" className="h-4 w-4 shrink-0 text-crece-muted">
      <path
        d="M3 5h14M5.5 10h9M8 15h4"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  )
}

function ChevronIcon({ open }) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      aria-hidden="true"
      className={`h-4 w-4 shrink-0 text-crece-muted transition-transform duration-200 ${open ? '-rotate-180' : ''}`}
    >
      <path d="M6 8l4 4 4-4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 16 16" fill="none" aria-hidden="true" className="h-3.5 w-3.5 text-white">
      <path d="M3 8l3 3 7-7.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

/**
 * Multi-select de LLM (admin).
 * Perfil: persiste qué modelos se analizan en los próximos scans.
 * Dashboard (viewOnly): filtra la vista del análisis actual sin cambiar la config de marca.
 */
export function AnalysisProviderMultiSelect({
  brandId,
  savedProviders = [],
  availableProviders = [],
  className = '',
  onSaved,
  viewOnly = false,
  onViewChange,
}) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const [selected, setSelected] = useState([])
  const [saving, setSaving] = useState(false)
  const [menuStyle, setMenuStyle] = useState(null)
  const rootRef = useRef(null)
  const btnRef = useRef(null)
  const menuRef = useRef(null)
  const defaultedRef = useRef(false)
  const savedProvidersRef = useRef(savedProviders)
  const savingRef = useRef(false)

  savedProvidersRef.current = savedProviders

  const providers = useMemo(
    () => (Array.isArray(availableProviders) ? availableProviders.filter(Boolean) : []),
    [availableProviders],
  )

  const savedKey = useMemo(
    () =>
      normalizeAnalysisProviders(savedProviders)
        .slice()
        .sort()
        .join('+'),
    [savedProviders],
  )

  const persistSelection = useCallback(async (nextProviders) => {
    if (savingRef.current) return
    const list = normalizeAnalysisProviders(nextProviders)
    if (list.length === 0) return
    if (sameProviders(list, savedProvidersRef.current)) return

    if (viewOnly) {
      savedProvidersRef.current = list
      setSelected(list)
      onViewChange?.(list)
      return
    }

    if (!brandId) return
    savingRef.current = true
    setSaving(true)
    try {
      const r = await patchBrandAnalysisProvider(brandId, list)
      const saved = normalizeAnalysisProviders(r.analysis_providers ?? r.analysis_provider)
      savedProvidersRef.current = saved
      setSelected(saved)
      try {
        window.dispatchEvent(
          new CustomEvent('crece-analysis-provider-changed', {
            detail: { providers: saved },
          }),
        )
      } catch {
        /* ignore */
      }
      onSaved?.()
    } catch {
      setSelected(normalizeAnalysisProviders(savedProvidersRef.current))
    } finally {
      savingRef.current = false
      setSaving(false)
    }
  }, [brandId, onSaved, onViewChange, viewOnly])

  useEffect(() => {
    defaultedRef.current = false
  }, [brandId])

  useEffect(() => {
    const saved = normalizeAnalysisProviders(savedProviders)
    if (saved.length > 0) {
      setSelected(saved)
      return
    }
    if (providers.length === 0) {
      setSelected([])
      return
    }
    setSelected(providers)
    if (!defaultedRef.current && !viewOnly) {
      defaultedRef.current = true
      void persistSelection(providers)
    }
  }, [brandId, savedKey, providers, persistSelection, viewOnly])

  const updateMenuPosition = useCallback(() => {
    const btn = btnRef.current
    if (!btn) return
    const rect = btn.getBoundingClientRect()
    const gap = 8
    const edgePad = 8
    const vw = window.innerWidth
    const vh = window.innerHeight
    const width = Math.min(320, vw - edgePad * 2)
    const left = Math.max(edgePad, Math.min(rect.right - width, vw - width - edgePad))
    const spaceBelow = vh - rect.bottom - gap - edgePad
    const spaceAbove = rect.top - gap - edgePad
    const openUp = spaceBelow < 220 && spaceAbove > spaceBelow
    const maxHeight = Math.max(120, Math.min(openUp ? spaceAbove : spaceBelow, Math.floor(vh * 0.7), 420))
    setMenuStyle({
      left,
      width,
      maxWidth: width,
      maxHeight,
      ...(openUp ? { bottom: vh - rect.top + gap, top: 'auto' } : { top: rect.bottom + gap, bottom: 'auto' }),
    })
  }, [])

  useEffect(() => {
    if (!open) return undefined
    updateMenuPosition()
    const onScrollOrResize = () => updateMenuPosition()
    window.addEventListener('scroll', onScrollOrResize, true)
    window.addEventListener('resize', onScrollOrResize)
    return () => {
      window.removeEventListener('scroll', onScrollOrResize, true)
      window.removeEventListener('resize', onScrollOrResize)
    }
  }, [open, updateMenuPosition])

  useEffect(() => {
    if (!open) return undefined
    const onPointerDown = (e) => {
      const root = rootRef.current
      const menu = menuRef.current
      if (root?.contains(e.target) || menu?.contains(e.target)) return
      setOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  const applySelection = (nextProviders) => {
    const list = normalizeAnalysisProviders(nextProviders)
    if (list.length === 0) return
    setSelected(list)
    void persistSelection(list)
  }

  const toggleProvider = (provider) => {
    if (selected.includes(provider) && selected.length <= 1) return
    applySelection(
      selected.includes(provider) ? selected.filter((p) => p !== provider) : [...selected, provider],
    )
  }

  const selectOnly = (provider) => {
    applySelection([provider])
  }

  const selectAllPlan = () => {
    applySelection([...providers])
  }

  const triggerLabel = useMemo(() => {
    if (selected.length === 0) return t('adminAnalysisProvider.saving')
    if (selected.length === 1) return providerLabel(selected[0], t)
    if (selected.length === providers.length) return t('adminAnalysisProvider.allPlanSelected')
    return t('adminAnalysisProvider.triggerCount', { count: selected.length })
  }, [selected, providers.length, t])

  if ((!viewOnly && !brandId) || providers.length === 0) return null

  const dropdown = open
    ? createPortal(
        <div
          ref={menuRef}
          role="dialog"
          aria-label={t('adminAnalysisProvider.selectLabel')}
          style={menuStyle || undefined}
          className="fixed z-[200] flex flex-col overflow-hidden rounded-xl border border-gray-200/90 bg-white shadow-xl dark:border-white/10 dark:bg-zinc-900"
        >
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain py-1">
            <button
              type="button"
              onClick={selectAllPlan}
              className="flex w-full items-center gap-3 px-3 py-2.5 text-left text-sm text-crece-ink hover:bg-gray-50 dark:text-zinc-100 dark:hover:bg-zinc-800/80"
            >
              <span className="font-medium text-crece-muted">{t('adminAnalysisProvider.selectAllPlan')}</span>
            </button>
            <p className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wide text-crece-muted">
              {t('adminAnalysisProvider.sectionPlan')}
            </p>
            {providers.map((p) => {
              const checked = selected.includes(p)
              return (
                <div
                  key={p}
                  className="group flex w-full items-center gap-3 px-3 py-2 text-sm text-crece-ink hover:bg-gray-50 dark:text-zinc-100 dark:hover:bg-zinc-800/80"
                >
                  <button
                    type="button"
                    onClick={() => toggleProvider(p)}
                    className="flex min-w-0 flex-1 items-center gap-3 text-left"
                  >
                    <span
                      className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                        checked
                          ? 'border-blue-500 bg-blue-500'
                          : 'border-gray-300 bg-white dark:border-zinc-600 dark:bg-zinc-900'
                      }`}
                    >
                      {checked ? <CheckIcon /> : null}
                    </span>
                    <LlmProviderIcon provider={p} size="sm" />
                    <span className="truncate">{providerLabel(p, t)}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => selectOnly(p)}
                    className="shrink-0 rounded-md px-2 py-0.5 text-xs font-medium text-crece-muted opacity-0 transition-opacity hover:bg-gray-100 hover:text-crece-ink group-hover:opacity-100 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
                  >
                    {t('adminAnalysisProvider.only')}
                  </button>
                </div>
              )
            })}
          </div>
        </div>,
        document.body,
      )
    : null

  return (
    <div ref={rootRef} className={`inline-flex items-center gap-2 ${className}`.trim()}>
      <button
        ref={btnRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        disabled={saving}
        aria-expanded={open}
        aria-haspopup="dialog"
        className="inline-flex max-w-[min(100%,16rem)] items-center gap-2 rounded-lg border border-gray-200/90 bg-white px-3 py-1.5 text-sm font-medium text-crece-ink shadow-sm transition-colors hover:bg-gray-50 disabled:opacity-60 dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800/80"
      >
        <FilterIcon />
        <span className="truncate">{saving ? t('adminAnalysisProvider.saving') : triggerLabel}</span>
        <ChevronIcon open={open} />
      </button>
      {dropdown}
    </div>
  )
}

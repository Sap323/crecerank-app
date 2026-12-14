import { useState, useEffect } from 'react'
import { patchBrandDashboardVisibilityOverride } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'

/**
 * Plan Admin: override del % de visibilidad general en el dashboard (por marca).
 */
export function AdminDashboardVisibilityOverride({
  brandId,
  overridePct,
  lastScanPct,
  onSaved,
  className = '',
  embedded = false,
}) {
  const { t } = useI18n()
  const [input, setInput] = useState('')
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState('')

  useEffect(() => {
    if (overridePct != null && !Number.isNaN(Number(overridePct))) {
      setInput(String(overridePct))
    } else {
      setInput('')
    }
    setMsg('')
  }, [brandId, overridePct])

  const applyClear = async () => {
    setSaving(true)
    setMsg('')
    try {
      await patchBrandDashboardVisibilityOverride(brandId, null)
      setInput('')
      setMsg(t('adminVisibility.msgCleared'))
      try {
        window.dispatchEvent(new Event('crece-brand-config-changed'))
      } catch {
        /* ignore */
      }
      onSaved?.()
    } catch (e) {
      setMsg(e?.message || t('adminVisibility.saveError'))
    } finally {
      setSaving(false)
    }
  }

  const applySave = async () => {
    const raw = input.trim()
    if (raw === '') {
      await applyClear()
      return
    }
    const n = Number(raw.replace(',', '.'))
    if (Number.isNaN(n) || n < 0 || n > 100) {
      setMsg(t('adminVisibility.invalidRange'))
      return
    }
    setSaving(true)
    setMsg('')
    try {
      await patchBrandDashboardVisibilityOverride(brandId, Math.round(n * 10) / 10)
      setMsg(t('adminVisibility.msgSaved'))
      try {
        window.dispatchEvent(new Event('crece-brand-config-changed'))
      } catch {
        /* ignore */
      }
      onSaved?.()
    } catch (e) {
      setMsg(e?.message || t('adminVisibility.saveError'))
    } finally {
      setSaving(false)
    }
  }

  const scanLabel =
    lastScanPct != null && !Number.isNaN(Number(lastScanPct))
      ? `${Number(lastScanPct) % 1 === 0 ? Math.round(Number(lastScanPct)) : Number(lastScanPct).toFixed(1)}%`
      : '—'

  return (
    <div
      className={
        embedded
          ? className
          : `rounded-xl border border-violet-200/80 bg-violet-50/50 dark:border-violet-500/30 dark:bg-violet-950/25 px-3 py-3 ${className}`.trim()
      }
    >
      {!embedded ? (
        <p className="text-[10px] font-semibold uppercase tracking-wide text-violet-900 dark:text-violet-200/90">
          {t('adminVisibility.title')}
        </p>
      ) : (
        <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted dark:text-zinc-400">
          {t('adminVisibility.title')}
        </p>
      )}
      <p className="text-xs text-crece-muted dark:text-zinc-400 mt-1 mb-2 leading-relaxed">
        {t('adminVisibility.hint', { scan: scanLabel })}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor={`adm-vis-${brandId}`}>
          {t('adminVisibility.inputLabel')}
        </label>
        <input
          id={`adm-vis-${brandId}`}
          type="text"
          inputMode="decimal"
          placeholder={t('adminVisibility.placeholder')}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          className="w-[5.5rem] rounded-lg border border-violet-200 dark:border-violet-500/40 bg-white dark:bg-zinc-900 px-2.5 py-1.5 text-sm text-crece-ink tabular-nums"
        />
        <span className="text-xs text-crece-muted">%</span>
        <button
          type="button"
          disabled={saving}
          onClick={applySave}
          className="rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-violet-700 disabled:opacity-50 dark:bg-violet-600 dark:hover:bg-violet-500"
        >
          {saving ? t('adminVisibility.saving') : t('adminVisibility.save')}
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={applyClear}
          className="rounded-lg border border-violet-300 dark:border-violet-500/50 px-3 py-1.5 text-xs font-semibold text-violet-900 dark:text-violet-100 hover:bg-violet-100/80 dark:hover:bg-violet-900/40 disabled:opacity-40"
        >
          {t('adminVisibility.clear')}
        </button>
      </div>
      {msg ? <p className="text-xs mt-2 text-crece-muted">{msg}</p> : null}
    </div>
  )
}

import { useEffect, useState } from 'react'
import { appendPromptsToScan, getBrand, runScan } from '../api'
import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from '../constants/promptLimits.js'
import { useI18n } from '../i18n/I18nContext.jsx'

/**
 * Alta de prompts secundarios cuando ese set todavía no tiene análisis.
 * Si ya hay prompts guardados, también puede encolar solo ese set.
 */
export default function SecondaryPromptsComposer({ brandId, onStarted }) {
  const { t } = useI18n()
  const [existing, setExisting] = useState(null)
  const [draft, setDraft] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    getBrand()
      .then((b) => {
        if (cancelled) return
        const prompts = (Array.isArray(b?.prompts) ? b.prompts : []).filter(
          (p) => p?.prompt_set === 'secondary' && String(p.text || '').trim(),
        )
        setExisting(prompts)
      })
      .catch(() => {
        if (!cancelled) setExisting([])
      })
    return () => {
      cancelled = true
    }
  }, [brandId])

  const included = (existing || []).filter((p) => p.included_in_scan !== false)

  const submitLines = async (event) => {
    event.preventDefault()
    setError('')
    const lines = draft
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean)
    if (!lines.length) {
      setError(t('prompts.addModal.errorNoLines'))
      return
    }
    for (let i = 0; i < lines.length; i++) {
      if (lines[i].length < ANALYSIS_PROMPT_MIN_LEN) {
        setError(t('prompts.addModal.errorLineTooShort', { line: i + 1, min: ANALYSIS_PROMPT_MIN_LEN }))
        return
      }
      if (lines[i].length > ANALYSIS_PROMPT_MAX_LEN) {
        setError(t('prompts.addModal.errorLineTooLong', { line: i + 1, max: ANALYSIS_PROMPT_MAX_LEN }))
        return
      }
    }
    setBusy(true)
    try {
      await appendPromptsToScan(lines)
      setDraft('')
      if (onStarted) await onStarted()
    } catch (err) {
      setError(err?.message || t('prompts.addModal.submitError'))
    } finally {
      setBusy(false)
    }
  }

  const runExisting = async () => {
    if (!brandId || !included.length) return
    setError('')
    setBusy(true)
    try {
      await runScan(brandId, { promptSet: 'secondary' })
      if (onStarted) await onStarted()
    } catch (err) {
      setError(err?.message || t('prompts.addModal.submitError'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="crece-card p-5 sm:p-6 space-y-4">
      <div>
        <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{t('dashboard.secondaryAddTitle')}</h2>
        <p className="mt-2 text-sm text-crece-muted leading-relaxed">
          {included.length ? t('dashboard.secondaryAddExisting') : t('dashboard.secondaryEmpty')}
        </p>
      </div>
      {existing == null ? (
        <p className="text-sm text-crece-muted">{t('dashboard.loadingTitle')}</p>
      ) : included.length ? (
        <ol className="space-y-2 text-sm text-crece-ink dark:text-zinc-100">
          {included.map((p, i) => (
            <li key={p.id || i} className="rounded-xl border border-gray-200 bg-gray-50/80 px-3 py-2 dark:border-white/10 dark:bg-zinc-800/50">
              {p.text}
            </li>
          ))}
        </ol>
      ) : null}
      <form onSubmit={submitLines} className="space-y-3">
        <label htmlFor="secondary-prompts-draft" className="sr-only">
          {t('prompts.addModal.label')}
        </label>
        <textarea
          id="secondary-prompts-draft"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          rows={6}
          disabled={busy}
          placeholder={t('prompts.addModal.placeholder')}
          className="w-full rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm text-crece-ink placeholder:text-crece-muted focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15"
        />
        <p className="text-xs text-crece-muted">
          {t('prompts.addModal.hint', { min: ANALYSIS_PROMPT_MIN_LEN, max: ANALYSIS_PROMPT_MAX_LEN })}
        </p>
        {error ? (
          <p className="text-sm text-red-800 dark:text-red-200 bg-red-50 dark:bg-red-950/40 border border-red-200/80 dark:border-red-900/40 rounded-xl px-3 py-2 whitespace-pre-wrap break-words">
            {error}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <button
            type="submit"
            disabled={busy || !draft.trim()}
            className="inline-flex items-center justify-center rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 hover:bg-crece-mint-hover disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy ? t('prompts.addModal.submitting') : t('prompts.addModal.submit')}
          </button>
          {included.length ? (
            <button
              type="button"
              onClick={runExisting}
              disabled={busy}
              className="inline-flex items-center justify-center rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold text-crece-ink hover:bg-gray-50 disabled:opacity-50 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-100"
            >
              {busy ? t('dashboard.secondaryRunBusy') : t('dashboard.secondaryRun')}
            </button>
          ) : null}
        </div>
      </form>
    </div>
  )
}

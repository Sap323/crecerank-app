import { useI18n } from '../i18n/I18nContext.jsx'
import { normalizeRunsPerLlm, RUNS_PER_LLM_OPTIONS } from '../utils/adminScanProviders.js'

/**
 * Plan Admin: cuántas veces se corre cada prompt en cada LLM.
 */
export function AdminRunsPerLlmPicker({ value, onChange, disabled = false, className = '' }) {
  const { t } = useI18n()
  const selected = normalizeRunsPerLlm(value)

  return (
    <div className={className}>
      <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">{t('adminRunsPerLlm.title')}</p>
      <p className="text-xs text-crece-muted mt-1 mb-2">{t('adminRunsPerLlm.hint')}</p>
      <div
        role="group"
        aria-label={t('adminRunsPerLlm.title')}
        className="inline-flex overflow-hidden rounded-lg border border-gray-200/90 bg-white dark:border-white/10 dark:bg-zinc-900"
      >
        {RUNS_PER_LLM_OPTIONS.map((n) => {
          const active = selected === n
          return (
            <button
              key={n}
              type="button"
              disabled={disabled}
              aria-pressed={active}
              onClick={() => {
                if (n !== selected) onChange?.(n)
              }}
              className={`min-w-[2.25rem] px-3 py-1.5 text-sm font-medium tabular-nums transition-colors disabled:opacity-60 ${
                active
                  ? 'bg-blue-500 text-white'
                  : 'text-crece-ink hover:bg-gray-50 dark:text-zinc-100 dark:hover:bg-zinc-800/80'
              }`}
            >
              {n}
            </button>
          )
        })}
      </div>
    </div>
  )
}

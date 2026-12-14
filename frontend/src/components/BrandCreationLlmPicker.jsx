import { providerLabels } from '../api'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'
import { AdminRunsPerLlmPicker } from './AdminRunsPerLlmPicker.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import { ADMIN_SCAN_PROVIDER_IDS, DEFAULT_RUNS_PER_LLM } from '../utils/adminScanProviders.js'

function providerLabel(provider, t) {
  const key = `prompts.providerLabels.${provider}`
  const tr = t(key)
  if (tr !== key) return tr
  return providerLabels[provider] || provider
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 16 16" fill="none" aria-hidden="true" className="h-3.5 w-3.5 text-white">
      <path d="M3 8l3 3 7-7.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

/**
 * Plan Admin: checkboxes para elegir LLM antes del primer análisis de una marca nueva.
 */
export function BrandCreationLlmPicker({
  selected = [],
  onChange,
  runsPerLlm = DEFAULT_RUNS_PER_LLM,
  onRunsPerLlmChange,
  className = '',
}) {
  const { t } = useI18n()
  const providers = ADMIN_SCAN_PROVIDER_IDS

  const toggle = (provider) => {
    const checked = selected.includes(provider)
    if (checked && selected.length <= 1) return
    const next = checked ? selected.filter((p) => p !== provider) : [...selected, provider]
    onChange(next)
  }

  return (
    <div className={className}>
      <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">{t('brandCreateLlm.title')}</p>
      <p className="text-xs text-crece-muted mt-1 mb-3">{t('brandCreateLlm.hint')}</p>
      <div className="rounded-xl border border-violet-200/70 bg-violet-50/40 p-3 dark:border-violet-500/25 dark:bg-violet-950/20">
        <p className="px-1 pb-2 text-[11px] font-semibold uppercase tracking-wide text-violet-900/80 dark:text-violet-200/90">
          {t('adminAnalysisProvider.sectionPlan')}
        </p>
        <ul className="space-y-1">
          {providers.map((provider) => {
            const checked = selected.includes(provider)
            return (
              <li key={provider}>
                <button
                  type="button"
                  onClick={() => toggle(provider)}
                  className="flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left text-sm text-crece-ink hover:bg-white/80 dark:text-zinc-100 dark:hover:bg-zinc-900/60"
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
                  <LlmProviderIcon provider={provider} size="sm" />
                  <span>{providerLabel(provider, t)}</span>
                </button>
              </li>
            )
          })}
        </ul>
        {onRunsPerLlmChange ? (
          <div className="mt-3 border-t border-violet-200/70 pt-3 dark:border-violet-500/25">
            <AdminRunsPerLlmPicker value={runsPerLlm} onChange={onRunsPerLlmChange} />
          </div>
        ) : null}
      </div>
    </div>
  )
}

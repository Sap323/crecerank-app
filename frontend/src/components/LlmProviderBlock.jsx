import { providerLabels } from '../api'
import { LlmProviderIcon } from './LlmProviderIcon.jsx'

/**
 * Cabecera visual por LLM + contenedor con más aire para los runs.
 */
export function LlmProviderBlock({ provider, children, compact = false, runsPerLlm = 2 }) {
  const name = providerLabels[provider] || provider
  const runsLabel = compact ? `×${runsPerLlm} corridas` : `${runsPerLlm} corridas por análisis`
  if (compact) {
    return (
      <div className="rounded-xl border border-gray-100 bg-gradient-to-b from-gray-50/80 to-white p-2.5 shadow-sm dark:from-zinc-900/95 dark:to-zinc-900 dark:border-white/10">
        <div className="flex items-center gap-2 mb-2 pb-2 border-b border-gray-100 dark:border-white/10">
          <LlmProviderIcon provider={provider} size="sm" />
          <div className="min-w-0">
            <h3 className="text-sm font-bold text-crece-ink leading-tight truncate">{name}</h3>
            <p className="text-[10px] text-crece-muted">{runsLabel}</p>
          </div>
        </div>
        <div className="space-y-2">{children}</div>
      </div>
    )
  }
  return (
    <div className="rounded-2xl border border-gray-100 bg-gradient-to-b from-gray-50/90 to-white p-4 sm:p-5 shadow-sm dark:from-zinc-900/95 dark:to-zinc-900 dark:border-white/10">
      <div className="flex items-center gap-3 mb-4 pb-3 border-b border-gray-100">
        <LlmProviderIcon provider={provider} size="md" />
        <div>
          <h3 className="text-base font-bold text-crece-ink leading-tight">{name}</h3>
          <p className="text-xs text-crece-muted mt-0.5">{runsLabel}</p>
        </div>
      </div>
      <div className="space-y-4">{children}</div>
    </div>
  )
}

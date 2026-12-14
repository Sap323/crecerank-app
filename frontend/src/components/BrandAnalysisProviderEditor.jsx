import { useEffect, useRef, useState } from 'react'
import { patchBrandAnalysisProvider } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'
import { DEFAULT_RUNS_PER_LLM, normalizeRunsPerLlm } from '../utils/adminScanProviders.js'
import { normalizeAnalysisProviders } from '../utils/analysisProviderCacheKey.js'
import { AdminRunsPerLlmPicker } from './AdminRunsPerLlmPicker.jsx'
import { AnalysisProviderMultiSelect } from './AnalysisProviderMultiSelect.jsx'

/**
 * Plan Admin: preferencia de LLM y corridas por prompt para esta marca (Perfil).
 */
export function BrandAnalysisProviderEditor({
  brandId,
  analysisProvider,
  analysisProviders,
  availableProviders = [],
  runsPerLlm = DEFAULT_RUNS_PER_LLM,
  className = '',
  embedded = false,
  onSaved,
}) {
  const { t } = useI18n()
  const savedProviders = normalizeAnalysisProviders(analysisProviders ?? analysisProvider)
  const providers = Array.isArray(availableProviders) ? availableProviders : []
  const [runs, setRuns] = useState(() => normalizeRunsPerLlm(runsPerLlm))
  const [savingRuns, setSavingRuns] = useState(false)
  const savingRunsRef = useRef(false)

  useEffect(() => {
    setRuns(normalizeRunsPerLlm(runsPerLlm))
  }, [brandId, runsPerLlm])

  const persistRuns = async (next) => {
    const n = normalizeRunsPerLlm(next)
    if (!brandId || savingRunsRef.current) return
    if (n === normalizeRunsPerLlm(runsPerLlm)) {
      setRuns(n)
      return
    }
    savingRunsRef.current = true
    setSavingRuns(true)
    setRuns(n)
    try {
      await patchBrandAnalysisProvider(brandId, savedProviders, { runsPerLlm: n })
      onSaved?.()
    } catch {
      setRuns(normalizeRunsPerLlm(runsPerLlm))
    } finally {
      savingRunsRef.current = false
      setSavingRuns(false)
    }
  }

  return (
    <div className={embedded ? className : `mt-3 pt-3 border-t border-gray-100 dark:border-white/10 ${className}`.trim()}>
      <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted">
        {t('adminAnalysisProvider.title')}
      </p>
      <p className="text-xs text-crece-muted mt-1 mb-3">{t('adminAnalysisProvider.hint')}</p>
      <AnalysisProviderMultiSelect
        brandId={brandId}
        savedProviders={savedProviders}
        availableProviders={providers}
        onSaved={onSaved}
      />
      {providers.length > 0 ? (
        <AdminRunsPerLlmPicker
          className="mt-4"
          value={runs}
          onChange={persistRuns}
          disabled={savingRuns || !brandId}
        />
      ) : null}
    </div>
  )
}

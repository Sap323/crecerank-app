import { normalizeAnalysisProviders } from './analysisProviderCacheKey.js'

/** Cantidad de LLM por plan (alineado a app/dashboard/llm_scan_config.py). */
export function scanLlmCountForPlan(brand) {
  const plan = String(brand?.plan || '').toLowerCase()
  let count = 3
  if (plan === 'profesional' || plan === 'agencia' || plan === 'admin' || brand?.is_admin_plan) {
    count += 2
  }
  if (plan === 'admin' || brand?.is_admin_plan) {
    count += 2
  }
  return count
}

/** LLM que se ejecutarán en el próximo scan (prefs admin o plan completo). */
export function scanLlmCountForBrand(brand) {
  const selected = normalizeAnalysisProviders(brand?.analysis_providers)
  if (selected.length > 0) return selected.length
  if (brand?.is_admin_plan && brand?.scan_llm_configured === false) return 0
  return scanLlmCountForPlan(brand)
}

/** Minutos orientativos: 5 min por prompt incluido, hasta 20 prompts (100 min). */
export function estimatedScanMinutes(promptCount) {
  const n = Math.max(1, Math.min(20, Number(promptCount) || 1))
  return n * 5
}

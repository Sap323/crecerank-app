/** Clave estable para cachear payloads por combinación de LLM seleccionados. */
export function analysisProviderCacheKey(providers) {
  if (!Array.isArray(providers) || providers.length === 0) return '__all__'
  return [...providers].sort().join('+')
}

export function normalizeAnalysisProviders(value) {
  if (Array.isArray(value)) return value.filter(Boolean)
  if (value) return [value]
  return []
}

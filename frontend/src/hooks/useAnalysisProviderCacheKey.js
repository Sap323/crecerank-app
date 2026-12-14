import { useMemo } from 'react'
import { useAnalysisProvider } from '../context/AnalysisProviderContext.jsx'
import { analysisProviderCacheKey } from '../utils/analysisProviderCacheKey.js'
import { readStoredViewProviders } from '../utils/analysisViewProvidersStorage.js'

export function useEffectiveViewProviders(scanId = null) {
  const { viewProviders, activeBrandId } = useAnalysisProvider()
  return useMemo(() => {
    if (viewProviders.length > 0) return viewProviders
    if (!activeBrandId) return []
    return readStoredViewProviders(activeBrandId, scanId)
  }, [viewProviders, activeBrandId, scanId])
}

export function useAnalysisProviderCacheKey(scanId = null) {
  const effective = useEffectiveViewProviders(scanId)
  return useMemo(() => analysisProviderCacheKey(effective), [effective])
}

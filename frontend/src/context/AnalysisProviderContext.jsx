import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { listBrands, providerLabels } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'
import { normalizeAnalysisProviders } from '../utils/analysisProviderCacheKey.js'
import { canFilterAnalysisProviders } from '../utils/adminScanProviders.js'

const AnalysisProviderContext = createContext(null)

function providerLabel(provider, t) {
  const key = `prompts.providerLabels.${provider}`
  const tr = t(key)
  if (tr !== key) return tr
  return providerLabels[provider] || provider
}

export function AnalysisProviderProvider({ user, children }) {
  const { t } = useI18n()
  const enabled = canFilterAnalysisProviders(user)
  const [brandsPayload, setBrandsPayload] = useState(null)
  const [optimisticProviders, setOptimisticProviders] = useState(null)
  const [viewProviders, setViewProviders] = useState([])
  const [scanViewProviders, setScanViewProviders] = useState([])

  const reload = useCallback(async () => {
    if (!enabled) {
      setBrandsPayload(null)
      return
    }
    try {
      const data = await listBrands()
      setBrandsPayload(data)
    } catch {
      setBrandsPayload(null)
    }
  }, [enabled])

  useEffect(() => {
    reload()
  }, [reload, user?.id])

  useEffect(() => {
    if (!enabled) return undefined
    const onProviderChange = (event) => {
      if (event?.detail?.providers !== undefined) {
        setOptimisticProviders(normalizeAnalysisProviders(event.detail.providers))
      }
      reload().finally(() => {
        setOptimisticProviders(null)
      })
    }
    const onBrandConfigChange = () => {
      setOptimisticProviders(null)
      reload()
    }
    window.addEventListener('crece-analysis-provider-changed', onProviderChange)
    window.addEventListener('crece-brand-config-changed', onBrandConfigChange)
    return () => {
      window.removeEventListener('crece-analysis-provider-changed', onProviderChange)
      window.removeEventListener('crece-brand-config-changed', onBrandConfigChange)
    }
  }, [enabled, reload])

  const activeBrandId = brandsPayload?.active_brand_id
  const activeBrand = useMemo(() => {
    const list = brandsPayload?.brands || []
    return list.find((b) => b.id === activeBrandId) || list.find((b) => b.is_active) || null
  }, [brandsPayload, activeBrandId])

  useEffect(() => {
    setScanViewProviders([])
  }, [activeBrandId])

  const storedProviders = enabled
    ? normalizeAnalysisProviders(activeBrand?.analysis_providers ?? activeBrand?.analysis_provider)
    : []
  const activeProviders =
    optimisticProviders != null ? optimisticProviders : storedProviders
  const availableProviders = activeBrand?.available_analysis_providers || []
  const activeProvider =
    viewProviders.length === 1
      ? viewProviders[0]
      : activeProviders.length === 1
        ? activeProviders[0]
        : null
  const isFiltered = viewProviders.length > 0
  const showSidebarChip =
    viewProviders.length > 0 &&
    scanViewProviders.length > 0 &&
    viewProviders.length < scanViewProviders.length
  const activeProviderLabels = (viewProviders.length > 0 ? viewProviders : activeProviders).map((p) =>
    providerLabel(p, t),
  )
  const activeProviderLabel = activeProviderLabels.join(' · ')

  const value = useMemo(
    () => ({
      enabled,
      activeBrandId: activeBrand?.id ?? null,
      activeProviders,
      activeProvider,
      activeProviderLabel,
      activeProviderLabels,
      isFiltered,
      showSidebarChip,
      availableProviders,
      viewProviders,
      setViewProviders,
      scanViewProviders,
      setScanViewProviders,
      reload,
    }),
    [
      enabled,
      activeProviders,
      activeProvider,
      activeProviderLabel,
      activeProviderLabels,
      isFiltered,
      showSidebarChip,
      availableProviders,
      viewProviders,
      scanViewProviders,
      activeBrand,
      reload,
    ],
  )

  return <AnalysisProviderContext.Provider value={value}>{children}</AnalysisProviderContext.Provider>
}

export function useAnalysisProvider() {
  const ctx = useContext(AnalysisProviderContext)
  if (!ctx) {
    return {
      enabled: false,
      activeBrandId: null,
      activeProviders: [],
      activeProvider: null,
      activeProviderLabel: null,
      activeProviderLabels: [],
      isFiltered: false,
      showSidebarChip: false,
      availableProviders: [],
      viewProviders: [],
      setViewProviders: () => {},
      scanViewProviders: [],
      setScanViewProviders: () => {},
      reload: () => {},
    }
  }
  return ctx
}

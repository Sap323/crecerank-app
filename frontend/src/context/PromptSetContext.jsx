import { createContext, useCallback, useContext, useEffect, useMemo, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { setActivePromptSet } from '../api'
import { useAnalysisProvider } from './AnalysisProviderContext.jsx'
import { isAdminPlanUser } from '../utils/adminScanProviders.js'
import { readStoredPromptSet, writeStoredPromptSet } from '../utils/promptSetStorage.js'

const PromptSetContext = createContext(null)

export function PromptSetProvider({ user, children }) {
  const enabled = isAdminPlanUser(user)
  const { activeBrandId } = useAnalysisProvider()
  const [searchParams, setSearchParams] = useSearchParams()
  const prevBrandId = useRef(null)

  const urlSet = searchParams.get('prompt_set')
  const promptSet = !enabled
    ? 'primary'
    : urlSet === 'secondary'
      ? 'secondary'
      : urlSet === 'primary'
        ? 'primary'
        : activeBrandId
          ? readStoredPromptSet(activeBrandId)
          : 'primary'

  // Antes de que los hijos disparen sus fetches: el módulo tiene que coincidir con este render.
  setActivePromptSet(enabled ? promptSet : 'primary')

  useEffect(() => {
    if (!enabled || !activeBrandId) return
    const brandChanged = prevBrandId.current && prevBrandId.current !== activeBrandId
    prevBrandId.current = activeBrandId
    if (brandChanged) {
      const stored = readStoredPromptSet(activeBrandId)
      const next = new URLSearchParams(searchParams)
      if (stored === 'secondary') next.set('prompt_set', 'secondary')
      else next.delete('prompt_set')
      next.delete('scan_id')
      next.delete('from_scan_id')
      setSearchParams(next, { replace: true })
      return
    }
    if (urlSet === 'primary' || urlSet === 'secondary') {
      writeStoredPromptSet(activeBrandId, urlSet)
      return
    }
    if (readStoredPromptSet(activeBrandId) === 'secondary') {
      const next = new URLSearchParams(searchParams)
      next.set('prompt_set', 'secondary')
      setSearchParams(next, { replace: true })
    }
  }, [enabled, activeBrandId, urlSet, searchParams, setSearchParams])

  const setPromptSet = useCallback(
    (next) => {
      if (!enabled) return
      const value = next === 'secondary' ? 'secondary' : 'primary'
      if (value === promptSet) return
      setActivePromptSet(value)
      if (activeBrandId) writeStoredPromptSet(activeBrandId, value)
      const params = new URLSearchParams(searchParams)
      if (value === 'secondary') params.set('prompt_set', 'secondary')
      else params.delete('prompt_set')
      params.delete('scan_id')
      params.delete('from_scan_id')
      setSearchParams(params, { replace: true })
    },
    [enabled, promptSet, activeBrandId, searchParams, setSearchParams],
  )

  const value = useMemo(
    () => ({ enabled, promptSet, setPromptSet }),
    [enabled, promptSet, setPromptSet],
  )

  return <PromptSetContext.Provider value={value}>{children}</PromptSetContext.Provider>
}

export function usePromptSet() {
  const ctx = useContext(PromptSetContext)
  if (!ctx) {
    return { enabled: false, promptSet: 'primary', setPromptSet: () => {} }
  }
  return ctx
}

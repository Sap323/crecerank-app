import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { usePostHog } from 'posthog-js/react'
import { getScanRunning, getScanStatus } from './api'
import { capturePosthogOnce } from './utils/posthogUser.js'
import {
  celebrateScanComplete,
  clearWatchingScanId,
  CRECE_SCAN_COMPLETED_EVENT,
  dispatchScanCompletedEvent,
  persistWatchingScanId,
  readWatchingScanId,
  resetScanCompleteCelebration,
} from './utils/scanCompleteCelebration.js'
import { markPlaybookScanUpdated } from './utils/geoPlaybookUtils.js'

const ScanRunningContext = createContext(null)

const POLL_MS_ACTIVE = 4000
const POLL_MS_IDLE = 90000
const WATCH_SCAN_MS = 2000

/**
 * Polling de /dashboard/scan-running + seguimiento por scan_id (getScanStatus).
 * Título de pestaña al completar vía celebrateScanComplete.
 */
export function ScanRunningProvider({ user, children }) {
  const posthog = usePostHog()
  const [scanRunning, setScanRunning] = useState(false)
  const [scanRunningId, setScanRunningId] = useState(null)
  const [scanRunningBrandId, setScanRunningBrandId] = useState(null)
  const [scanRunningBrandUrl, setScanRunningBrandUrl] = useState(null)
  const [promptRecalcBusy, setPromptRecalcBusy] = useState(false)
  const [watchedScanId, setWatchedScanId] = useState(null)

  const watchedBrandUrlRef = useRef(null)
  const completedScanIdsRef = useRef(new Set())

  const finishWatch = useCallback((scanId, brandUrl, source) => {
    const sid = scanId ? String(scanId).trim() : ''
    if (!sid) return
    setWatchedScanId(null)
    clearWatchingScanId()
    if (completedScanIdsRef.current.has(sid)) return
    completedScanIdsRef.current.add(sid)
    celebrateScanComplete({ scanId: sid, brandUrl, source })
    markPlaybookScanUpdated()
    dispatchScanCompletedEvent({ scanId: sid, brandUrl })
    capturePosthogOnce(
      posthog,
      'scan_completed',
      { scan_id: sid, source: source || 'watch' },
      `scan_completed.${sid}`,
    )
  }, [posthog])

  const refresh = useCallback(async () => {
    if (!user) {
      setScanRunning(false)
      setScanRunningId(null)
      setScanRunningBrandId(null)
      setScanRunningBrandUrl(null)
      setPromptRecalcBusy(false)
      return
    }
    try {
      const r = await getScanRunning()
      const nowRunning = Boolean(r?.scan_running)
      setScanRunning(nowRunning)
      setScanRunningId(r?.scan_running_id || null)
      setScanRunningBrandId(r?.scan_running_brand_id || null)
      const burl = r?.scan_running_brand_url || null
      setScanRunningBrandUrl(burl)
      if (burl) watchedBrandUrlRef.current = burl
      setPromptRecalcBusy(Boolean(r?.prompt_recalc_busy))
    } catch {
      setScanRunning(false)
      setScanRunningId(null)
      setScanRunningBrandId(null)
      setScanRunningBrandUrl(null)
      setPromptRecalcBusy(false)
    }
  }, [user])

  useEffect(() => {
    refresh()
  }, [user, refresh])

  useEffect(() => {
    if (!user) return undefined
    const onVis = () => {
      if (document.visibilityState === 'visible') void refresh()
    }
    document.addEventListener('visibilitychange', onVis)
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [user, refresh])

  const pollActive = scanRunning || promptRecalcBusy || Boolean(watchedScanId)

  useEffect(() => {
    if (!user) return undefined
    const ms = pollActive ? POLL_MS_ACTIVE : POLL_MS_IDLE
    const id = window.setInterval(() => {
      void refresh()
    }, ms)
    return () => window.clearInterval(id)
  }, [user, pollActive, refresh])

  /** Reanudar seguimiento tras recarga (análisis siguió en servidor). */
  useEffect(() => {
    if (!user || watchedScanId) return
    const stored = readWatchingScanId()
    if (!stored) return
    let cancelled = false
    getScanStatus(stored)
      .then((s) => {
        if (cancelled) return
        if (s.status === 'completed') {
          finishWatch(stored, watchedBrandUrlRef.current, 'resume-storage')
        } else if (s.status === 'failed') {
          setWatchedScanId(null)
          clearWatchingScanId()
        } else {
          setWatchedScanId(stored)
        }
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [user, watchedScanId, finishWatch])

  /** Poll getScanStatus del análisis que el usuario inició (misma lógica que Setup + email). */
  useEffect(() => {
    if (!user || !watchedScanId) return undefined

    let cancelled = false

    const tick = async () => {
      try {
        const s = await getScanStatus(watchedScanId)
        if (cancelled) return
        if (s.status === 'completed') {
          finishWatch(watchedScanId, watchedBrandUrlRef.current, 'watch-poll')
          void refresh()
        } else if (s.status === 'failed') {
          setWatchedScanId(null)
          clearWatchingScanId()
          void refresh()
        }
      } catch {
        /* red/API; siguiente tick */
      }
    }

    void tick()
    const id = window.setInterval(() => {
      void tick()
    }, WATCH_SCAN_MS)
    return () => {
      cancelled = true
      window.clearInterval(id)
    }
  }, [user, watchedScanId, finishWatch, refresh])

  useEffect(() => {
    if (!user) return undefined
    const onCompleted = () => {
      setWatchedScanId(null)
      clearWatchingScanId()
      void refresh()
    }
    window.addEventListener(CRECE_SCAN_COMPLETED_EVENT, onCompleted)
    return () => window.removeEventListener(CRECE_SCAN_COMPLETED_EVENT, onCompleted)
  }, [user, refresh])

  const notifyScanStarted = useCallback(
    (scanId) => {
      const sid = scanId ? String(scanId).trim() : ''
      if (sid) {
        completedScanIdsRef.current.delete(sid)
        resetScanCompleteCelebration(sid)
        persistWatchingScanId(sid)
        setWatchedScanId(sid)
      }
      setScanRunning(true)
      if (sid) setScanRunningId(sid)
      queueMicrotask(() => refresh())
    },
    [refresh],
  )

  const showPeripheralScanUi = Boolean(
    (scanRunning || promptRecalcBusy) && user?.has_any_completed_scan,
  )

  const value = useMemo(
    () => ({
      scanRunning,
      scanRunningId,
      scanRunningBrandId,
      scanRunningBrandUrl,
      promptRecalcBusy,
      watchedScanId,
      showPeripheralScanUi,
      refreshScanRunning: refresh,
      notifyScanStarted,
    }),
    [
      scanRunning,
      scanRunningId,
      scanRunningBrandId,
      scanRunningBrandUrl,
      promptRecalcBusy,
      watchedScanId,
      showPeripheralScanUi,
      refresh,
      notifyScanStarted,
    ],
  )

  return <ScanRunningContext.Provider value={value}>{children}</ScanRunningContext.Provider>
}

export function useScanRunning() {
  const ctx = useContext(ScanRunningContext)
  if (!ctx) {
    return {
      scanRunning: false,
      scanRunningId: null,
      scanRunningBrandId: null,
      scanRunningBrandUrl: null,
      promptRecalcBusy: false,
      watchedScanId: null,
      showPeripheralScanUi: false,
      refreshScanRunning: async () => {},
      notifyScanStarted: () => {},
    }
  }
  return ctx
}
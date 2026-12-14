import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'

/**
 * SPA: asegura $pageview en cada ruta (el autocapture a veces solo ve la carga inicial).
 * Sin esto, PostHog puede quedar en "Waiting for events" si el usuario no dispara otros eventos.
 */
export default function PostHogRouteCapture() {
  const location = useLocation()
  const posthog = usePostHog()
  const first = useRef(true)

  useEffect(() => {
    if (!posthog || typeof posthog.capture !== 'function') return
    const url = typeof window !== 'undefined' ? window.location.href : ''
    posthog.capture('$pageview', {
      $current_url: url,
    })
    if (import.meta.env.DEV && first.current) {
      first.current = false
      console.debug('[CreceRank] PostHog $pageview', location.pathname)
    }
  }, [location.pathname, location.search, posthog])

  return null
}

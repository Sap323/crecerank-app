import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router-dom'
import { trackGaEvent, trackGaPageView, trackMetaCustom } from './utils/googleTag.js'

/**
 * SPA: page_view de GA4 en cada ruta (config usa send_page_view: false).
 * Eventos custom de visita (una vez por llegada a la pestaña, no por re-render).
 */
export default function GoogleTagRouteCapture() {
  const location = useLocation()
  const lastCustomVisit = useRef('')

  useEffect(() => {
    const path = `${location.pathname}${location.search || ''}`
    trackGaPageView(path)

    const tab = new URLSearchParams(location.search).get('tab')
    let visitKey = ''
    if (location.pathname === '/perfil' && tab === 'pagos') visitKey = 'ver_pagos'
    else if (location.pathname === '/accionables-geo') visitKey = 'ver_accionables'
    else if (location.pathname === '/setup') visitKey = 'entra_setup'

    if (!visitKey) {
      lastCustomVisit.current = ''
      return
    }
    if (lastCustomVisit.current === visitKey) return
    lastCustomVisit.current = visitKey

    if (visitKey === 'ver_pagos') {
      trackGaEvent('ver_pagos')
      trackMetaCustom('VerPagos')
    } else if (visitKey === 'ver_accionables') {
      trackGaEvent('ver_accionables')
      trackMetaCustom('VerAccionables')
    } else if (visitKey === 'entra_setup') {
      trackGaEvent('entra_setup')
      trackMetaCustom('EntraSetup')
    }
  }, [location.pathname, location.search])

  return null
}

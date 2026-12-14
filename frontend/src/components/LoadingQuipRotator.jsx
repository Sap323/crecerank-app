import { useRotatingLoadingQuip } from '../hooks/useRotatingLoadingQuip.js'

/**
 * Texto de carga que rota frases al azar (ver loadingQuips.js).
 */
export default function LoadingQuipRotator({ intervalMs = 3200, className = '' }) {
  const phrase = useRotatingLoadingQuip(intervalMs)
  return (
    <p key={phrase} className={`crece-loading-quip ${className}`.trim()} aria-live="polite">
      {phrase}
    </p>
  )
}

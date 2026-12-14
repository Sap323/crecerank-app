import { useInViewOnce } from '../hooks/useInViewOnce.js'

/**
 * Entrada al scroll: animación CSS con ligero rebote y escala (ver `.crece-dashboard-reveal-wrap` en index.css).
 */
export function RevealOnScroll({ children, className = '', delayMs = 0 }) {
  const [ref, visible, reduced] = useInViewOnce()

  return (
    <div
      ref={ref}
      className={`crece-dashboard-reveal-wrap ${visible ? 'is-visible' : ''} ${className}`.trim()}
      style={visible && !reduced && delayMs > 0 ? { animationDelay: `${delayMs}ms` } : undefined}
    >
      {children}
    </div>
  )
}

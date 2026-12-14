import { Link } from 'react-router-dom'

/**
 * Link minimal de navegación: texto + flecha que se desliza al hover.
 * Reemplaza los botones con borde de "Ver todos / Ver detalles / Ver análisis".
 */
export default function ArrowLink({ to, children, className = '' }) {
  return (
    <Link
      to={to}
      className={`group inline-flex items-center gap-1 text-sm font-semibold text-crece-ink dark:text-zinc-100 transition-colors hover:text-black dark:hover:text-white whitespace-nowrap ${className}`.trim()}
    >
      <span className="underline-offset-4 decoration-crece-ink/25 dark:decoration-white/30 group-hover:underline">
        {children}
      </span>
      <span
        aria-hidden
        className="transition-transform duration-200 ease-out group-hover:translate-x-0.5"
      >
        →
      </span>
    </Link>
  )
}

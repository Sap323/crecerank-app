/**
 * Logos oficiales CreceRank (PNG en /public).
 * - logo-light.png: Recurso 6_1 — tema claro (fondo blanco)
 * - logo-dark.png: Recurso 6_2 — tema oscuro (html.dark)
 * - logo-mark: isologo / favicon
 * @param {{ className?: string, variant?: 'full' | 'mark', compact?: boolean }} props
 */
export default function BrandLogo({ className = '', variant = 'full', compact = false }) {
  if (variant === 'mark') {
    return (
      <img
        src="/logo-mark.png"
        alt=""
        className={`h-8 w-8 sm:h-9 sm:w-9 object-contain shrink-0 ${className}`}
        width={36}
        height={36}
        aria-hidden
      />
    )
  }

  const sizeCls = compact
    ? 'h-7 w-auto sm:h-8 object-left object-contain max-w-[min(100%,168px)] sm:max-w-[188px]'
    : 'h-8 w-auto sm:h-10 object-left object-contain max-w-[min(100%,200px)] sm:max-w-[220px]'
  const imgCls = `${sizeCls} ${className}`.trim()

  return (
    <span className="inline-flex items-center">
      <img
        src="/logo-light.png"
        alt="crecerank"
        className={`${imgCls} dark:hidden`}
        width={compact ? 168 : 200}
        height={compact ? 32 : 40}
      />
      <img
        src="/logo-dark.png"
        alt="crecerank"
        className={`${imgCls} hidden dark:block`}
        width={compact ? 168 : 200}
        height={compact ? 32 : 40}
      />
    </span>
  )
}

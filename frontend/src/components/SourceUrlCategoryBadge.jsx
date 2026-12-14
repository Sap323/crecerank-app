import { useI18n } from '../i18n/I18nContext.jsx'

export function categoryLabel(cat, t) {
  if (!cat) return '—'
  const key = `fuentes.category.${String(cat).toLowerCase()}`
  const tr = t(key)
  return tr !== key ? tr : cat
}

/** Etiqueta breve para el centro del donut (evita texto largo dentro del círculo). */
export function categoryLabelShort(cat, t) {
  if (!cat) return '—'
  const key = `fuentes.categoryShort.${String(cat).toLowerCase()}`
  const tr = t(key)
  return tr !== key ? tr : categoryLabel(cat, t)
}

/** Mismos estilos que la tabla de /fuentes. */
export const URL_CATEGORY_BADGE = {
  ugc: 'bg-cyan-50 text-cyan-700 border-cyan-100 dark:bg-cyan-950/35 dark:text-cyan-200 dark:border-cyan-400/30',
  corporate:
    'bg-amber-50 text-amber-700 border-amber-100 dark:bg-amber-950/35 dark:text-amber-200 dark:border-amber-400/30',
  own_brand:
    'bg-emerald-50 text-emerald-700 border-emerald-100 dark:bg-emerald-950/35 dark:text-emerald-200 dark:border-emerald-400/30',
  editorial:
    'bg-orange-50 text-orange-700 border-orange-100 dark:bg-orange-950/35 dark:text-orange-200 dark:border-orange-400/30',
  reference:
    'bg-blue-50 text-blue-700 border-blue-100 dark:bg-blue-950/35 dark:text-blue-200 dark:border-blue-400/30',
  other:
    'bg-zinc-100 text-zinc-700 border-zinc-200/90 dark:bg-zinc-800/70 dark:text-zinc-200 dark:border-white/12',
}

export function UrlCategoryBadge({ cat, className = '', short = false }) {
  const { t } = useI18n()
  const c = (cat || 'other').toLowerCase()
  const cls = URL_CATEGORY_BADGE[c] || URL_CATEGORY_BADGE.other
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold ${cls} ${className}`.trim()}
      title={short ? categoryLabel(cat, t) : t('fuentes.categoryBadgeTitle')}
    >
      {short ? categoryLabelShort(cat, t) : categoryLabel(cat, t)}
    </span>
  )
}

/**
 * Tiempo / dificultad orientativos para la UI (no sustituyen criterio profesional).
 * @param {object} c — check GEO
 * @param {(key: string) => string} t — i18n
 */
export function effortMetaForCheck(c, t) {
  const id = String(c?.id || '')
  if (id.startsWith('src_geo_')) {
    return {
      time: t('geoAccionables.effort.source.time'),
      difficulty: t('geoAccionables.effort.source.difficulty'),
    }
  }
  if (id === 'site_speed') {
    return {
      time: t('geoAccionables.effort.override.site_speed.time'),
      difficulty: t('geoAccionables.effort.override.site_speed.difficulty'),
    }
  }
  const cat = ['technical', 'content', 'off_page'].includes(c?.category) ? c.category : 'technical'
  return {
    time: t(`geoAccionables.effort.category.${cat}.time`),
    difficulty: t(`geoAccionables.effort.category.${cat}.difficulty`),
  }
}

/** Enlace al blog (búsqueda por título del accionable). */
export function blogUrlForGeoCheck(c) {
  const q = (c?.title || 'GEO').trim().slice(0, 96)
  return `https://crecerank.com/blog/?s=${encodeURIComponent(q)}`
}

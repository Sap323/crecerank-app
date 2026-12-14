/** Contenedor scroll del layout (`Layout.jsx` → `#crece-app-main`). */
export function scrollAppMainToTop(behavior = 'auto') {
  document.getElementById('crece-app-main')?.scrollTo({ top: 0, left: 0, behavior })
}

/** Persistencia del tema (solo cliente). Sincroniza con <html class="dark">. */
export const THEME_KEY = 'crecerank-theme'

export function getTheme() {
  if (typeof window === 'undefined') return 'light'
  return localStorage.getItem(THEME_KEY) === 'dark' ? 'dark' : 'light'
}

/** @param {'light' | 'dark'} mode */
export function setTheme(mode) {
  const dark = mode === 'dark'
  try {
    localStorage.setItem(THEME_KEY, dark ? 'dark' : 'light')
  } catch {
    /* ignore */
  }
  document.documentElement.classList.toggle('dark', dark)
}

export function initThemeFromStorage() {
  document.documentElement.classList.toggle('dark', getTheme() === 'dark')
}

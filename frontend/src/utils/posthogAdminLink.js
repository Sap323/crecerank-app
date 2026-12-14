/**
 * Enlaces al panel de PostHog para admin (personas).
 * distinct_id en CreceRank = users.id (ver posthogUser.js → identifyCreceUser).
 */

function stripQuotes(s) {
  let t = String(s || '').trim()
  if (
    t.length >= 2 &&
    ((t[0] === '"' && t[t.length - 1] === '"') || (t[0] === "'" && t[t.length - 1] === "'"))
  ) {
    t = t.slice(1, -1).trim()
  }
  return t
}

/** Config efectiva: servidor (/public/posthog-config) + VITE_* en dev. */
export function mergePosthogAdminConfig(serverCfg) {
  const viteProject = stripQuotes(
    import.meta.env.VITE_PUBLIC_POSTHOG_PROJECT_ID || import.meta.env.VITE_POSTHOG_PROJECT_ID || '',
  )
  const viteAppHost = stripQuotes(
    import.meta.env.VITE_PUBLIC_POSTHOG_APP_HOST || import.meta.env.VITE_POSTHOG_APP_HOST || '',
  )
  const base = serverCfg && typeof serverCfg === 'object' ? { ...serverCfg } : {}
  if (!base.project_id && viteProject) base.project_id = viteProject
  if (!base.app_host && viteAppHost) base.app_host = viteAppHost
  if (!base.app_host && base.host) {
    const ingest = String(base.host).replace(/\/$/, '')
    const map = {
      'https://us.i.posthog.com': 'https://us.posthog.com',
      'https://eu.i.posthog.com': 'https://eu.posthog.com',
    }
    base.app_host = map[ingest] || 'https://us.posthog.com'
  }
  return base
}

function stripHost(h) {
  return String(h || '')
    .trim()
    .replace(/\/$/, '')
}

/**
 * @param {{ app_host?: string, project_id?: string | number | null }} cfg
 * @param {{ id?: string, email?: string }} user
 * @returns {string | null}
 */
export function posthogPersonUrl(cfg, user) {
  const projectId = cfg?.project_id
  const appHost = stripHost(cfg?.app_host) || 'https://us.posthog.com'
  const id = user?.id ? String(user.id).trim() : ''
  if (!projectId || !id) return null
  return `${appHost}/project/${encodeURIComponent(String(projectId))}/person/${encodeURIComponent(id)}`
}

/**
 * Búsqueda en Persons (útil si el perfil se creó con email antes del merge).
 * @param {{ app_host?: string, project_id?: string | number | null }} cfg
 * @param {string} query
 * @returns {string | null}
 */
export function posthogPersonsSearchUrl(cfg, query) {
  const projectId = cfg?.project_id
  const appHost = stripHost(cfg?.app_host) || 'https://us.posthog.com'
  const q = String(query || '').trim()
  if (!projectId || !q) return null
  const params = new URLSearchParams({ search: q })
  return `${appHost}/project/${encodeURIComponent(String(projectId))}/persons?${params}`
}

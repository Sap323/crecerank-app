#!/usr/bin/env node
/**
 * Avisos en build (Render pone RENDER=true). No imprime secretos.
 */
function strip(v) {
  if (v == null) return ''
  let s = String(v).trim()
  const last = s[s.length - 1]
  if (s.length >= 2 && ((s[0] === '"' && last === '"') || (s[0] === "'" && last === "'"))) {
    s = s.slice(1, -1).trim()
  }
  return s
}

const onRender = String(process.env.RENDER || '').toLowerCase() === 'true'
const posthog =
  strip(process.env.VITE_PUBLIC_POSTHOG_KEY) || strip(process.env.VITE_POSTHOG_KEY)
const api = strip(process.env.VITE_API_URL) || strip(process.env.VITE_BACKEND_URL)

if (onRender) {
  if (!posthog) {
    console.info(
      '\n[crecerank build] Sin VITE_PUBLIC_POSTHOG_KEY en el build: PostHog puede cargarse en runtime con PUBLIC_POSTHOG_KEY en el servidor (GET /public/posthog-config).\n',
    )
  } else {
    console.info('[crecerank build] PostHog: clave presente en entorno de build (longitud ok).')
  }
  if (!api) {
    console.info(
      '[crecerank build] VITE_API_URL vacía: OK si el front y el API comparten el mismo origen (SERVE_SPA_DIR). Si el front está en otro dominio, definí VITE_API_URL antes del build.\n',
    )
  }
}

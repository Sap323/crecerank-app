import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

/** Siempre la carpeta `frontend/` (aunque `vite build` se invoque desde la raíz del repo). */
const frontendDir = path.dirname(fileURLToPath(import.meta.url))

const backend = 'http://localhost:8000'

const proxyToBackend = { target: backend, changeOrigin: true }

/**
 * Todo `/setup/*` va al API salvo GET/HEAD de `/setup` (ruta de la SPA).
 * Así no se “pierde” ningún endpoint nuevo (p. ej. PUT/POST /setup/active-brand).
 */
const setupProxy = {
  target: backend,
  changeOrigin: true,
  bypass(req) {
    const pathOnly = (req.url || '').split('?')[0] || ''
    if (pathOnly === '/setup' || pathOnly === '/setup/') {
      if (req.method === 'GET' || req.method === 'HEAD') {
        // Devolver la SPA; `false` no aplica history fallback y Chrome ve 404 en rutas cliente.
        return '/index.html'
      }
    }
    return undefined
  },
}

/**
 * API bajo /dashboard/* (panel, run, etc.) — NO proxificar GET/HEAD de `/dashboard` a secas:
 * es la página React; si va al FastAPI devuelve 404 {"detail":"Not Found"}.
 */
const dashboardProxy = {
  target: backend,
  changeOrigin: true,
  bypass(req) {
    const pathOnly = (req.url || '').split('?')[0] || ''
    if (pathOnly === '/dashboard' || pathOnly === '/dashboard/') {
      if (req.method === 'GET' || req.method === 'HEAD') {
        return '/index.html'
      }
    }
    return undefined
  },
}

const competidoresProxy = {
  target: backend,
  changeOrigin: true,
  bypass(req) {
    const pathOnly = (req.url || '').split('?')[0] || ''
    if (pathOnly === '/competidores' || pathOnly === '/competidores/') {
      if (req.method === 'GET' || req.method === 'HEAD') {
        return '/index.html'
      }
    }
    return undefined
  },
}

/** Páginas React bajo /admin. El API vive en subrutas (/runs, /items, …). */
const ADMIN_SPA_PATHS = new Set([
  '/admin/usuarios',
  '/admin/registro',
  '/admin/actividad',
  '/admin/mcp',
  '/admin/testing',
  '/admin/testing/visibilidad',
  '/admin/testing/ad-library',
  '/admin/testing/content-gap',
  '/admin/testing/content-studio',
  '/admin/testing/ugc-mentions',
  '/admin/testing/geo-digest',
  '/admin/testing/google-maps',
  '/admin/testing/competencia',
  '/admin/testing/piloto-automatico',
  '/admin/testing/camino-geo',
  '/admin/testing/cosecha',
])

const adminProxy = {
  target: backend,
  changeOrigin: true,
  bypass(req) {
    const pathOnly = (req.url || '').split('?')[0] || ''
    const normalized = pathOnly.length > 1 && pathOnly.endsWith('/') ? pathOnly.slice(0, -1) : pathOnly
    if ((req.method === 'GET' || req.method === 'HEAD') && ADMIN_SPA_PATHS.has(normalized)) {
      return '/index.html'
    }
    return undefined
  },
}

const apiProxy = {
  '/admin': adminProxy,
  '/auth': proxyToBackend,
  '/billing': proxyToBackend,
  '/api': proxyToBackend,
  '/setup': setupProxy,
  '/dashboard': dashboardProxy,
  '/competidores': competidoresProxy,
  '/mcp': proxyToBackend,
  '/.well-known': proxyToBackend,
  '/llms.txt': proxyToBackend,
}

// https://vite.dev/config/
export default defineConfig({
  root: frontendDir,
  envDir: frontendDir,
  plugins: [react(), tailwindcss()],
  test: {
    environment: 'node',
    testTimeout: 15000,
    include: ['src/**/*.{test,spec}.{js,jsx,ts,tsx}'],
    setupFiles: ['./src/test/setup.js'],
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{js,jsx,ts,tsx}'],
      exclude: [
        'src/**/*.{test,spec}.{js,jsx,ts,tsx}',
        'src/test/**',
        'src/**/*.d.ts',
      ],
      reporter: ['text', 'json-summary', 'html'],
      reportsDirectory: 'coverage',
      thresholds: {
        statements: 80,
        branches: 65,
        functions: 80,
        lines: 80,
        'src/utils/**': {
          statements: 80,
          branches: 65,
          functions: 80,
          lines: 80,
        },
        'src/webmcp/**': {
          statements: 80,
          branches: 65,
          functions: 80,
          lines: 80,
        },
      },
    },
  },
  server: {
    proxy: apiProxy,
  },
  preview: {
    proxy: apiProxy,
  },
})

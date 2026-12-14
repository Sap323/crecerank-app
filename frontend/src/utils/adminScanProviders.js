/** LLM disponibles para scans en plan Admin (mismo orden que backend). Copilot pausado; Bing AI Mode lo sustituye. */
export const ADMIN_SCAN_PROVIDER_IDS = [
  'chatgpt',
  'aioverview',
  'gemini',
  'perplexity',
  'aimode',
  'bingaimode',
  'claude',
]

export function isAdminPlanUser(user) {
  return user?.plan === 'admin'
}

/** Admin y equipo interno: filtro de LLMs en dashboard / prompts / fuentes. */
export function canFilterAnalysisProviders(user) {
  const plan = String(user?.plan || '').trim().toLowerCase()
  return plan === 'admin' || plan === 'equipo'
}

/** Selección inicial al crear marca. Después se cambia en Perfil, por marca. */
export function defaultAdminScanProviderSelection() {
  return ['chatgpt', 'aioverview', 'gemini']
}

export const DEFAULT_RUNS_PER_LLM = 2
export const MIN_RUNS_PER_LLM = 1
export const MAX_RUNS_PER_LLM = 5

export const RUNS_PER_LLM_OPTIONS = Array.from(
  { length: MAX_RUNS_PER_LLM - MIN_RUNS_PER_LLM + 1 },
  (_, i) => MIN_RUNS_PER_LLM + i,
)

export function normalizeRunsPerLlm(value) {
  const n = Number(value)
  if (!Number.isFinite(n)) return DEFAULT_RUNS_PER_LLM
  const i = Math.round(n)
  if (i < MIN_RUNS_PER_LLM) return MIN_RUNS_PER_LLM
  if (i > MAX_RUNS_PER_LLM) return MAX_RUNS_PER_LLM
  return i
}

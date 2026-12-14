/** Etiqueta de la barra mensual. "En curso" solo si el worker tiene el candado. */
export function harvestStatusKey(harvest) {
  if (!harvest) return 'idle'
  const pending = Number(harvest.tasks_pending || 0) + Number(harvest.tasks_submitted || 0)
  const total = Number(harvest.tasks_total || 0)
  if (harvest.live) return 'running'
  if (total > 0 && pending === 0) return 'idle'
  if (harvest.status === 'running') return 'paused'
  return harvest.status || 'idle'
}

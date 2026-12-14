const STORAGE_PREFIX = 'crece_append_pending_v1:'

function keyFor(scanId) {
  const sid = scanId && String(scanId).trim()
  return sid ? `${STORAGE_PREFIX}${sid}` : null
}

/**
 * Persiste prompts recién agregados (append) por scan para rehidratar la UI al volver a /prompts.
 */
export function readAppendPending(scanId) {
  const k = keyFor(scanId)
  if (!k || typeof sessionStorage === 'undefined') return []
  try {
    const raw = sessionStorage.getItem(k)
    if (!raw) return []
    const data = JSON.parse(raw)
    return Array.isArray(data?.items) ? data.items : []
  } catch {
    return []
  }
}

export function writeAppendPending(scanId, items) {
  const k = keyFor(scanId)
  if (!k || typeof sessionStorage === 'undefined') return
  const list = (items || []).filter((x) => x?.prompt_id)
  if (!list.length) {
    sessionStorage.removeItem(k)
    return
  }
  sessionStorage.setItem(k, JSON.stringify({ items: list }))
}

export function mergeAppendPending(scanId, newItems) {
  const cur = readAppendPending(scanId)
  const byId = new Map(cur.map((i) => [String(i.prompt_id), i]))
  for (const n of newItems || []) {
    if (n?.prompt_id) {
      byId.set(String(n.prompt_id), {
        prompt_id: n.prompt_id,
        prompt_text: n.prompt_text || '',
      })
    }
  }
  writeAppendPending(scanId, [...byId.values()])
}

const STORAGE_KEY = 'crece-prompt-set-v1'

function readMap() {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : {}
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

export function readStoredPromptSet(brandId) {
  if (!brandId) return 'primary'
  return readMap()[String(brandId)] === 'secondary' ? 'secondary' : 'primary'
}

export function writeStoredPromptSet(brandId, promptSet) {
  if (!brandId) return
  const map = readMap()
  map[String(brandId)] = promptSet === 'secondary' ? 'secondary' : 'primary'
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(map))
  } catch {
    /* sessionStorage lleno o bloqueado */
  }
}

/** Conserva prompt_set al reescribir scan_id en la URL. */
export function searchParamsKeepingPromptSet(current, { scanId } = {}) {
  const next = new URLSearchParams(current)
  if (scanId) next.set('scan_id', scanId)
  else next.delete('scan_id')
  next.delete('from_scan_id')
  return next
}

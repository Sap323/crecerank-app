/** Animación del título de pestaña cuando termina un análisis. */

const FRAMES = [
  '✅ Análisis terminado · CreceRank',
  '🔔 Análisis terminado · CreceRank',
  '✨ Análisis terminado · CreceRank',
]

const DEFAULT_TITLE = 'CreceRank | Aumenta la visibilidad IA de tu marca'

let savedTitle = null
let intervalId = null
let stopTimeoutId = null
let frameIndex = 0

function applyFrame() {
  document.title = FRAMES[frameIndex % FRAMES.length]
}

export function startScanCompleteTabTitle() {
  stopScanCompleteTabTitle({ restore: false })

  const current = (document.title || '').trim()
  if (current && !FRAMES.some((f) => f === current)) {
    savedTitle = current
  } else if (!savedTitle) {
    savedTitle = DEFAULT_TITLE
  }

  frameIndex = 0
  applyFrame()

  intervalId = window.setInterval(() => {
    frameIndex += 1
    applyFrame()
  }, 1100)

  stopTimeoutId = window.setTimeout(() => {
    stopScanCompleteTabTitle()
  }, 120_000)
}

export function stopScanCompleteTabTitle({ restore = true } = {}) {
  if (intervalId != null) {
    window.clearInterval(intervalId)
    intervalId = null
  }
  if (stopTimeoutId != null) {
    window.clearTimeout(stopTimeoutId)
    stopTimeoutId = null
  }
  if (restore) {
    document.title = savedTitle || DEFAULT_TITLE
    savedTitle = null
  }
}

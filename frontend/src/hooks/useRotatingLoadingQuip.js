import { useEffect, useState } from 'react'
import { LOADING_QUIPS } from '../data/loadingQuips.js'

function pickNextIndex(prev, len) {
  if (len <= 1) return 0
  let n = Math.floor(Math.random() * len)
  let guard = 0
  while (n === prev && guard < 12) {
    n = Math.floor(Math.random() * len)
    guard += 1
  }
  if (n === prev) return (prev + 1) % len
  return n
}

/**
 * Frase aleatoria inicial y cambio cada intervalMs (otra al azar, distinta a la anterior).
 */
export function useRotatingLoadingQuip(intervalMs = 3200) {
  const len = LOADING_QUIPS.length
  const [idx, setIdx] = useState(() => Math.floor(Math.random() * len))

  useEffect(() => {
    const id = setInterval(() => {
      setIdx((prev) => pickNextIndex(prev, len))
    }, intervalMs)
    return () => clearInterval(id)
  }, [intervalMs, len])

  return LOADING_QUIPS[idx] ?? ''
}

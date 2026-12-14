import { useEffect, useRef, useState } from 'react'
import { usePrefersReducedMotion } from './usePrefersReducedMotion.js'

/**
 * IntersectionObserver de una sola vez: pasa a true al entrar en viewport (o al instante si reduced motion).
 */
export function useInViewOnce({ rootMargin = '0px 0px -5% 0px', threshold = 0.1 } = {}) {
  const ref = useRef(null)
  const reduced = usePrefersReducedMotion()
  const [inView, setInView] = useState(reduced)

  useEffect(() => {
    if (reduced) {
      setInView(true)
      return
    }
    const el = ref.current
    if (!el) return
    const ob = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting) setInView(true)
        }
      },
      { root: null, rootMargin, threshold },
    )
    ob.observe(el)
    return () => ob.disconnect()
  }, [reduced, rootMargin, threshold])

  return [ref, inView, reduced]
}

/**
 * Tooltip absoluto sobre un punto en coords del viewBox del SVG.
 * En los extremos, evita translate(-50%) para que no se corte a la izquierda/derecha.
 */
export function svgPointTooltipStyle(cx, cy, w, h, offsetPx = 14) {
  const pctX = w > 0 ? (cx / w) * 100 : 50
  const pctY = h > 0 ? (cy / h) * 100 : 50
  let translateX = '-50%'
  if (pctX < 18) translateX = '0%'
  else if (pctX > 72) translateX = '-100%'
  return {
    left: `${pctX}%`,
    top: `${pctY}%`,
    transform: `translate(${translateX}, calc(-100% - ${offsetPx}px))`,
  }
}

import { useMemo, useState } from 'react'
import { useI18n } from '../i18n/I18nContext.jsx'

const PIE_CATEGORY_ORDER = ['own_brand', 'corporate', 'editorial', 'ugc', 'reference', 'other']

const PIE_SLICE_COLORS = {
  own_brand: '#2AFEB7',
  corporate: '#F47296',
  editorial: '#F59E42',
  ugc: '#B794F6',
  reference: '#5EC8F2',
  other: '#A8B0BA',
}

function categoryLabel(cat, t) {
  if (!cat) return '—'
  const key = `fuentes.category.${String(cat).toLowerCase()}`
  const tr = t(key)
  return tr !== key ? tr : cat
}

function categoryLabelShort(cat, t) {
  if (!cat) return '—'
  const key = `fuentes.categoryShort.${String(cat).toLowerCase()}`
  const tr = t(key)
  return tr !== key ? tr : categoryLabel(cat, t)
}

function categoryMeaning(cat, t) {
  const key = `fuentes.typeMeaning.${String(cat || 'other').toLowerCase()}`
  const tr = t(key)
  return tr !== key ? tr : '—'
}

function sliceGlowFilter(hex) {
  const c = (hex || '#a1a1aa').trim()
  return `drop-shadow(0 0 1px ${c}) drop-shadow(0 0 5px ${c}cc) drop-shadow(0 0 9px ${c}66)`
}

/**
 * Donut de tipos de fuente (misma visual que Fuentes).
 * @param {{ categoryCounts?: Record<string, number> }} props
 */
export default function SourcesCategoryDonut({ categoryCounts = {} }) {
  const { t } = useI18n()
  const [hoverCat, setHoverCat] = useState(null)
  const [tilt, setTilt] = useState({ rx: 0, ry: 0 })

  const { counts, total } = useMemo(() => {
    const c = {}
    let n = 0
    for (const cat of PIE_CATEGORY_ORDER) {
      const v = Number(categoryCounts[cat]) || 0
      if (v > 0) {
        c[cat] = v
        n += v
      }
    }
    for (const [cat, raw] of Object.entries(categoryCounts || {})) {
      const key = String(cat || 'other').toLowerCase()
      if (PIE_CATEGORY_ORDER.includes(key) || c[key]) continue
      const v = Number(raw) || 0
      if (v > 0) {
        c[key] = v
        n += v
      }
    }
    return { counts: c, total: n }
  }, [categoryCounts])

  if (total <= 0) {
    return <p className="text-sm text-crece-muted">Sin datos de tipos de fuente.</p>
  }

  const legend = PIE_CATEGORY_ORDER.map((cat) => {
    const num = counts[cat] || 0
    const p = total > 0 ? (num / total) * 100 : 0
    return { cat, n: num, p }
  })
    .filter((x) => x.n > 0)
    .sort((a, b) => b.p - a.p)

  const ringSelection = hoverCat && legend.some((x) => x.cat === hoverCat) ? hoverCat : legend[0].cat
  const selected = legend.find((x) => x.cat === ringSelection) || legend[0]
  const focusCat = hoverCat ?? ringSelection

  const size = 200
  const viewPad = 32
  const vb = size + 2 * viewPad
  const cx = size / 2
  const cy = size / 2
  const r = 64
  const sliceStroke = 24
  const innerHoleR = r - sliceStroke / 2 - 0.5
  const c = 2 * Math.PI * r
  let startPct = 0
  const slices = legend.map(({ cat, p }) => {
    const out = { cat, p, startPct, lenPct: p }
    startPct += p
    return out
  })

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-3 md:gap-6">
      <div className="flex items-center justify-center overflow-visible p-2">
        <div
          className="relative group [perspective:900px] overflow-visible"
          style={{ width: size, height: size }}
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect()
            const dx = (e.clientX - (rect.left + rect.width / 2)) / (rect.width / 2)
            const dy = (e.clientY - (rect.top + rect.height / 2)) / (rect.height / 2)
            setTilt({ rx: Math.max(-6, Math.min(6, -dy * 5)), ry: Math.max(-6, Math.min(6, dx * 5)) })
          }}
          onMouseLeave={() => {
            setTilt({ rx: 0, ry: 0 })
            setHoverCat(null)
          }}
        >
          <svg
            width={size}
            height={size}
            viewBox={`-${viewPad} -${viewPad} ${vb} ${vb}`}
            overflow="visible"
            role="img"
            aria-label={t('fuentes.typePieAria', { total })}
            className="drop-shadow-sm transition-transform duration-300 ease-out group-hover:scale-[1.02]"
            style={{ transform: `rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg)` }}
          >
            <circle
              cx={cx}
              cy={cy}
              r={r}
              fill="none"
              className="stroke-black/[0.08] dark:stroke-white/15"
              strokeWidth={sliceStroke}
            />
            {slices.map((s) => {
              const dash = (s.lenPct / 100) * c
              const offset = -((s.startPct / 100) * c)
              const sliceColor = PIE_SLICE_COLORS[s.cat] || PIE_SLICE_COLORS.other
              const glow = s.cat === focusCat
              return (
                <circle
                  key={s.cat}
                  cx={cx}
                  cy={cy}
                  r={r}
                  fill="none"
                  stroke={sliceColor}
                  strokeWidth={sliceStroke}
                  strokeDasharray={`${dash} ${c}`}
                  strokeDashoffset={offset}
                  strokeLinecap="butt"
                  transform={`rotate(-90 ${cx} ${cy})`}
                  onMouseEnter={() => setHoverCat(s.cat)}
                  style={{ filter: glow ? sliceGlowFilter(sliceColor) : undefined }}
                  className={`transition-opacity duration-300 ${selected.cat === s.cat ? 'opacity-100' : 'opacity-50 hover:opacity-85'}`}
                />
              )
            })}
            <circle cx={cx} cy={cy} r={innerHoleR} fill="white" className="dark:fill-zinc-900" />
          </svg>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center px-2">
            <span className="text-[10px] uppercase tracking-wide text-crece-muted">
              {categoryLabelShort(selected.cat, t)}
            </span>
            <span className="text-lg font-bold tabular-nums text-crece-ink dark:text-zinc-100">
              {Math.round(selected.p)}%
            </span>
          </div>
        </div>
      </div>
      <div className="rounded-xl border border-gray-200/80 dark:border-white/10 bg-gray-50/40 dark:bg-zinc-800/30 p-3">
        <h4 className="text-xs font-semibold text-crece-ink dark:text-zinc-100 mb-2">{t('fuentes.typeShareTitle')}</h4>
        <ul className="space-y-1 text-sm">
          {legend.map(({ cat, p, n }) => (
            <li
              key={cat}
              className="flex items-center justify-between gap-2"
              onMouseEnter={() => setHoverCat(cat)}
              onMouseLeave={() => setHoverCat(null)}
            >
              <span className="flex items-center gap-2 min-w-0">
                <span
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ backgroundColor: PIE_SLICE_COLORS[cat] || PIE_SLICE_COLORS.other }}
                />
                <span className="truncate text-crece-ink dark:text-zinc-100">{categoryLabel(cat, t)}</span>
              </span>
              <span className="tabular-nums text-crece-muted shrink-0">
                {Math.round(p)}% <span className="text-[10px]">({n})</span>
              </span>
            </li>
          ))}
        </ul>
      </div>
      <div className="rounded-xl border border-gray-200/80 dark:border-white/10 bg-gray-50/60 dark:bg-zinc-800/40 p-3 text-xs leading-relaxed">
        <h4 className="font-semibold text-crece-ink dark:text-zinc-100 mb-2">{t('fuentes.typeLegendTitle')}</h4>
        <ul className="space-y-1.5">
          {PIE_CATEGORY_ORDER.filter((cat) => counts[cat]).map((cat) => (
            <li key={cat}>
              <span className="font-semibold text-crece-ink dark:text-zinc-200">{categoryLabel(cat, t)}: </span>
              <span className="text-crece-muted">{categoryMeaning(cat, t)}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

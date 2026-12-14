import { GeoTooltip, GeoTooltipTitle } from './GeoTooltip.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'

function formatDrCell(v) {
  if (v == null || Number.isNaN(Number(v))) return '—'
  const x = Number(v)
  return x % 1 === 0 ? String(Math.round(x)) : x.toFixed(1)
}

function CompetitorFavicon({ domain, name, compact = false }) {
  const initial = (name && name[0]) || '?'
  const size = compact ? 20 : 24
  const box = compact ? 'h-5 w-5' : 'h-6 w-6'
  return (
    <span className={`inline-flex ${box} shrink-0 items-center justify-center overflow-hidden`}>
      <FaviconWithFallbacks
        hostOrUrl={domain}
        size={size}
        className={`inline-flex ${box} items-center justify-center overflow-hidden`}
        imgClassName={`${box} object-contain`}
        fallback={<span className="text-[10px] font-bold text-crece-muted">{initial}</span>}
      />
    </span>
  )
}

const HEAD_CLASS =
  'font-medium text-crece-muted dark:text-zinc-400 text-[11px] uppercase tracking-normal'
const THEAD_ROW = 'border-b border-zinc-200/75 dark:border-white/10 bg-zinc-50/85 dark:bg-zinc-900/90'
const TBODY_ROW_BORDER = 'border-b border-zinc-200/75 dark:border-white/10'
const SORT_BTN =
  'inline-flex items-center gap-0.5 uppercase text-[11px] font-medium tracking-normal text-crece-muted dark:text-zinc-400 hover:text-crece-ink dark:hover:text-zinc-200'

/**
 * @param {object} props
 * @param {Array} props.rows — de buildCompetitorRows
 * @param {'visibility'} props.sortBy
 * @param {boolean} props.sortDesc
 * @param {(key: string) => void} props.onToggleSort
 * @param {string} props.brandDisplayName — para tooltips
 * @param {boolean} [props.compact] — dashboard: filas más densas y métricas agrupadas a la derecha
 * @param {number} [props.previewRowCount] — rellena con filas vacías hasta N (alinear con Fuentes en dashboard)
 */
export default function CompetitorsTable({
  rows,
  sortBy,
  sortDesc,
  onToggleSort,
  brandDisplayName,
  relaxed,
  compact = false,
  previewRowCount,
}) {
  const { t } = useI18n()
  const yourBrand = t('dashboard.yourBrand')
  const ownName = brandDisplayName || yourBrand
  const fillPreviewHeight = Boolean(compact && previewRowCount != null)
  const py = fillPreviewHeight ? '' : compact ? 'py-2' : relaxed ? 'py-4' : 'py-3'
  const metricsHead = compact
    ? 'text-right px-1.5 whitespace-nowrap'
    : 'text-right px-3 sm:px-4 whitespace-nowrap'
  const metricsCell = compact
    ? 'text-right px-1.5 tabular-nums whitespace-nowrap'
    : 'text-right px-3 sm:px-4 tabular-nums whitespace-nowrap'
  const compactColVisibility = 'w-[5.5rem]'
  const compactColDr = 'w-[2.5rem]'
  const compactColAvgPos = 'w-[3.25rem]'
  const pageColDr = 'w-[4.5rem] min-w-[4.5rem]'
  const pageColVisibility = 'w-[8.75rem] min-w-[8.75rem]'
  const pageColAvgPos = 'w-[7rem] min-w-[7rem]'
  const tableClass = fillPreviewHeight
    ? 'dashboard-preview-table-fill w-full min-w-0 text-sm table-fixed'
    : compact
      ? 'w-full min-w-0 text-sm table-fixed'
      : 'w-full min-w-[640px] text-sm table-fixed'
  const previewRows =
    previewRowCount != null ? rows.slice(0, previewRowCount) : rows
  const padRowCount =
    previewRowCount != null ? Math.max(0, previewRowCount - previewRows.length) : 0

  const sortIcon = (
    <span className="text-crece-muted/70">
      {sortBy === 'visibility' ? (sortDesc ? '↓' : '↑') : '↕'}
    </span>
  )

  const visibilityHeader = (
    <button
      type="button"
      onClick={() => onToggleSort('visibility')}
      className={`${SORT_BTN} ${compact ? 'w-full justify-end' : ''}`}
    >
      {t('competidores.table.visibility')}
      {sortIcon}
    </button>
  )

  const brandCellClass = `min-w-0 ${compact ? 'pl-1.5 pr-1' : 'pl-2 pr-2'} align-middle`

  const padCells = (
    <>
      <td className={`${py} pl-1.5 pr-1`} aria-hidden />
      <td className={`${py} ${brandCellClass}`} aria-hidden />
      <td className={`${py} ${metricsCell} ${compact ? compactColVisibility : pageColVisibility}`} aria-hidden />
      <td className={`${py} ${metricsCell} ${compact ? compactColDr : pageColDr}`} aria-hidden />
      <td className={`${py} ${metricsCell} ${compact ? compactColAvgPos : pageColAvgPos}`} aria-hidden />
    </>
  )

  return (
    <div
      className={`min-h-0 flex-1 flex flex-col pb-0 ${
        compact ? 'overflow-x-hidden' : 'overflow-x-auto -mx-1 px-1'
      } ${fillPreviewHeight ? 'h-full' : ''}`}
    >
      <table className={tableClass}>
        <colgroup>
          <col className={compact ? 'w-8' : 'w-10'} />
          <col />
          {compact ? (
            <>
              <col className="w-[5.5rem]" />
              <col className="w-[2.5rem]" />
              <col className="w-[3.25rem]" />
            </>
          ) : (
            <>
              <col className="w-[4.5rem]" />
              <col className="w-[8.75rem]" />
              <col className="w-[7rem]" />
            </>
          )}
        </colgroup>
        <thead>
          <tr className={THEAD_ROW}>
            <th className={`text-left ${py} pl-1.5 pr-1 ${HEAD_CLASS} ${compact ? 'w-8' : 'w-10'}`}>#</th>
            <th className={`text-left ${py} pl-1.5 pr-1 ${HEAD_CLASS}`}>
              {t('competidores.table.brand')}
            </th>
            {compact ? (
              <>
                <th className={`${metricsHead} ${compactColVisibility} ${py} ${HEAD_CLASS}`}>
                  {visibilityHeader}
                </th>
                <th className={`${metricsHead} ${compactColDr} ${py} ${HEAD_CLASS}`}>
                  DR
                </th>
              </>
            ) : (
              <>
                <th className={`${metricsHead} ${pageColDr} ${py} ${HEAD_CLASS}`}>
                  <div className="flex justify-end">
                    <span className="inline-flex items-center gap-0.5">
                      DR
                      <GeoTooltip label={t('competidores.table.drHelp')}>
                        <GeoTooltipTitle>{t('competidores.table.drTitle')}</GeoTooltipTitle>
                        <p>{t('competidores.table.drP1')}</p>
                        <p>{t('competidores.table.drP2')}</p>
                      </GeoTooltip>
                    </span>
                  </div>
                </th>
                <th className={`${metricsHead} ${pageColVisibility} ${py} ${HEAD_CLASS}`}>
                  <div className="flex justify-end items-center gap-0.5">
                    {visibilityHeader}
                    <GeoTooltip label={t('competidores.table.visibilityHelp')}>
                      <GeoTooltipTitle>{t('competidores.table.visibilityTitle')}</GeoTooltipTitle>
                      <p>{t('competidores.table.visibilityP1')}</p>
                      <p>{t('competidores.table.visibilityP2', { brand: ownName })}</p>
                    </GeoTooltip>
                  </div>
                </th>
              </>
            )}
            <th
              className={`${metricsHead} ${compact ? compactColAvgPos : pageColAvgPos} ${py} ${HEAD_CLASS}`}
            >
              {compact ? (
                t('competidores.table.avgPosShort')
              ) : (
                <div className="flex justify-end">
                  <span className="inline-flex items-center gap-0.5">
                    {t('competidores.table.avgPos')}
                    <GeoTooltip label={t('competidores.table.avgPosHelp')}>
                      <GeoTooltipTitle>{t('competidores.table.avgPosTitle')}</GeoTooltipTitle>
                      <p>{t('competidores.table.avgPosP1')}</p>
                    </GeoTooltip>
                  </span>
                </div>
              )}
            </th>
          </tr>
        </thead>
        <tbody className="[&>tr:last-child]:border-b-0">
          {previewRows.map((r) => {
            const isOwnBrand =
              r.is_own_brand ||
              r.name === 'Tu marca' ||
              (brandDisplayName && r.name === brandDisplayName)
            return (
              <tr
                key={r.key}
                className={`${TBODY_ROW_BORDER} transition-colors ${
                  isOwnBrand
                    ? 'bg-crece-mint-soft/70 hover:bg-crece-mint-soft ring-1 ring-inset ring-crece-mint/25 dark:bg-emerald-950/50 dark:hover:bg-emerald-950/65 dark:ring-emerald-500/35'
                    : 'hover:bg-zinc-50/70 dark:hover:bg-zinc-800/60'
                }`}
              >
                <td className={`${py} pl-1.5 pr-1 text-crece-muted dark:text-zinc-400 tabular-nums align-middle`}>
                  {r.rank}
                </td>
                <td className={brandCellClass}>
                  <div className="flex items-center gap-2 min-w-0">
                    <CompetitorFavicon domain={r.domain} name={r.name} compact={compact} />
                    <span className="min-w-0 flex-1 truncate font-semibold text-crece-ink dark:text-zinc-100 leading-snug">
                      {r.name}
                    </span>
                  </div>
                </td>
                {compact ? (
                  <>
                    <td
                      className={`${py} ${metricsCell} ${compactColVisibility} font-semibold text-crece-ink dark:text-zinc-100`}
                    >
                      {r.visibility_pct != null ? `${r.visibility_pct}%` : '—'}
                    </td>
                    <td
                      className={`${py} ${metricsCell} ${compactColDr} font-semibold text-crece-ink dark:text-zinc-100`}
                    >
                      {formatDrCell(r.domain_rating)}
                    </td>
                  </>
                ) : (
                  <>
                    <td
                      className={`${py} ${metricsCell} ${pageColDr} font-semibold text-crece-ink dark:text-zinc-100`}
                    >
                      {formatDrCell(r.domain_rating)}
                    </td>
                    <td
                      className={`${py} ${metricsCell} ${pageColVisibility} font-semibold text-crece-ink dark:text-zinc-100`}
                    >
                      {r.visibility_pct != null ? `${r.visibility_pct}%` : '—'}
                    </td>
                  </>
                )}
                <td
                  className={`${py} ${metricsCell} ${compact ? compactColAvgPos : pageColAvgPos} font-semibold text-crece-muted dark:text-zinc-400`}
                >
                  {r.avg_position != null ? `#${r.avg_position}` : '—'}
                </td>
              </tr>
            )
          })}
          {Array.from({ length: padRowCount }, (_, i) => (
            <tr
              key={`preview-pad-${i}`}
              className={`${TBODY_ROW_BORDER} pointer-events-none`}
              aria-hidden
            >
              {padCells}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

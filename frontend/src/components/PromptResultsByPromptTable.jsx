import { useState } from 'react'
import { Link } from 'react-router-dom'
import { providerLabels } from '../api'
import ArrowLink from './ArrowLink.jsx'
import { GeoTooltip, GeoTooltipTitle } from './GeoTooltip.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

function formatScanStartedAt(iso, localeTag) {
  if (!iso) return ''
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return ''
    return d.toLocaleString(localeTag, {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return ''
  }
}

function LoadingScoreCell() {
  return (
    <span
      className="inline-flex min-w-[2.85rem] h-7 items-center justify-center rounded-full bg-gray-200/90 dark:bg-zinc-600/70 animate-pulse"
      aria-hidden
    />
  )
}

function VisibilityChangeCell({ label, pct }) {
  if (label == null || label === '') {
    return <span className="text-crece-muted">—</span>
  }
  const n = Number(pct)
  const up = !Number.isNaN(n) && n > 0
  const down = !Number.isNaN(n) && n < 0
  const cls = up
    ? 'text-emerald-700 dark:text-emerald-300'
    : down
      ? 'text-red-700 dark:text-red-300'
      : 'text-crece-muted'
  return <span className={`font-semibold tabular-nums ${cls}`}>{label}</span>
}

function ScorePill({ count, total }) {
  const full = count === total
  const some = count > 0 && !full
  const cls = full
    ? 'bg-crece-mint-soft text-crece-ink border-crece-mint/50 dark:bg-emerald-950/50 dark:text-emerald-100 dark:border-emerald-500/30'
    : some
      ? 'bg-amber-50 text-amber-900 border-amber-200 dark:bg-amber-950/45 dark:text-amber-100 dark:border-amber-500/35'
      : 'bg-red-50 text-red-800 border-red-200 dark:bg-red-950/50 dark:text-red-200 dark:border-red-500/35'
  return (
    <span
      className={`inline-flex min-w-[2.85rem] justify-center rounded-full border px-2.5 py-1 text-xs font-semibold tabular-nums ${cls}`}
    >
      {count}/{total}
    </span>
  )
}

const thBase =
  'py-4 sm:py-[1.125rem] align-middle font-medium text-crece-muted dark:text-zinc-400 text-[11px] uppercase tracking-normal leading-snug'
const tdBase =
  'py-4 sm:py-[1.125rem] align-middle border-b border-zinc-200/75 dark:border-white/10'

function providerColumnLabel(p, t) {
  const key = `prompts.providerLabels.${p}`
  const tr = t(key)
  if (tr !== key) return tr
  return providerLabels[p] || p
}

/**
 * Tabla «Resultados por prompt» (misma estructura en Dashboard y en /prompts).
 * `scanId`: incluido en el link al detalle del prompt cuando existe.
 * `scanStartedAt`: ISO del análisis (línea «Último análisis» si `showLastScanLine`).
 */
export function PromptResultsByPromptTable({
  results_by_prompt,
  providers,
  scanId,
  scanStartedAt,
  showLastScanLine = true,
  selectionEnabled = false,
  selectedPromptIds = [],
  onTogglePromptSelected,
  onToggleSelectAll,
  runsPerLlm = 2,
  showVisibilityChange = false,
  defaultVisibilitySortDesc = null,
  scanLive = false,
}) {
  const { t, localeTag } = useI18n()
  const [visibilitySortDesc, setVisibilitySortDesc] = useState(defaultVisibilitySortDesc)
  const dateLabel = showLastScanLine ? formatScanStartedAt(scanStartedAt, localeTag) : ''
  const prov = Array.isArray(providers) ? providers : []
  const displayRows = [...(results_by_prompt || [])]
  if (visibilitySortDesc != null) {
    displayRows.sort((a, b) => {
      const aValue = a?.visibility_pct == null ? -1 : Number(a.visibility_pct)
      const bValue = b?.visibility_pct == null ? -1 : Number(b.visibility_pct)
      if (aValue !== bValue) return visibilitySortDesc ? bValue - aValue : aValue - bValue
      return String(a?.prompt_text || '').localeCompare(String(b?.prompt_text || ''))
    })
  }
  const rowIds = displayRows
    .filter((r) => !r?._appending && !r?.deleted)
    .map((r) => (r?.prompt_id != null ? String(r.prompt_id).trim() : ''))
    .filter(Boolean)
  const allSelectableSelected =
    selectionEnabled &&
    rowIds.length > 0 &&
    rowIds.every((id) => selectedPromptIds.includes(id))

  const fixedColsMinPx = selectionEnabled ? 680 : 640
  const providerColMinPx = 92
  const tableMinWidthPx = fixedColsMinPx + prov.length * providerColMinPx

  return (
    <div className="overflow-x-auto overscroll-x-contain">
      {dateLabel ? (
        <p className="text-sm text-crece-muted px-6 sm:px-10 pt-4 pb-4 border-b border-gray-200/80 dark:border-zinc-700/70 bg-slate-50/40 dark:bg-zinc-800/25">
          <span className="font-medium text-crece-ink dark:text-zinc-200">{t('prompts.table.lastScan')} </span>
          <time dateTime={scanStartedAt}>{dateLabel}</time>
        </p>
      ) : null}
      <table
        className="w-full text-sm border-collapse table-fixed"
        style={{ minWidth: `${tableMinWidthPx}px` }}
      >
        <colgroup>
          {selectionEnabled ? <col className="w-10 sm:w-11" /> : null}
          <col className="w-11 sm:w-12" />
          <col className="min-w-0" />
          <col className="w-[6.5rem] sm:w-32" />
          {prov.map((p) => (
            <col key={p} className="w-[5.5rem] sm:w-[7.25rem]" />
          ))}
          <col className="w-[4.5rem] sm:w-24" />
          <col className="w-[9rem] sm:w-40" />
        </colgroup>
        <thead>
          <tr className="border-b border-zinc-200/75 dark:border-white/10 bg-zinc-50/85 dark:bg-zinc-900/90">
            {selectionEnabled ? (
              <th scope="col" className={`${thBase} px-2 sm:px-3 text-center`}>
                <input
                  type="checkbox"
                  className="h-4 w-4 rounded border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-zinc-500"
                  checked={allSelectableSelected}
                  onChange={() => onToggleSelectAll?.(rowIds, !allSelectableSelected)}
                  aria-label={t('prompts.table.selectAllAria')}
                />
              </th>
            ) : null}
            <th scope="col" className={`${thBase} px-3 sm:px-4 text-center tabular-nums`}>
              #
            </th>
            <th scope="col" className={`${thBase} pl-2 pr-4 sm:px-5 text-left`}>
              {t('prompts.table.prompt')}
            </th>
            <th
              scope="col"
              aria-sort={
                visibilitySortDesc == null ? 'none' : visibilitySortDesc ? 'descending' : 'ascending'
              }
              className={`${thBase} px-3 sm:px-4 text-center whitespace-nowrap`}
            >
              <span className="inline-flex items-center justify-center gap-1 mx-auto">
                <GeoTooltip
                  label={t('prompts.table.visibilityHelp')}
                  triggerContent={t('prompts.table.visibility').toLocaleUpperCase(localeTag)}
                  buttonClassName="text-[11px] font-medium uppercase tracking-normal text-crece-muted dark:text-zinc-400"
                >
                  <GeoTooltipTitle>{t('prompts.table.visibilityTooltipTitle')}</GeoTooltipTitle>
                  <p>{t('prompts.table.visibilityTooltipP1')}</p>
                  <p>{t('prompts.table.visibilityTooltipP2')}</p>
                </GeoTooltip>
                <button
                  type="button"
                  onClick={() => setVisibilitySortDesc((current) => (current == null ? true : !current))}
                  className="inline-flex items-center justify-center rounded-md px-1 py-0.5 hover:bg-black/5 hover:text-crece-ink dark:hover:bg-white/10 dark:hover:text-zinc-100"
                  title={t('prompts.table.visibilitySortTitle')}
                  aria-label={t('prompts.table.visibilitySortTitle')}
                >
                  <span aria-hidden>{visibilitySortDesc == null ? '↕' : visibilitySortDesc ? '↓' : '↑'}</span>
                </button>
              </span>
            </th>
            {prov.map((p) => (
              <th
                key={p}
                scope="col"
                className={`${thBase} px-2 sm:px-3 text-center whitespace-nowrap`}
              >
                <div className="flex justify-center">
                  <span>{providerColumnLabel(p, t)}</span>
                </div>
              </th>
            ))}
            <th scope="col" className={`${thBase} px-3 sm:px-4 whitespace-nowrap`}>
              <div className="flex justify-center">
                {showVisibilityChange ? (
                  <span className="inline-flex items-center justify-center gap-1.5 mx-auto">
                    <GeoTooltip
                      label={t('prompts.table.changeHelp')}
                      triggerContent={t('prompts.table.change')}
                      buttonClassName="text-[11px] font-medium uppercase tracking-normal text-crece-muted dark:text-zinc-400"
                    >
                      <GeoTooltipTitle>{t('prompts.table.changeTooltipTitle')}</GeoTooltipTitle>
                      <p>{t('prompts.table.changeTooltipP1')}</p>
                    </GeoTooltip>
                  </span>
                ) : (
                  <span>{t('prompts.table.position')}</span>
                )}
              </div>
            </th>
            <th
              scope="col"
              className={`${thBase} px-3 sm:px-5 whitespace-nowrap`}
            >
              <div className="flex justify-center">
                <span>{t('prompts.table.viewAnalysis')}</span>
              </div>
            </th>
          </tr>
        </thead>
        <tbody>
          {displayRows.map((row, i) => {
            const pid = row.prompt_id
            const pidStr = pid != null && String(pid).trim() ? String(pid).trim() : ''
            const appending = Boolean(row._appending)
            const isDeleted = Boolean(row.deleted)
            const notInScan = Boolean(row.notInScan)
            const detailPath =
              pid != null && String(pid).trim()
                ? `/prompts/p/${encodeURIComponent(String(pid).trim())}${
                    scanId ? `?scan_id=${encodeURIComponent(scanId)}` : ''
                  }`
                : '#'
            return (
              <tr
                key={row.prompt_id ?? i}
                aria-busy={appending || undefined}
                aria-label={appending ? t('prompts.table.rowAppendingAria') : undefined}
                className={`hover:bg-zinc-50/70 dark:hover:bg-zinc-800/60 transition-colors ${appending ? 'animate-pulse' : ''}`}
              >
                {selectionEnabled && pidStr && !appending && !isDeleted ? (
                  <td className={`${tdBase} px-2 sm:px-3 text-center`}>
                    <input
                      type="checkbox"
                      className="h-4 w-4 rounded border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-zinc-500"
                      checked={selectedPromptIds.includes(pidStr)}
                      onChange={() => onTogglePromptSelected?.(pidStr)}
                      aria-label={t('prompts.table.selectRowAria')}
                    />
                  </td>
                ) : selectionEnabled ? (
                  <td className={`${tdBase} px-2 sm:px-3`} />
                ) : null}
                <td className={`${tdBase} px-3 sm:px-4 text-center text-crece-muted tabular-nums text-xs sm:text-sm`}>
                  {i + 1}
                </td>
                <td className={`${tdBase} pl-2 pr-4 sm:px-5 min-w-0`}>
                  {appending || notInScan ? (
                    <span
                      className="block text-left font-medium text-crece-ink/80 dark:text-zinc-200 line-clamp-2 break-words"
                      title={row.prompt_text}
                    >
                      {row.prompt_text}
                    </span>
                  ) : (
                    <Link
                      to={detailPath}
                      className="block text-left text-sm font-medium text-crece-ink/90 dark:text-zinc-300 hover:text-emerald-800 dark:hover:text-crece-mint-hover underline-offset-2 hover:underline line-clamp-2 break-words"
                      title={row.prompt_text}
                    >
                      {row.prompt_text}
                    </Link>
                  )}
                  {isDeleted ? (
                    <span className="mt-1 inline-flex items-center rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
                      {t('prompts.table.deletedBadge')}
                    </span>
                  ) : null}
                  {!isDeleted && row.corpus_periodo_label ? (
                    <span className="mt-1 inline-flex items-center rounded-full border border-black/10 bg-white px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-crece-muted dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-300">
                      {t('prompts.table.corpusBadge', { periodo: row.corpus_periodo_label })}
                    </span>
                  ) : null}
                </td>
                <td className={`${tdBase} px-2 sm:px-3 text-center whitespace-nowrap`}>
                  {notInScan ? (
                    <span className="text-sm font-semibold text-crece-muted">—</span>
                  ) : appending || (scanLive && row.visibility_pending) ? (
                    <span className="inline-block min-w-[2.75rem] rounded bg-gray-200/90 dark:bg-zinc-600/70 h-5 align-middle animate-pulse" />
                  ) : row.visibility_pct != null ? (
                    <span
                      className="inline-flex min-w-[2.75rem] items-center justify-center text-[15px] sm:text-base font-bold tabular-nums text-crece-ink dark:text-zinc-100"
                      title={t('prompts.table.visibility')}
                    >
                      {row.visibility_pct}%
                    </span>
                  ) : (
                    <span className="text-sm font-semibold text-crece-muted">—</span>
                  )}
                </td>
                {prov.map((p) => {
                  const cell = row.cells?.[p]
                  const pending = Boolean(scanLive && (cell?.pending || appending || row.visibility_pending))
                  const count = cell?.mentioned_count ?? 0
                  const total = cell?.total ?? runsPerLlm
                  return (
                    <td key={p} className={`${tdBase} px-2 sm:px-3`}>
                      <div className="flex flex-col items-center justify-center gap-1">
                        {notInScan ? (
                          <span className="text-sm font-semibold text-crece-muted">—</span>
                        ) : pending && !cell?.total ? (
                          <>
                            <LoadingScoreCell />
                            <span className="text-[10px] font-semibold text-crece-muted">{t('dashboard.sectionLoading')}</span>
                          </>
                        ) : appending ? (
                          <LoadingScoreCell />
                        ) : (
                          <ScorePill count={count} total={total} />
                        )}
                      </div>
                    </td>
                  )
                })}
                <td className={`${tdBase} px-3 sm:px-4 text-center text-sm whitespace-nowrap`}>
                  {appending || notInScan ? (
                    '—'
                  ) : showVisibilityChange ? (
                    <VisibilityChangeCell
                      label={row.visibility_change_label}
                      pct={row.visibility_change_pct}
                    />
                  ) : (
                    <span className="text-crece-ink dark:text-zinc-100 tabular-nums">
                      {prov.map((p) => row.cells?.[p]?.position).find(Boolean) || '—'}
                    </span>
                  )}
                </td>
                <td className={`${tdBase} px-3 sm:px-5`}>
                  <div className="flex justify-center">
                    {appending ? (
                      <span className="inline-flex items-center justify-center rounded-xl border border-gray-200/80 bg-gray-50 px-3.5 sm:px-4 py-2 text-xs font-semibold text-crece-muted dark:border-zinc-600 dark:bg-zinc-800/50 dark:text-zinc-400 whitespace-nowrap">
                        {t('prompts.table.appendingShort')}
                      </span>
                    ) : notInScan ? (
                      <span className="text-xs font-medium text-crece-muted">{t('prompts.notInThisScan')}</span>
                    ) : (
                      <ArrowLink to={detailPath} className="text-xs">
                        {t('prompts.table.viewAnalysis')}
                      </ArrowLink>
                    )}
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

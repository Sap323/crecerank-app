import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

const ACTION_BUTTON_CLASS =
  'inline-flex items-center rounded-lg border border-gray-200/90 bg-white px-3 py-1.5 text-sm font-medium text-crece-ink shadow-sm transition-colors hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800/80'

export function PromptSummaryActions({ onOpenSummary, onDownloadCsv, canDownload }) {
  const { t } = useI18n()
  return (
    <div className="flex shrink-0 flex-nowrap items-center gap-2">
      <button type="button" onClick={onOpenSummary} className={ACTION_BUTTON_CLASS}>
        {t('dashboard.promptSummary.button')}
      </button>
      <button
        type="button"
        onClick={onDownloadCsv}
        disabled={!canDownload}
        className={ACTION_BUTTON_CLASS}
      >
        {t('dashboard.promptSummary.downloadCsv')}
      </button>
    </div>
  )
}

function formatAveragePosition(value, localeTag) {
  const number = Number(value)
  if (value == null || Number.isNaN(number)) return '—'
  return `#${number.toLocaleString(localeTag, { maximumFractionDigits: 1 })}`
}

function promptHasBrandMention(row) {
  return Object.values(row?.cells || {}).some((cell) => Number(cell?.mentioned_count) > 0)
}

export default function DashboardPromptSummaryModal({
  open,
  onClose,
  rows,
  scanId,
  brandUrl,
  brandName,
}) {
  const { t, localeTag } = useI18n()
  const [visibilitySortDesc, setVisibilitySortDesc] = useState(true)

  useEffect(() => {
    if (!open) return undefined
    const onKey = (event) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = previousOverflow
    }
  }, [open, onClose])

  if (!open) return null

  const displayRows = (rows || [])
    .filter((row) => !row?.deleted && !row?._appending)
    .sort((a, b) => {
      const aVisibility = Number(a?.visibility_pct) || 0
      const bVisibility = Number(b?.visibility_pct) || 0
      const visibilityDifference = visibilitySortDesc
        ? bVisibility - aVisibility
        : aVisibility - bVisibility
      if (visibilityDifference) return visibilityDifference
      return String(a?.prompt_text || '').localeCompare(String(b?.prompt_text || ''))
    })

  return createPortal(
    <div
      className="fixed inset-0 z-[200] flex min-h-[100dvh] items-start justify-center overflow-y-auto bg-black/50 p-4 backdrop-blur-[2px]"
      role="presentation"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="prompt-summary-title"
        className="my-4 w-full max-w-6xl overflow-hidden rounded-2xl border border-black/10 bg-white shadow-2xl dark:border-white/12 dark:bg-zinc-900 sm:my-8"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-4 border-b border-black/6 px-5 py-4 dark:border-white/10">
          <div>
            <h2 id="prompt-summary-title" className="text-lg font-semibold text-crece-ink dark:text-zinc-100">
              {t('dashboard.promptSummary.title')}
            </h2>
            <p className="mt-1 text-xs text-crece-muted dark:text-zinc-400">
              {t('dashboard.promptSummary.subtitle')}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('dashboard.promptSummary.close')}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-crece-muted hover:bg-black/5 hover:text-crece-ink dark:hover:bg-white/10 dark:hover:text-zinc-100"
          >
            ✕
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] border-collapse text-sm">
            <thead className="bg-zinc-50/95 dark:bg-zinc-900/95">
              <tr className="border-b border-zinc-200/80 dark:border-white/10">
                <th className="px-5 py-3 text-left text-[11px] font-semibold uppercase text-crece-muted">
                  {t('dashboard.promptSummary.prompt')}
                </th>
                <th
                  aria-sort={visibilitySortDesc ? 'descending' : 'ascending'}
                  className="w-32 px-4 py-3 text-center text-[11px] font-semibold uppercase text-crece-muted"
                >
                  <button
                    type="button"
                    onClick={() => setVisibilitySortDesc((current) => !current)}
                    title={t('dashboard.promptSummary.visibilitySortTitle')}
                    className="inline-flex items-center justify-center gap-1 rounded-md px-1 py-0.5 hover:bg-black/5 hover:text-crece-ink dark:hover:bg-white/10 dark:hover:text-zinc-100"
                  >
                    <span>{t('dashboard.promptSummary.visibility').toLocaleUpperCase(localeTag)}</span>
                    <span aria-hidden>{visibilitySortDesc ? '↓' : '↑'}</span>
                  </button>
                </th>
                <th className="w-32 px-4 py-3 text-center text-[11px] font-semibold uppercase text-crece-muted">
                  {t('dashboard.promptSummary.position')}
                </th>
                <th className="w-32 px-4 py-3 text-center text-[11px] font-semibold uppercase text-crece-muted">
                  {t('dashboard.promptSummary.mentions')}
                </th>
              </tr>
            </thead>
            <tbody>
              {displayRows.map((row) => {
                const promptId = String(row?.prompt_id || '').trim()
                const href = promptId
                  ? `/prompts/p/${encodeURIComponent(promptId)}${scanId ? `?scan_id=${encodeURIComponent(scanId)}` : ''}`
                  : '#'
                const mentioned = promptHasBrandMention(row)
                return (
                  <tr
                    key={promptId || row.prompt_text}
                    className="border-b border-zinc-200/70 last:border-0 hover:bg-zinc-50/70 dark:border-white/10 dark:hover:bg-zinc-800/50"
                  >
                    <td className="px-5 py-3.5">
                      {promptId ? (
                        <Link
                          to={href}
                          onClick={onClose}
                          className="font-medium leading-snug text-crece-ink hover:underline dark:text-zinc-100"
                        >
                          {row.prompt_text}
                        </Link>
                      ) : (
                        <span className="font-medium text-crece-ink dark:text-zinc-100">{row.prompt_text}</span>
                      )}
                    </td>
                    <td className="px-4 py-3.5 text-center font-bold tabular-nums text-crece-ink dark:text-zinc-100">
                      {row.visibility_pct != null ? `${Math.round(Number(row.visibility_pct))}%` : '—'}
                    </td>
                    <td className="px-4 py-3.5 text-center font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
                      {formatAveragePosition(row.avg_position, localeTag)}
                    </td>
                    <td className="px-4 py-3.5 text-center">
                      {mentioned ? (
                        <FaviconWithFallbacks
                          hostOrUrl={brandUrl}
                          size={20}
                          className="mx-auto inline-flex h-5 w-5 items-center justify-center overflow-hidden rounded"
                          imgClassName="h-5 w-5 rounded object-contain"
                          fallback={
                            <span className="text-xs font-bold text-crece-muted">
                              {(brandName || '?').slice(0, 1).toUpperCase()}
                            </span>
                          }
                        />
                      ) : (
                        <span className="text-crece-muted/60" aria-label={t('dashboard.promptSummary.noMention')}>
                          —
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {displayRows.length === 0 ? (
            <p className="px-5 py-8 text-center text-sm text-crece-muted">{t('dashboard.promptSummary.empty')}</p>
          ) : null}
        </div>
      </div>
    </div>,
    document.body,
  )
}

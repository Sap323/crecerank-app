import { useEffect, useState } from 'react'
import { buildWhatChangedReport } from '../utils/dashboardWhatChanged.js'
import { useI18n } from '../i18n/I18nContext.jsx'

export default function DashboardWhatChangedModal({ open, onClose, currentPanel, currentSourcesPayload }) {
  const { t, localeTag } = useI18n()
  const [prevDateLabel, setPrevDateLabel] = useState(null)
  const [items, setItems] = useState([])

  useEffect(() => {
    if (!open || !currentPanel) return undefined
    let cancelled = false
    buildWhatChangedReport({ currentPanel, currentSourcesPayload, localeTag, t })
      .then((report) => {
        if (cancelled) return
        setPrevDateLabel(report.prevDateLabel)
        setItems(report.items)
      })
      .catch(() => {
        if (!cancelled) {
          setItems([t('dashboard.whatChanged.loadError')])
          setPrevDateLabel(null)
        }
      })
    return () => {
      cancelled = true
    }
  }, [open, currentPanel, currentSourcesPayload, localeTag, t])

  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-[120] flex items-center justify-center p-4 bg-black/45 backdrop-blur-[2px]"
      role="presentation"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="what-changed-title"
        className="w-full max-w-lg rounded-2xl border border-black/10 bg-white shadow-2xl dark:border-white/12 dark:bg-zinc-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="border-b border-black/6 px-5 py-4 dark:border-white/10">
          <h2 id="what-changed-title" className="text-lg font-semibold text-crece-ink dark:text-zinc-100">
            {t('dashboard.whatChanged.title')}
          </h2>
          <p className="mt-1 text-sm text-crece-muted dark:text-zinc-400">
            {prevDateLabel
              ? t('dashboard.whatChanged.subtitle', { date: prevDateLabel })
              : t('dashboard.whatChanged.subtitleGeneric')}
          </p>
        </div>
        <div className="max-h-[min(60vh,420px)] overflow-y-auto px-5 py-4">
          {items.length === 0 ? (
            <p className="text-sm text-crece-muted dark:text-zinc-400">{t('dashboard.whatChanged.loading')}</p>
          ) : (
            <ul className="space-y-2.5">
              {items.map((line, i) => (
                <li
                  key={`${i}-${line.slice(0, 24)}`}
                  className="text-sm leading-relaxed text-crece-ink dark:text-zinc-100 pl-3 border-l-2 border-crece-mint/70 dark:border-emerald-500/50"
                >
                  {line}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="border-t border-black/6 px-5 py-3 dark:border-white/10 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl bg-crece-ink px-4 py-2 text-sm font-semibold text-white hover:opacity-90 dark:bg-zinc-100 dark:text-zinc-900"
          >
            {t('dashboard.whatChanged.close')}
          </button>
        </div>
      </div>
    </div>
  )
}

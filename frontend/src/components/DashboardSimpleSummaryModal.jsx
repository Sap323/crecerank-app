import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import { getDashboardSimpleSummary } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'

function splitParagraphs(text) {
  return String(text || '')
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean)
}

export default function DashboardSimpleSummaryModal({ open, onClose, scanId }) {
  const { t, locale } = useI18n()
  const [paragraph, setParagraph] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open) return undefined
    let cancelled = false
    setLoading(true)
    setError('')
    setParagraph('')
    getDashboardSimpleSummary({ scanId, lang: locale })
      .then((data) => {
        if (cancelled) return
        setParagraph(data?.paragraph || '')
      })
      .catch((e) => {
        if (cancelled) return
        setError(e?.message || t('dashboard.simpleSummary.loadError'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open, scanId, locale, t])

  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = prev
    }
  }, [open, onClose])

  if (!open) return null

  const paragraphs = splitParagraphs(paragraph)
  const geoHref = scanId ? `/accionables-geo?scan_id=${encodeURIComponent(scanId)}` : '/accionables-geo'

  return createPortal(
    <div
      className="fixed inset-0 z-[200] flex min-h-[100dvh] items-center justify-center overflow-y-auto p-4 bg-black/50 backdrop-blur-[2px]"
      role="presentation"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="simple-summary-title"
        className="my-auto w-full max-w-lg rounded-2xl border border-black/10 bg-white shadow-2xl dark:border-white/12 dark:bg-zinc-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="border-b border-black/6 px-5 py-4 dark:border-white/10">
          <h2 id="simple-summary-title" className="text-lg font-semibold text-crece-ink dark:text-zinc-100">
            {t('dashboard.simpleSummary.title')}
          </h2>
        </div>
        <div className="max-h-[min(60vh,420px)] overflow-y-auto px-5 py-4">
          {loading ? (
            <p className="text-sm text-crece-muted dark:text-zinc-400">{t('dashboard.simpleSummary.loading')}</p>
          ) : error ? (
            <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
          ) : paragraphs.length === 0 ? (
            <p className="text-sm text-crece-muted dark:text-zinc-400">{t('dashboard.simpleSummary.empty')}</p>
          ) : (
            <div className="space-y-3">
              {paragraphs.map((para, i) => (
                <p
                  key={i}
                  className="text-sm leading-relaxed text-crece-ink dark:text-zinc-100"
                >
                  {para}
                </p>
              ))}
            </div>
          )}
        </div>
        <div className="border-t border-black/6 px-5 py-3 dark:border-white/10 flex flex-wrap items-center justify-end gap-2">
          {!loading && !error && paragraphs.length > 0 ? (
            <Link
              to={geoHref}
              onClick={onClose}
              className="rounded-xl border border-gray-200 bg-white px-4 py-2 text-sm font-semibold text-crece-ink shadow-sm hover:bg-gray-50 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800"
            >
              {t('dashboard.quickGeoLinkAccionables')}
            </Link>
          ) : null}
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl bg-crece-ink px-4 py-2 text-sm font-semibold text-white hover:opacity-90 dark:bg-zinc-100 dark:text-zinc-900"
          >
            {t('dashboard.simpleSummary.close')}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}

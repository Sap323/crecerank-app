import { useEffect } from 'react'
import { useI18n } from '../i18n/I18nContext.jsx'

export default function LogoutConfirmModal({ open, onCancel, onConfirm, busy = false }) {
  const { t } = useI18n()

  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape' && !busy) onCancel()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onCancel, busy])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-[220] flex items-center justify-center p-4 bg-black/45 backdrop-blur-[2px]"
      role="presentation"
      onClick={() => {
        if (!busy) onCancel()
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="logout-confirm-title"
        className="w-full max-w-sm rounded-2xl border border-black/10 bg-white shadow-2xl dark:border-white/12 dark:bg-zinc-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-5">
          <h2 id="logout-confirm-title" className="text-lg font-semibold text-crece-ink dark:text-zinc-100">
            {t('layout.scan.logoutConfirmTitle')}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-crece-muted dark:text-zinc-400">
            {t('layout.scan.logoutConfirmBody')}
          </p>
        </div>
        <div className="flex flex-col-reverse gap-2 border-t border-black/6 px-5 py-4 sm:flex-row sm:justify-end dark:border-white/10">
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="rounded-xl border border-gray-200 px-4 py-2.5 text-sm font-semibold text-crece-ink hover:bg-gray-50 disabled:opacity-50 dark:border-white/15 dark:text-zinc-100 dark:hover:bg-zinc-800"
          >
            {t('layout.scan.logoutConfirmCancel')}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-crece-mint-hover disabled:opacity-50"
          >
            {t('layout.scan.logoutConfirmAction')}
          </button>
        </div>
      </div>
    </div>
  )
}

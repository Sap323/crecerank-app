import { Link } from 'react-router-dom'
import { useI18n } from '../i18n/I18nContext.jsx'

/**
 * Badge usados/máximo y enlace a agregar prompt (solo si hay cupo y no hay append en curso).
 * Usado junto al título «Resultados por prompt» en Dashboard y /prompts.
 * `onAddPrompt`: si está definido, se usa un botón (p. ej. abrir modal en /prompts) en lugar del enlace.
 */
export function PromptSlotsInline({
  used,
  max,
  appendBusy,
  recalcBusy,
  onAddPrompt,
  addPromptHref = '/prompts?openAdd=1',
  unlimited = false,
}) {
  const { t } = useI18n()
  const u = Number(used)
  const m = Number(max)
  const uOk = Number.isFinite(u) ? Math.max(0, u) : 0
  const mOk = Number.isFinite(m) ? Math.max(0, m) : 0
  const canAdd = (unlimited || (mOk > 0 && uOk < mOk)) && !appendBusy && !recalcBusy
  const addLinkClass =
    'text-sm font-semibold text-crece-ink hover:opacity-80 dark:text-zinc-100 dark:hover:text-zinc-300'

  return (
    <span className="inline-flex items-center gap-2 flex-wrap shrink-0">
      {unlimited ? null : (
      <span
        className="inline-flex h-8 min-w-[2.75rem] items-center justify-center rounded-full border border-gray-200 bg-white px-2.5 text-xs font-semibold tabular-nums text-crece-ink shadow-sm dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-100"
        title={t('prompts.slotsCircleTitle', { used: uOk, max: mOk })}
      >
        {uOk}/{mOk}
      </span>
      )}
      {appendBusy ? (
        <span className="text-xs font-medium text-crece-muted">{t('prompts.appendBusyShort')}</span>
      ) : recalcBusy ? (
        <span className="text-xs font-medium text-crece-muted">{t('prompts.recalcBusyShort')}</span>
      ) : canAdd ? (
        onAddPrompt ? (
          <button type="button" onClick={onAddPrompt} className={addLinkClass}>
            {t('prompts.addPromptLink')}
          </button>
        ) : (
          <Link to={addPromptHref} className={addLinkClass}>
            {t('prompts.addPromptLink')}
          </Link>
        )
      ) : null}
    </span>
  )
}

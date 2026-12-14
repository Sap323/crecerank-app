import { useEffect, useState } from 'react'
import { getPromptDetailExtras } from '../api'
import { GeoTooltip, GeoTooltipTitle } from './GeoTooltip.jsx'
import LoadingQuipRotator from './LoadingQuipRotator.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

function ExtrasList({ items, emptyLabel }) {
  if (!items?.length) {
    return <p className="text-sm text-crece-muted leading-snug">{emptyLabel}</p>
  }
  return (
    <ul className="space-y-1.5">
      {items.map((item, i) => (
        <li
          key={`${i}-${item}`}
          className="rounded-lg border border-gray-100 bg-gray-50/80 px-3 py-2 text-sm text-crece-ink dark:border-white/10 dark:bg-zinc-800/50 dark:text-zinc-100"
        >
          {item}
        </li>
      ))}
    </ul>
  )
}

function normalizeFanoutList(raw) {
  if (Array.isArray(raw)) return raw
  if (raw && typeof raw === 'object') {
    return Object.values(raw).flatMap((v) => (Array.isArray(v) ? v : []))
  }
  return []
}

export default function PromptDetailExtrasCards({ promptId, scanId }) {
  const { t } = useI18n()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    if (!promptId) return undefined
    let cancelled = false
    setLoading(true)
    setError(null)
    getPromptDetailExtras(promptId, scanId)
      .then((d) => {
        if (!cancelled) setData(d)
      })
      .catch((e) => {
        if (!cancelled) {
          setError(e?.message || t('prompts.detail.extrasLoadError'))
          setData(null)
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [promptId, scanId, t])

  const fanoutQueries = normalizeFanoutList(data?.query_fanout)

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 lg:gap-5 items-stretch">
      <div className="crece-card px-5 sm:px-6 pt-5 sm:pt-6 pb-5 h-full flex flex-col min-h-0">
        <div className="mb-3">
          <h2 className="flex flex-nowrap items-center gap-2 text-lg font-semibold text-crece-ink dark:text-zinc-100">
            <span className="min-w-0 leading-snug">{t('prompts.detail.fanoutTitle')}</span>
            <GeoTooltip label={t('prompts.detail.fanoutTooltipLabel')}>
              <GeoTooltipTitle>{t('prompts.detail.fanoutTooltipTitle')}</GeoTooltipTitle>
              <p>{t('prompts.detail.fanoutTooltipP1')}</p>
              <p>{t('prompts.detail.fanoutTooltipP2')}</p>
            </GeoTooltip>
          </h2>
        </div>
        {loading ? (
          <div className="flex flex-1 items-center justify-center py-8 min-h-[160px]">
            <LoadingQuipRotator className="text-center max-w-sm text-sm text-crece-muted" intervalMs={3000} />
          </div>
        ) : error ? (
          <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
        ) : (
          <ExtrasList items={fanoutQueries} emptyLabel={t('prompts.detail.fanoutEmpty')} />
        )}
      </div>

      <div className="crece-card px-5 sm:px-6 pt-5 sm:pt-6 pb-5 h-full flex flex-col min-h-0">
        <div className="mb-3">
          <h2 className="flex flex-nowrap items-center gap-2 text-lg font-semibold text-crece-ink dark:text-zinc-100">
            <span className="min-w-0 leading-snug">{t('prompts.detail.repeatedTermsTitle')}</span>
            <GeoTooltip label={t('prompts.detail.repeatedTermsTooltipLabel')}>
              <GeoTooltipTitle>{t('prompts.detail.repeatedTermsTooltipTitle')}</GeoTooltipTitle>
              <p>{t('prompts.detail.repeatedTermsTooltipP1')}</p>
            </GeoTooltip>
          </h2>
        </div>
        {loading ? (
          <div className="flex flex-1 items-center justify-center py-8 min-h-[160px]">
            <LoadingQuipRotator className="text-center max-w-sm text-sm text-crece-muted" intervalMs={3000} />
          </div>
        ) : error ? (
          <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
        ) : (
          <ExtrasList
            items={data?.repeated_terms || []}
            emptyLabel={t('prompts.detail.repeatedTermsEmpty')}
          />
        )}
      </div>
    </div>
  )
}

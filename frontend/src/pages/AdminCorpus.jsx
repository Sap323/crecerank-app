import { useEffect, useState } from 'react'
import { adminCorpusDownloadCsv, adminCorpusSummary } from '../api'
import { harvestStatusKey } from '../utils/corpusHarvestStatus.js'
import { useI18n } from '../i18n/I18nContext.jsx'

const PROVIDERS = {
  chatgpt: 'ChatGPT',
  aioverview: 'AI Overview',
  gemini: 'Gemini',
}

function formatNumber(value, locale) {
  return new Intl.NumberFormat(locale || 'es').format(Number(value) || 0)
}

export default function AdminCorpus() {
  const { t, localeTag } = useI18n()
  const [summary, setSummary] = useState(null)
  const [periodo, setPeriodo] = useState('')
  const [country, setCountry] = useState('')
  const [city, setCity] = useState('')
  const [rubro, setRubro] = useState('')
  const [loading, setLoading] = useState(true)
  const [downloading, setDownloading] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    adminCorpusSummary({ periodo, country, city, rubro })
      .then((data) => {
        if (cancelled) return
        setSummary(data)
        if (!periodo && data?.periodo) setPeriodo(data.periodo)
      })
      .catch((e) => {
        if (!cancelled) setError(e.message || t('adminTesting.corpus.error'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [periodo, country, city, rubro, t])

  async function download(kind) {
    setDownloading(kind)
    setError('')
    try {
      await adminCorpusDownloadCsv(kind, { periodo: summary?.periodo || periodo, country, city, rubro })
    } catch (e) {
      setError(e.message || t('adminTesting.corpus.error'))
    } finally {
      setDownloading('')
    }
  }

  const harvest = summary?.harvest
  const total = harvest?.tasks_total || 0
  const done = harvest?.tasks_done || 0
  const progress = total ? Math.round((done / total) * 100) : 0
  const cities = (summary?.cities || []).filter((row) => !country || row.country === country)
  const canDownload = Boolean(summary?.available && summary?.periodo)

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
            {t('adminTesting.corpus.title')}
          </h2>
          <p className="mt-1 max-w-2xl text-sm text-crece-muted">{t('adminTesting.corpus.hint')}</p>
          <p className="mt-2 max-w-2xl text-sm text-crece-muted">{t('adminTesting.corpus.questions')}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="rounded-xl bg-crece-mint px-3 py-2 text-sm font-semibold text-zinc-950 disabled:opacity-50"
            disabled={!canDownload || downloading === 'apariciones'}
            onClick={() => download('apariciones')}
          >
            {downloading === 'apariciones'
              ? t('adminTesting.corpus.downloading')
              : t('adminTesting.corpus.downloadAppearances')}
          </button>
          <button
            type="button"
            className="rounded-xl border border-black/10 px-3 py-2 text-sm font-semibold text-crece-ink disabled:opacity-50 dark:border-white/10 dark:text-zinc-100"
            disabled={!canDownload || downloading === 'respuestas'}
            onClick={() => download('respuestas')}
          >
            {downloading === 'respuestas'
              ? t('adminTesting.corpus.downloading')
              : t('adminTesting.corpus.downloadAnswers')}
          </button>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-4">
        <label className="text-sm font-medium text-crece-ink dark:text-zinc-100">
          {t('adminTesting.corpus.period')}
          <select
            className="mt-1 block w-full rounded-xl border border-black/10 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
            value={periodo}
            onChange={(e) => setPeriodo(e.target.value)}
          >
            {(summary?.periodos || []).length === 0 ? <option value="">{t('adminTesting.corpus.noPeriod')}</option> : null}
            {(summary?.periodos || []).map((item) => (
              <option key={item} value={item}>{item}</option>
            ))}
          </select>
        </label>
        <label className="text-sm font-medium text-crece-ink dark:text-zinc-100">
          {t('adminTesting.corpus.country')}
          <select
            className="mt-1 block w-full rounded-xl border border-black/10 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
            value={country}
            onChange={(e) => {
              setCountry(e.target.value)
              setCity('')
            }}
          >
            <option value="">{t('adminTesting.corpus.all')}</option>
            <option value="ES">España</option>
            <option value="MX">México</option>
            <option value="UY">Uruguay</option>
          </select>
        </label>
        <label className="text-sm font-medium text-crece-ink dark:text-zinc-100">
          {t('adminTesting.corpus.city')}
          <select
            className="mt-1 block w-full rounded-xl border border-black/10 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
            value={city}
            onChange={(e) => setCity(e.target.value)}
          >
            <option value="">{t('adminTesting.corpus.all')}</option>
            {cities.map((row) => (
              <option key={row.slug} value={row.slug}>{row.name}</option>
            ))}
          </select>
        </label>
        <label className="text-sm font-medium text-crece-ink dark:text-zinc-100">
          {t('adminTesting.corpus.rubro')}
          <select
            className="mt-1 block w-full rounded-xl border border-black/10 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
            value={rubro}
            onChange={(e) => setRubro(e.target.value)}
          >
            <option value="">{t('adminTesting.corpus.all')}</option>
            {(summary?.rubros || []).map((row) => (
              <option key={row.slug} value={row.slug}>{row.label}</option>
            ))}
          </select>
        </label>
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}
      {loading && !summary ? <p className="text-sm text-crece-muted">{t('adminTesting.corpus.loading')}</p> : null}
      {summary && !summary.available ? (
        <p className="rounded-xl border border-black/10 bg-white px-4 py-3 text-sm text-crece-muted dark:border-white/10 dark:bg-zinc-900">
          {t('adminTesting.corpus.unavailable')}
        </p>
      ) : null}
      {summary?.available && !harvest ? (
        <p className="rounded-xl border border-black/10 bg-white px-4 py-3 text-sm text-crece-muted dark:border-white/10 dark:bg-zinc-900">
          {t('adminTesting.corpus.empty')}
        </p>
      ) : null}

      {harvest ? (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            {[
              {
                label: t('adminTesting.corpus.credits'),
                value: formatNumber(harvest.credits_spent, localeTag),
                hint: t('adminTesting.corpus.creditsHint'),
              },
              {
                label: t('adminTesting.corpus.promptsClosed'),
                value: formatNumber(harvest.prompts_closed, localeTag),
                hint: t('adminTesting.corpus.promptsClosedHint'),
              },
              {
                label: t('adminTesting.corpus.tasks'),
                value: `${formatNumber(done, localeTag)} / ${formatNumber(total, localeTag)}`,
                hint: t('adminTesting.corpus.tasksHint'),
              },
            ].map((card) => (
              <div key={card.label} className="rounded-xl border border-black/10 bg-white px-4 py-3 dark:border-white/10 dark:bg-zinc-900">
                <p className="text-xs font-medium uppercase tracking-wide text-crece-muted">{card.label}</p>
                <p className="mt-1 text-xl font-semibold text-crece-ink dark:text-zinc-100">{card.value}</p>
                <p className="mt-1 text-xs text-crece-muted">{card.hint}</p>
              </div>
            ))}
          </div>
          <div>
            <div className="mb-1 flex justify-between text-xs text-crece-muted">
              <span>
                {t(`adminTesting.corpus.status.${harvestStatusKey(harvest)}`)}
              </span>
              <span>{progress}%</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-gray-100 dark:bg-zinc-800">
              <div className="h-full rounded-full bg-crece-mint" style={{ width: `${progress}%` }} />
            </div>
          </div>
          {summary.by_provider?.length ? (
            <div className="flex flex-wrap gap-2">
              {summary.by_provider.map((row) => (
                <span key={row.provider} className="rounded-full border border-black/10 px-3 py-1 text-sm dark:border-white/10">
                  {PROVIDERS[row.provider] || row.provider}: {formatNumber(row.tasks, localeTag)} · {formatNumber(row.credits, localeTag)} {t('adminTesting.corpus.creditsShort')}
                </span>
              ))}
            </div>
          ) : null}
          {summary.by_city?.length ? (
            <div className="grid gap-3 sm:grid-cols-3">
              {summary.by_city.map((row) => {
                const selected = city === row.slug
                return (
                  <button
                    key={row.slug}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => setCity(selected ? '' : row.slug)}
                    className={`rounded-xl border px-4 py-3 text-left ${
                      selected
                        ? 'border-crece-mint bg-white ring-2 ring-crece-mint dark:bg-zinc-900'
                        : 'border-black/10 bg-white dark:border-white/10 dark:bg-zinc-900'
                    }`}
                  >
                    <p className="font-semibold text-crece-ink dark:text-zinc-100">{row.name}</p>
                    <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">
                      {t('adminTesting.corpus.closedCityCount', {
                        count: formatNumber(row.prompts_closed, localeTag),
                      })}
                    </p>
                    <p className="text-sm text-crece-muted">
                      {t('adminTesting.corpus.cityStats', {
                        empresas: formatNumber(row.empresas, localeTag),
                        apariciones: formatNumber(row.apariciones, localeTag),
                      })}
                    </p>
                  </button>
                )
              })}
            </div>
          ) : null}
          {city ? (
            <div className="rounded-xl border border-black/10 bg-white px-4 py-3 dark:border-white/10 dark:bg-zinc-900">
              <h3 className="font-semibold text-crece-ink dark:text-zinc-100">
                {t('adminTesting.corpus.closedInCity', {
                  city: summary.by_city?.find((row) => row.slug === city)?.name
                    || cities.find((row) => row.slug === city)?.name
                    || city,
                })}
              </h3>
              {summary.filters?.city !== city || !Array.isArray(summary.closed_prompts) ? (
                <p className="mt-2 text-sm text-crece-muted">{t('adminTesting.corpus.loading')}</p>
              ) : summary.closed_prompts.length === 0 ? (
                <p className="mt-2 text-sm text-crece-muted">{t('adminTesting.corpus.noClosedPrompts')}</p>
              ) : (
                <ul className="mt-2 max-h-96 divide-y divide-black/5 overflow-y-auto dark:divide-white/10">
                  {summary.closed_prompts.map((row) => (
                    <li key={`${row.template}-${row.text}`} className="py-2">
                      <p className="text-sm text-crece-ink dark:text-zinc-100">{row.text}</p>
                      <p className="text-xs text-crece-muted">{row.rubro}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  )
}

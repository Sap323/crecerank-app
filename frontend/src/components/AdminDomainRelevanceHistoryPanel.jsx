import { useEffect, useState } from 'react'
import { adminDomainRelevanceHistory, providerLabels } from '../api'
import { DomainRelevanceHistoryView } from './DomainRelevanceHistoryView.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

const LLM_FILTER_VALUES = ['', 'chatgpt', 'aioverview', 'gemini', 'perplexity', 'bingaimode', 'copilot', 'aimode', 'claude']

function brandLabel(b) {
  return (b?.official_name || b?.url || b?.id || '').replace(/^https?:\/\//, '')
}

function llmOptionLabel(value, t) {
  if (!value) return t('fuentes.llmFilterAll')
  const key = `fuentes.modelCard.providers.${value}`
  const tr = t(key)
  if (tr !== key) return tr
  return providerLabels[value] || value
}

export default function AdminDomainRelevanceHistoryPanel({ brands = [], brandsLoading = false }) {
  const { t } = useI18n()
  const [brandId, setBrandId] = useState('')
  const [filterProvider, setFilterProvider] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [data, setData] = useState(null)
  const [metric, setMetric] = useState('citations')
  const [hiddenDomains, setHiddenDomains] = useState(() => new Set())

  useEffect(() => {
    if (brandId || !brands.length) return
    const active = brands.find((b) => b.is_active) || brands[0]
    if (active?.id) setBrandId(String(active.id))
  }, [brands, brandId])

  const load = async () => {
    if (!brandId) {
      setError(t('adminTesting.domainRelNoBrand'))
      return
    }
    setLoading(true)
    setError('')
    try {
      const payload = await adminDomainRelevanceHistory({
        brandId,
        maxScans: 10,
        viewProviders: filterProvider ? [filterProvider] : [],
      })
      setData(payload)
      setHiddenDomains(new Set())
    } catch (e) {
      setData(null)
      setError(e.message || t('adminTesting.domainRelError'))
    } finally {
      setLoading(false)
    }
  }

  const topDomains = data?.top_domains || []
  const toggleDomain = (domain) => {
    setHiddenDomains((prev) => {
      const next = new Set(prev)
      if (next.has(domain)) next.delete(domain)
      else {
        if (topDomains.filter((d) => !next.has(d)).length <= 1) return prev
        next.add(domain)
      }
      return next
    })
  }

  return (
    <section className="crece-card p-4 sm:p-6 space-y-4">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          {t('adminTesting.domainRelTitle')}
        </h2>
        <p className="text-sm text-crece-muted leading-relaxed">{t('adminTesting.domainRelSubtitle')}</p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <label className="block text-sm">
          <span className="mb-1.5 block text-xs font-semibold text-crece-muted">{t('adminTesting.brandLabel')}</span>
          <select
            className="w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm dark:bg-zinc-900 dark:border-white/15"
            value={brandId}
            onChange={(e) => setBrandId(e.target.value)}
            disabled={brandsLoading || loading}
          >
            {!brands.length ? <option value="">{t('adminTesting.bulkScanNoBrands')}</option> : null}
            {brands.map((b) => (
              <option key={b.id} value={String(b.id)}>
                {brandLabel(b)}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-sm" htmlFor="domain-rel-llm-filter">
          <span className="mb-1.5 block text-xs font-semibold text-crece-muted">{t('fuentes.llmFilterLabel')}</span>
          <select
            id="domain-rel-llm-filter"
            value={filterProvider}
            onChange={(e) => setFilterProvider(e.target.value)}
            title={t('fuentes.llmFilterSelectTitle')}
            disabled={loading}
            className="w-full rounded-lg border border-gray-200 bg-white py-2 pl-3 pr-8 text-sm text-crece-ink focus:border-crece-mint focus:outline-none focus:ring-1 focus:ring-crece-mint dark:bg-zinc-900 dark:border-white/15"
          >
            {LLM_FILTER_VALUES.map((value) => (
              <option key={value || 'all'} value={value}>
                {llmOptionLabel(value, t)}
              </option>
            ))}
          </select>
        </label>
        <div className="flex items-end">
          <button
            type="button"
            onClick={load}
            disabled={loading || !brandId}
            className="rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-teal-950 hover:brightness-95 disabled:opacity-50"
          >
            {loading ? t('adminTesting.domainRelLoading') : t('adminTesting.domainRelLoad')}
          </button>
        </div>
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}

      {data ? (
        <DomainRelevanceHistoryView
          data={data}
          metric={metric}
          onMetricChange={setMetric}
          hiddenDomains={hiddenDomains}
          onToggleDomain={toggleDomain}
        />
      ) : null}
    </section>
  )
}

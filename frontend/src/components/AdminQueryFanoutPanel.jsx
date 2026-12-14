/**
 * Admin testing: query fan-out del 1.er prompt — caché desde análisis (rápido) o Cloro live opcional.
 */
import { useCallback, useState } from 'react'
import {
  adminQueryFanout,
  adminQueryFanoutFetchPrompt,
  providerLabels,
} from '../api'

function providerLabel(prov) {
  return providerLabels[prov] || prov
}

function PromptBlock({ row, meta, t }) {
  const status = row.fetchStatus || row.status || 'idle'
  const isLoading = status === 'loading'

  return (
    <article className="rounded-xl border border-black/10 dark:border-white/15 bg-black/[0.02] dark:bg-white/[0.03] p-4">
      <header className="mb-3">
        <div className="flex items-start justify-between gap-2">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted">
            {t('adminTesting.queryFanoutFirstPromptLabel')}
            {row.included_in_scan ? '' : ` · ${t('adminTesting.queryFanoutNotInScan')}`}
            {row.analyzed ? ` · ${t('adminTesting.queryFanoutAnalyzed')}` : ''}
          </p>
          {isLoading ? (
            <span className="text-[10px] font-medium text-crece-mint animate-pulse shrink-0">
              {t('adminTesting.queryFanoutFetching')}
            </span>
          ) : null}
          {status === 'error' ? (
            <span className="text-[10px] text-red-600 shrink-0">{row.fetchError}</span>
          ) : null}
        </div>
        <p className="text-sm font-medium text-crece-ink dark:text-zinc-100 whitespace-pre-wrap mt-1">
          {row.prompt_text}
        </p>
        {row.total_unique_queries > 0 ? (
          <p className="text-xs text-crece-muted mt-1">
            {t('adminTesting.queryFanoutUniqueCount', { n: row.total_unique_queries })}
          </p>
        ) : null}
      </header>

      {row.all_queries_unique?.length > 0 ? (
        <div className="mb-3">
          <p className="text-[10px] font-semibold uppercase text-crece-muted mb-1">
            {t('adminTesting.queryFanoutAllUnique')}
          </p>
          <ul className="list-disc pl-5 space-y-1 text-sm text-crece-ink dark:text-zinc-200">
            {row.all_queries_unique.map((q, i) => (
              <li key={i} className="whitespace-pre-wrap">
                {q}
              </li>
            ))}
          </ul>
        </div>
      ) : isLoading ? (
        <p className="text-xs text-crece-muted italic">{t('adminTesting.queryFanoutWaiting')}</p>
      ) : null}

      <div className="space-y-3 border-t border-black/5 dark:border-white/10 pt-3">
        {['chatgpt', 'perplexity'].map((prov) => {
          const entries = (row.by_provider || {})[prov] || []
          return (
            <div key={prov}>
              <p className="text-[10px] font-bold uppercase text-crece-mint-hover mb-1">
                {providerLabel(prov)}
              </p>
              {entries.length === 0 && !isLoading ? (
                <p className="text-xs text-crece-muted italic ml-2">{t('adminTesting.queryFanoutEmpty')}</p>
              ) : null}
              {entries.map((ent, j) => (
                <div
                  key={`${prov}-${j}-${ent.fetched_at || j}`}
                  className="ml-2 mb-2 rounded-lg bg-white/80 dark:bg-zinc-900/60 px-3 py-2 border border-gray-100 dark:border-white/10"
                >
                  <p className="text-[10px] text-crece-muted mb-1">
                    {ent.source === 'live'
                      ? t('adminTesting.queryFanoutSourceLive')
                      : t('adminTesting.queryFanoutSourceStored')}
                    {ent.run_index ? ` · run ${ent.run_index}` : ''}
                    {ent.query_count != null ? ` · ${ent.query_count} queries` : ''}
                  </p>
                  {ent.cloro_error ? (
                    <p className="text-xs text-red-600 mb-1">{ent.cloro_error}</p>
                  ) : null}
                  {ent.queries?.length > 0 ? (
                    <ul className="list-decimal pl-5 space-y-0.5 text-sm text-crece-ink dark:text-zinc-200">
                      {ent.queries.map((q, qi) => (
                        <li key={qi} className="whitespace-pre-wrap">
                          {q}
                        </li>
                      ))}
                    </ul>
                  ) : !isLoading ? (
                    <p className="text-xs text-crece-muted italic">{t('adminTesting.queryFanoutEmpty')}</p>
                  ) : null}
                </div>
              ))}
            </div>
          )
        })}
      </div>
    </article>
  )
}

export default function AdminQueryFanoutPanel({ t, brandId, disabled }) {
  const [promptRow, setPromptRow] = useState(null)
  const [meta, setMeta] = useState(null)
  const [panelLoading, setPanelLoading] = useState(false)
  const [liveFetching, setLiveFetching] = useState(false)
  const [error, setError] = useState('')
  const [maxScans, setMaxScans] = useState(5)

  const loadFromScans = useCallback(async () => {
    if (!brandId) return
    setError('')
    setPanelLoading(true)
    try {
      const panel = await adminQueryFanout({ brandId, maxScans })
      setMeta(panel)
      const first = (panel.prompts || [])[0] || null
      setPromptRow(first ? { ...first, fetchStatus: 'cached' } : null)
    } catch (e) {
      setError(e.message || t('adminTesting.queryFanoutError'))
      setPromptRow(null)
      setMeta(null)
    } finally {
      setPanelLoading(false)
    }
  }, [brandId, maxScans, t])

  const fetchLiveFirstPrompt = useCallback(async () => {
    const promptId = meta?.first_prompt_id || promptRow?.prompt_id
    if (!brandId || !promptId) return
    setError('')
    setLiveFetching(true)
    setPromptRow((prev) => (prev ? { ...prev, fetchStatus: 'loading' } : prev))
    try {
      const res = await adminQueryFanoutFetchPrompt({ brandId, promptId })
      if (res?.prompt) {
        setPromptRow({ ...res.prompt, fetchStatus: 'done' })
      } else if (res?.error) {
        setError(res.error)
        setPromptRow((prev) =>
          prev ? { ...prev, fetchStatus: 'error', fetchError: res.error } : prev,
        )
      } else {
        setPromptRow((prev) =>
          prev
            ? { ...prev, fetchStatus: 'error', fetchError: t('adminTesting.queryFanoutError') }
            : prev,
        )
      }
    } catch (e) {
      setError(e.message || t('adminTesting.queryFanoutError'))
      setPromptRow((prev) =>
        prev ? { ...prev, fetchStatus: 'error', fetchError: e.message } : prev,
      )
    } finally {
      setLiveFetching(false)
    }
  }, [brandId, meta?.first_prompt_id, promptRow?.prompt_id, t])

  return (
    <section className="crece-card p-4 sm:p-6 space-y-4">
      <div>
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          {t('adminTesting.queryFanoutTitle')}
        </h2>
        <p className="text-sm text-crece-muted mt-1">{t('adminTesting.queryFanoutSubtitle')}</p>
        <p className="text-xs text-crece-muted mt-2">{t('adminTesting.queryFanoutStoredHint')}</p>
        <p className="text-xs text-crece-muted mt-2">
          {t('adminTesting.queryFanoutDocs')}{' '}
          <a
            href="https://docs.cloro.dev/guides/providers#query-fan-out-support"
            target="_blank"
            rel="noopener noreferrer"
            className="text-crece-mint-hover underline"
          >
            Cloro — Query fan-out
          </a>
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs font-semibold text-crece-muted uppercase tracking-wide">
          {t('adminTesting.queryFanoutMaxScans')}
          <input
            type="number"
            min={1}
            max={10}
            value={maxScans}
            onChange={(e) => setMaxScans(Math.min(10, Math.max(1, Number(e.target.value) || 5)))}
            className="mt-1 block w-20 rounded-lg border border-gray-200 bg-white px-2 py-1.5 text-sm dark:bg-zinc-900 dark:border-white/15"
          />
        </label>
        <button
          type="button"
          onClick={loadFromScans}
          disabled={disabled || !brandId || panelLoading}
          className="rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950 disabled:opacity-40"
        >
          {panelLoading ? t('adminTesting.queryFanoutLoading') : t('adminTesting.queryFanoutSearch')}
        </button>
        <button
          type="button"
          onClick={fetchLiveFirstPrompt}
          disabled={disabled || !brandId || !promptRow?.prompt_id || liveFetching}
          className="rounded-xl border border-black/15 dark:border-white/20 px-4 py-2 text-sm font-semibold disabled:opacity-40"
        >
          {liveFetching ? t('adminTesting.queryFanoutFetching') : t('adminTesting.queryFanoutLive')}
        </button>
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}

      {meta?.hint ? (
        <p className="text-xs text-crece-muted rounded-lg bg-black/[0.03] dark:bg-white/[0.04] px-3 py-2">
          {meta.hint}
        </p>
      ) : null}

      {meta && promptRow ? (
        <p className="text-xs text-crece-muted">
          {t('adminTesting.queryFanoutCacheAt', {
            at: meta.cache_updated_at
              ? new Date(meta.cache_updated_at).toLocaleString()
              : '—',
          })}
          {meta.has_stored_scan_queries
            ? ` · ${t('adminTesting.queryFanoutFromScan')}`
            : ''}
          {!meta.cloro_configured ? ` · ${t('adminTesting.queryFanoutNoCloro')}` : ''}
        </p>
      ) : null}

      {promptRow ? (
        <PromptBlock row={promptRow} meta={meta} t={t} />
      ) : panelLoading ? (
        <p className="text-sm text-crece-muted">{t('adminTesting.queryFanoutLoading')}</p>
      ) : meta && !promptRow ? (
        <p className="text-sm text-crece-muted">{t('adminTesting.queryFanoutNoPrompts')}</p>
      ) : null}
    </section>
  )
}

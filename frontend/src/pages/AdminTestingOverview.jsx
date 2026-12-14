import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useOutletContext } from 'react-router-dom'
import { adminRunBrandsScan, listBrands } from '../api'
import AdminExp789CensusPanel from '../components/AdminExp789CensusPanel.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'
import { clearSimPostRegPreviewDismissed } from '../utils/onboardingStorage.js'

function brandLabel(b) {
  return (b?.official_name || b?.url || b?.id || '').replace(/^https?:\/\//, '')
}

export default function AdminTestingOverview() {
  const { simulateFirstTimeUser, onSetSimulateFirstTimeUser } = useOutletContext() || {}
  const { t } = useI18n()
  const navigate = useNavigate()
  const [brands, setBrands] = useState([])
  const [selectedBrandIds, setSelectedBrandIds] = useState(() => new Set())
  const [loadingBrands, setLoadingBrands] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [runBusy, setRunBusy] = useState(false)
  const [runResult, setRunResult] = useState(null)
  const [runError, setRunError] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoadingBrands(true)
    listBrands()
      .then((d) => {
        if (cancelled) return
        setBrands(Array.isArray(d?.brands) ? d.brands : [])
      })
      .catch((e) => {
        if (!cancelled) setLoadError(e.message || t('adminTesting.loadBrandsError'))
      })
      .finally(() => {
        if (!cancelled) setLoadingBrands(false)
      })
    return () => {
      cancelled = true
    }
  }, [t])

  const allSelected = brands.length > 0 && selectedBrandIds.size === brands.length
  const someSelected = selectedBrandIds.size > 0
  const selectedList = useMemo(
    () => brands.filter((b) => selectedBrandIds.has(String(b.id))),
    [brands, selectedBrandIds],
  )

  const toggleBrand = (id) => {
    const sid = String(id)
    setSelectedBrandIds((prev) => {
      const next = new Set(prev)
      if (next.has(sid)) next.delete(sid)
      else next.add(sid)
      return next
    })
  }

  const toggleAll = () => {
    setSelectedBrandIds(
      allSelected ? new Set() : new Set(brands.map((b) => String(b.id))),
    )
  }

  const runSelectedScans = async () => {
    const ids = [...selectedBrandIds]
    if (!ids.length) return
    setRunBusy(true)
    setRunError('')
    setRunResult(null)
    try {
      setRunResult(await adminRunBrandsScan(ids))
    } catch (e) {
      setRunError(e.message || t('adminTesting.bulkScanRunError'))
    } finally {
      setRunBusy(false)
    }
  }

  return (
    <div className="space-y-5">
      <section className="crece-card p-4 sm:p-6 space-y-4">
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
            {t('adminTesting.bulkScanTitle')}
          </h2>
          <p className="text-sm text-crece-muted leading-relaxed">{t('adminTesting.bulkScanIntro')}</p>
        </div>

        {loadError ? <p className="text-sm text-red-600 dark:text-red-400">{loadError}</p> : null}

        {loadingBrands ? (
          <p className="text-sm text-crece-muted">{t('adminTesting.bulkScanLoadingBrands')}</p>
        ) : brands.length === 0 ? (
          <p className="text-sm text-crece-muted">{t('adminTesting.bulkScanNoBrands')}</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="inline-flex items-center gap-2 text-sm font-medium text-crece-ink dark:text-zinc-100 cursor-pointer">
                <input
                  type="checkbox"
                  className="h-4 w-4 rounded border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-zinc-500"
                  checked={allSelected}
                  ref={(el) => {
                    if (el) el.indeterminate = someSelected && !allSelected
                  }}
                  onChange={toggleAll}
                />
                {t('adminTesting.bulkScanSelectAll')}
              </label>
              <span className="text-xs text-crece-muted tabular-nums">
                {t('adminTesting.bulkScanSelectedCount', { n: selectedBrandIds.size, total: brands.length })}
              </span>
            </div>

            <ul className="max-h-[min(24rem,50vh)] overflow-y-auto rounded-xl border border-gray-200 dark:border-white/10 divide-y divide-gray-100 dark:divide-white/10">
              {brands.map((b) => {
                const id = String(b.id)
                const checked = selectedBrandIds.has(id)
                return (
                  <li key={id}>
                    <label className="flex items-start gap-3 px-3 py-2.5 sm:px-4 sm:py-3 cursor-pointer hover:bg-gray-50/80 dark:hover:bg-zinc-800/50">
                      <input
                        type="checkbox"
                        className="mt-0.5 h-4 w-4 shrink-0 rounded border-gray-300 text-crece-mint focus:ring-crece-mint dark:border-zinc-500"
                        checked={checked}
                        onChange={() => toggleBrand(id)}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-semibold text-crece-ink dark:text-zinc-100 truncate">
                          {brandLabel(b)}
                        </span>
                        {b.url ? (
                          <span className="block text-xs text-crece-muted truncate mt-0.5">
                            {(b.url || '').replace(/^https?:\/\//, '')}
                          </span>
                        ) : null}
                      </span>
                    </label>
                  </li>
                )
              })}
            </ul>

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={runSelectedScans}
                disabled={runBusy || !someSelected}
                className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
              >
                {runBusy ? t('adminTesting.bulkScanRunning') : t('adminTesting.bulkScanRun')}
              </button>
              {someSelected ? (
                <p className="text-xs text-crece-muted">
                  {t('adminTesting.bulkScanQueueHint', { n: selectedList.length })}
                </p>
              ) : null}
            </div>

            {runError ? <p className="text-sm text-red-600 dark:text-red-400">{runError}</p> : null}
            {runResult ? (
              <div className="rounded-xl border border-gray-200 bg-gray-50/80 px-4 py-3 text-sm dark:border-white/10 dark:bg-zinc-800/50 space-y-2">
                <p className="font-semibold text-crece-ink dark:text-zinc-100">
                  {t('adminTesting.bulkScanResultSummary', {
                    ok: runResult.queued_count ?? 0,
                    fail: runResult.failed_count ?? 0,
                  })}
                </p>
                {Array.isArray(runResult.results)
                  ? runResult.results
                      .filter((r) => !r.ok)
                      .map((r) => {
                        const b = brands.find((x) => String(x.id) === String(r.brand_id))
                        return (
                          <p key={r.brand_id} className="text-xs text-red-700 dark:text-red-300">
                            {brandLabel(b) || r.brand_id}: {r.error || t('adminTesting.bulkScanUnknownError')}
                          </p>
                        )
                      })
                  : null}
              </div>
            ) : null}
          </>
        )}
      </section>

      <section className="crece-card p-4 sm:p-6 space-y-3">
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">Simulación UX</h2>
        <p className="text-sm text-crece-muted">
          Simulá “usuario recién registrado” para validar elementos temporales del primer análisis.
        </p>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => {
              clearSimPostRegPreviewDismissed()
              onSetSimulateFirstTimeUser?.(true)
              navigate('/setup')
            }}
            className="rounded-xl border border-black/20 dark:border-white/25 bg-white/80 dark:bg-zinc-900/80 px-4 py-2 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800"
            disabled={Boolean(simulateFirstTimeUser)}
          >
            Simular primer registro
          </button>
          <button
            type="button"
            onClick={() => onSetSimulateFirstTimeUser?.(false)}
            className="rounded-xl border border-black/20 dark:border-white/25 bg-white/80 dark:bg-zinc-900/80 px-4 py-2 text-sm font-semibold text-crece-ink dark:text-zinc-100 hover:bg-gray-50 dark:hover:bg-zinc-800"
            disabled={!simulateFirstTimeUser}
          >
            Desactivar simulación
          </button>
        </div>
        {simulateFirstTimeUser ? (
          <p className="text-xs font-medium text-amber-700 dark:text-amber-300">
            Simulación activa en este navegador.
          </p>
        ) : null}
      </section>

      <AdminExp789CensusPanel />
    </div>
  )
}

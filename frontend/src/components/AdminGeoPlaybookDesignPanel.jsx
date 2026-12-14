import { useCallback, useEffect, useMemo, useState } from 'react'
import { adminGeoPlaybookPreview, saveGeoActionableDone } from '../api'
import AdminGeoPlaybookTestingMonths from './AdminGeoPlaybookTestingMonths.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

function brandLabel(b) {
  return (b?.official_name || b?.url || b?.id || '').replace(/^https?:\/\//, '')
}

export default function AdminGeoPlaybookDesignPanel({ brands = [] }) {
  const { t, localeTag } = useI18n()
  const isEn = String(localeTag || '').toLowerCase().startsWith('en')
  const [brandId, setBrandId] = useState('')
  const [simulateAccess, setSimulateAccess] = useState('paid')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const [liveDoneMap, setLiveDoneMap] = useState({})
  const [savingId, setSavingId] = useState('')

  const brandOptions = useMemo(
    () => brands.map((b) => ({ id: String(b.id), label: brandLabel(b) })),
    [brands],
  )

  useEffect(() => {
    const m = result?.geo_actionables_done
    setLiveDoneMap(m && typeof m === 'object' ? { ...m } : {})
  }, [result])

  const runPreview = async () => {
    if (!brandId) {
      setError('Elegí una marca.')
      return
    }
    setLoading(true)
    setError('')
    setResult(null)
    try {
      const data = await adminGeoPlaybookPreview({ brandId, simulateAccess })
      setResult(data)
    } catch (e) {
      setError(e.message || 'Error al resolver playbook')
    } finally {
      setLoading(false)
    }
  }

  const onToggleDone = useCallback(
    async (checkId, done) => {
      if (!brandId) return
      setSavingId(checkId)
      setLiveDoneMap((prev) => ({ ...prev, [checkId]: done }))
      try {
        const r = await saveGeoActionableDone(checkId, done, { brandId })
        if (r?.geo_actionables_done && typeof r.geo_actionables_done === 'object') {
          setLiveDoneMap(r.geo_actionables_done)
          setResult((prev) =>
            prev && typeof prev === 'object' ? { ...prev, geo_actionables_done: r.geo_actionables_done } : prev,
          )
        }
      } catch (e) {
        const m = result?.geo_actionables_done
        setLiveDoneMap(m && typeof m === 'object' ? { ...m } : {})
        setError(e?.message || 'Error al guardar')
      } finally {
        setSavingId('')
      }
    },
    [brandId, result?.geo_actionables_done],
  )

  return (
    <section className="crece-card p-4 sm:p-6 space-y-4">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          Playbook GEO — Fase 1
        </h2>
        <p className="text-sm text-crece-muted leading-relaxed">
          Programa completo de 6 meses. Expandí cada mes para ver quincenas y tareas (accionables + contenido).
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <label className="block space-y-1">
          <span className="text-xs font-medium text-crece-muted">Marca</span>
          <select
            className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
            value={brandId}
            onChange={(e) => setBrandId(e.target.value)}
          >
            <option value="">— Elegir —</option>
            {brandOptions.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </label>

        <label className="block space-y-1">
          <span className="text-xs font-medium text-crece-muted">Simular acceso</span>
          <select
            className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
            value={simulateAccess}
            onChange={(e) => setSimulateAccess(e.target.value)}
          >
            <option value="paid">Plan pago (preview completo)</option>
            <option value="trial">Trial (Mes 1 desbloqueado)</option>
          </select>
        </label>

        <div className="flex items-end">
          <button
            type="button"
            onClick={runPreview}
            disabled={loading || !brandId}
            className="w-full rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
          >
            {loading ? 'Resolviendo…' : 'Cargar programa'}
          </button>
        </div>
      </div>

      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}

      {result ? (
        <div className="space-y-4">
          <div className="rounded-xl border border-gray-200 bg-gray-50/80 px-4 py-3 text-sm dark:border-white/10 dark:bg-zinc-800/50 space-y-1 max-w-3xl">
            <p className="font-semibold text-crece-ink dark:text-zinc-100">
              v{result.template_version} · fase {result.phase} · {result.simulate_access}
            </p>
            <p className="text-xs text-crece-muted">{result.access_note}</p>
          {Array.isArray(result.warnings) && result.warnings.length > 0 ? (
            <ul className="text-xs text-amber-800 dark:text-amber-200 list-disc pl-4">
              {result.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          ) : null}
          {Array.isArray(result.adaptation_summary?.notes) && result.adaptation_summary.notes.length > 0 ? (
            <div className="mt-3 pt-3 border-t border-black/8 dark:border-white/10">
              <p className="text-xs font-semibold text-crece-ink dark:text-zinc-200 mb-1.5">
                {isEn ? 'Why this program' : 'Por qué este programa'}
              </p>
              <ul className="text-xs text-sky-800 dark:text-sky-200 list-disc pl-4 space-y-1">
                {result.adaptation_summary.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            </div>
          ) : null}
          </div>

          <AdminGeoPlaybookTestingMonths
            months={result.months || []}
            doneMap={liveDoneMap}
            t={t}
            isEn={isEn}
            localeTag={localeTag}
            programAnchorAt={result.program_anchor_at || ''}
            readOnly={false}
            onToggleDone={onToggleDone}
            savingId={savingId}
            showLockedPlaceholder={result.simulate_access === 'trial'}
            defaultOpenMonth={null}
            learnByTaskType={result.learn_by_task_type || {}}
            brandId={brandId}
          />
        </div>
      ) : null}
    </section>
  )
}

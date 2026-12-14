import { useCallback, useEffect, useMemo, useState } from 'react'
import { confirmPilotoActions, fetchPilotoActions } from '../api'

const EXEC_PILOTO = 'piloto'
const EXEC_SELF = 'self'

function isOwnerOnly(item) {
  return Boolean(item?.owner_only)
}

/** Mismo orden que el mail: primero lo que puede hacer el piloto, “lo haces tú” al final. */
export function orderPilotoItems(items) {
  return [...(items || [])].sort((a, b) => Number(isOwnerOnly(a)) - Number(isOwnerOnly(b)))
}

function defaultModes(items) {
  const out = {}
  for (const item of items || []) {
    if (!item?.id) continue
    out[item.id] = isOwnerOnly(item) ? EXEC_SELF : EXEC_PILOTO
  }
  return out
}

function priorityLabel(severity, t) {
  if (severity === 'critical') return t('geoAccionables.piloto.severityCritical')
  if (severity === 'high') return t('geoAccionables.piloto.severityHigh')
  if (severity === 'low') return t('geoAccionables.piloto.severityLow')
  if (severity) return t('geoAccionables.piloto.severityMedium')
  return ''
}

export default function GeoPilotoActionsPanel({ t, focusBatchId = '' }) {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [pending, setPending] = useState([])
  const [recent, setRecent] = useState([])
  const [achieved, setAchieved] = useState([])
  const [modesByBatch, setModesByBatch] = useState({})
  const [savingId, setSavingId] = useState('')
  const [justConfirmed, setJustConfirmed] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const data = await fetchPilotoActions()
      const nextPending = Array.isArray(data?.pending) ? data.pending : []
      const nextRecent = Array.isArray(data?.recent) ? data.recent : []
      const nextAchieved = Array.isArray(data?.achieved) ? data.achieved : []
      setPending(nextPending)
      setRecent(nextRecent)
      setAchieved(nextAchieved)
      setModesByBatch((prev) => {
        const next = { ...prev }
        for (const batch of nextPending) {
          next[batch.id] = { ...defaultModes(batch.items), ...(prev[batch.id] || {}) }
        }
        return next
      })
    } catch (err) {
      setError(err?.message || t('geoAccionables.piloto.loadError'))
    } finally {
      setLoading(false)
    }
  }, [t])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    if (!focusBatchId || (!pending.length && !achieved.length)) return
    const el = document.getElementById(`piloto-batch-${focusBatchId}`)
    if (el) el.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [focusBatchId, pending, achieved])

  const pendingCount = pending.length

  const empty = useMemo(
    () => !loading && !error && pendingCount === 0 && recent.length === 0 && achieved.length === 0,
    [loading, error, pendingCount, recent.length, achieved.length],
  )

  async function onConfirm(batch) {
    const base = modesByBatch[batch.id] || defaultModes(batch.items)
    const modes = {}
    for (const item of batch.items || []) {
      if (!item?.id) continue
      modes[item.id] = isOwnerOnly(item) ? EXEC_SELF : base[item.id] === EXEC_SELF ? EXEC_SELF : EXEC_PILOTO
    }
    setSavingId(batch.id)
    setError('')
    try {
      const result = await confirmPilotoActions(batch.id, modes)
      setJustConfirmed(result?.batch || null)
      await load()
    } catch (err) {
      setError(err?.message || t('geoAccionables.piloto.confirmError'))
    } finally {
      setSavingId('')
    }
  }

  if (loading) {
    return <p className="text-sm text-crece-muted">{t('geoAccionables.piloto.loading')}</p>
  }

  return (
    <section className="space-y-6" aria-label={t('geoAccionables.tabPiloto')}>
      <div className="crece-card space-y-2 p-5 sm:p-6">
        <p className="text-xs font-bold tracking-wide uppercase text-crece-muted">
          {t('geoAccionables.piloto.kicker')}
        </p>
        <h2 className="text-lg sm:text-xl font-bold text-crece-ink dark:text-zinc-100 tracking-tight">
          {pendingCount === 0 && achieved.length
            ? t('geoAccionables.piloto.achievedTitle')
            : t('geoAccionables.piloto.title')}
        </h2>
        <p className="text-sm text-crece-muted max-w-2xl">
          {pendingCount === 0 && achieved.length
            ? t('geoAccionables.piloto.achievedIntro')
            : t('geoAccionables.piloto.intro')}
        </p>
        {pending.some((batch) => (batch.items || []).some((item) => isOwnerOnly(item))) ? (
          <p className="text-sm text-crece-muted max-w-2xl">{t('geoAccionables.piloto.ownerOnlyIntro')}</p>
        ) : null}
        {pendingCount > 0 ? (
          <p className="text-sm font-semibold text-amber-700 dark:text-amber-300">
            {t('geoAccionables.piloto.pendingCount', { count: pendingCount })}
          </p>
        ) : null}
      </div>

      {error ? (
        <p className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-200">
          {error}
        </p>
      ) : null}

      {achieved.length ? (
        <div className="space-y-3">
          {pendingCount > 0 ? (
            <h3 className="text-sm font-bold uppercase tracking-wide text-crece-muted">
              {t('geoAccionables.piloto.achievedTitle')}
            </h3>
          ) : null}
          {achieved.map((batch) => {
            const item = (batch.items || [])[0] || {}
            const link = (item.links || []).find((url) => String(url).startsWith('http')) || ''
            const focused = focusBatchId && focusBatchId === batch.id
            return (
              <article
                key={batch.id}
                id={`piloto-batch-${batch.id}`}
                className={`crece-card space-y-2 p-4 sm:p-5 ${focused ? 'ring-2 ring-crece-mint/70' : ''}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
                    {item.title || t('geoAccionables.piloto.achievedTitle')}
                  </p>
                  <span className="rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 px-2.5 py-1 text-xs font-semibold">
                    {t('geoAccionables.piloto.achievedBadge')}
                  </span>
                </div>
                {item.result ? (
                  <p className="text-sm text-crece-muted leading-relaxed">{item.result}</p>
                ) : null}
                {link ? (
                  <a
                    href={link}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex text-sm font-semibold text-crece-deep hover:underline"
                  >
                    {t('geoAccionables.piloto.achievedOpen')}
                  </a>
                ) : null}
              </article>
            )
          })}
        </div>
      ) : null}

      {justConfirmed?.summary ? (
        <div className="crece-card space-y-3 border-crece-mint/40 bg-crece-mint-soft/40 p-5">
          <h3 className="text-base font-bold text-crece-ink dark:text-zinc-100">
            {t('geoAccionables.piloto.confirmedTitle')}
          </h3>
          <p className="text-sm text-crece-muted">{t('geoAccionables.piloto.confirmedBody')}</p>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <p className="text-xs font-bold uppercase tracking-wide text-crece-muted mb-1">
                {t('geoAccionables.piloto.pilotoWillDo')}
              </p>
              {(justConfirmed.summary.piloto || []).length ? (
                <ul className="list-disc pl-5 text-sm space-y-1">
                  {justConfirmed.summary.piloto.map((title) => (
                    <li key={title}>{title}</li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-crece-muted">—</p>
              )}
            </div>
            <div>
              <p className="text-xs font-bold uppercase tracking-wide text-crece-muted mb-1">
                {t('geoAccionables.piloto.youWillDo')}
              </p>
              {(justConfirmed.summary.self || []).length ? (
                <ul className="list-disc pl-5 text-sm space-y-1">
                  {justConfirmed.summary.self.map((title) => (
                    <li key={title}>{title}</li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-crece-muted">—</p>
              )}
            </div>
          </div>
        </div>
      ) : null}

      {empty ? (
        <div className="crece-card p-6 text-center">
          <p className="text-sm text-crece-muted">{t('geoAccionables.piloto.empty')}</p>
        </div>
      ) : null}

      {pending.map((batch) => {
        const modes = modesByBatch[batch.id] || defaultModes(batch.items)
        const focused = focusBatchId && focusBatchId === batch.id
        return (
          <article
            key={batch.id}
            id={`piloto-batch-${batch.id}`}
            className={`crece-card space-y-4 p-5 sm:p-6 ${focused ? 'ring-2 ring-crece-mint/70' : ''}`}
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="text-xs font-bold uppercase tracking-wide text-crece-muted">
                  {batch.mail_kind === 'auditoria'
                    ? t('geoAccionables.piloto.kindAudit')
                    : t('geoAccionables.piloto.kindProposal')}
                </p>
                <h3 className="text-base font-bold text-crece-ink dark:text-zinc-100">
                  {t('geoAccionables.piloto.chooseTitle')}
                </h3>
              </div>
              <span className="rounded-full bg-amber-50 text-amber-800 border border-amber-200 px-2.5 py-1 text-xs font-semibold dark:bg-amber-950/40 dark:text-amber-200 dark:border-amber-800">
                {t('geoAccionables.piloto.statusPending')}
              </span>
            </div>

            <div className="space-y-3">
              {orderPilotoItems(batch.items).map((item) => {
                const ownerOnly = isOwnerOnly(item)
                const mode = ownerOnly || modes[item.id] === EXEC_SELF ? EXEC_SELF : EXEC_PILOTO
                const pri = priorityLabel(item.severity, t)
                return (
                  <div
                    key={item.id}
                    className="rounded-xl border border-black/10 dark:border-white/12 bg-white/80 dark:bg-zinc-900/60 p-4"
                  >
                    <div className="flex flex-wrap items-center gap-2 mb-1">
                      {pri ? (
                        <span className="rounded-full bg-sky-50 text-sky-800 border border-sky-200 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide">
                          {pri}
                        </span>
                      ) : null}
                      {ownerOnly ? (
                        <span className="rounded-full bg-orange-50 text-orange-900 border border-orange-200 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide dark:bg-orange-950/40 dark:text-orange-200 dark:border-orange-800">
                          {t('geoAccionables.piloto.ownerOnlyBadge')}
                        </span>
                      ) : null}
                      <strong className="text-sm text-crece-ink dark:text-zinc-100">{item.title}</strong>
                    </div>
                    {item.result ? (
                      <p className="text-sm text-crece-muted leading-relaxed">
                        {ownerOnly
                          ? String(item.result)
                              .replace(t('geoAccionables.piloto.ownerOnlyNote'), '')
                              .replace(/Importante: esto lo tienes que hacer tú[\s\S]*?aplicarlo\./i, '')
                              .trim()
                          : item.result}
                      </p>
                    ) : null}
                    {ownerOnly ? (
                      <p className="mt-3 rounded-xl border border-orange-200 bg-orange-50 px-3 py-2.5 text-sm text-orange-950 dark:border-orange-800 dark:bg-orange-950/30 dark:text-orange-100">
                        <strong>{t('geoAccionables.piloto.ownerOnlyBadge')}.</strong>{' '}
                        {t('geoAccionables.piloto.ownerOnlyNote')}
                      </p>
                    ) : (
                      <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <button
                          type="button"
                          aria-pressed={mode === EXEC_PILOTO}
                          onClick={() =>
                            setModesByBatch((prev) => ({
                              ...prev,
                              [batch.id]: { ...(prev[batch.id] || {}), [item.id]: EXEC_PILOTO },
                            }))
                          }
                          className={`rounded-xl border px-3 py-2.5 text-sm font-semibold ${
                            mode === EXEC_PILOTO
                              ? 'border-crece-deep bg-crece-mint-soft text-crece-ink'
                              : 'border-black/12 dark:border-white/18 text-crece-muted bg-white dark:bg-zinc-900'
                          }`}
                        >
                          {t('geoAccionables.piloto.choicePiloto')}
                        </button>
                        <button
                          type="button"
                          aria-pressed={mode === EXEC_SELF}
                          onClick={() =>
                            setModesByBatch((prev) => ({
                              ...prev,
                              [batch.id]: { ...(prev[batch.id] || {}), [item.id]: EXEC_SELF },
                            }))
                          }
                          className={`rounded-xl border px-3 py-2.5 text-sm font-semibold ${
                            mode === EXEC_SELF
                              ? 'border-crece-deep bg-crece-mint-soft text-crece-ink'
                              : 'border-black/12 dark:border-white/18 text-crece-muted bg-white dark:bg-zinc-900'
                          }`}
                        >
                          {t('geoAccionables.piloto.choiceSelf')}
                        </button>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
              <button
                type="button"
                className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-crece-mint-hover disabled:opacity-60"
                disabled={savingId === batch.id || !(batch.items || []).length}
                onClick={() => onConfirm(batch)}
              >
                {savingId === batch.id
                  ? t('geoAccionables.piloto.saving')
                  : t('geoAccionables.piloto.confirmCta')}
              </button>
            </div>
            <p className="text-xs text-crece-muted">{t('geoAccionables.piloto.confirmNote')}</p>
          </article>
        )
      })}

      {recent.length ? (
        <div className="space-y-3">
          <h3 className="text-sm font-bold uppercase tracking-wide text-crece-muted">
            {t('geoAccionables.piloto.recentTitle')}
          </h3>
          {recent.slice(0, 5).map((batch) => (
            <article key={batch.id} className="crece-card p-4 sm:p-5 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
                  {t('geoAccionables.piloto.recentItem')}
                </p>
                <span className="rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 px-2.5 py-1 text-xs font-semibold">
                  {t('geoAccionables.piloto.statusConfirmed')}
                </span>
              </div>
              {batch.summary ? (
                <p className="text-sm text-crece-muted">
                  {t('geoAccionables.piloto.recentSummary', {
                    piloto: (batch.summary.piloto || []).length,
                    self: (batch.summary.self || []).length,
                  })}
                </p>
              ) : null}
              {(batch.summary?.admin_done || []).length ? (
                <div className="pt-1">
                  <p className="text-xs font-bold uppercase tracking-wide text-crece-muted mb-1">
                    {t('geoAccionables.piloto.executedTitle')}
                  </p>
                  <ul className="list-disc pl-5 text-sm text-crece-ink dark:text-zinc-100 space-y-1">
                    {batch.summary.admin_done.map((title) => (
                      <li key={title}>{title}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </article>
          ))}
        </div>
      ) : null}
    </section>
  )
}

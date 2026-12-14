import { useCallback, useEffect, useRef, useState } from 'react'
import { generateGeoBusinessOpportunities, getGeoBusinessOpportunities } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'
import { BusinessOpportunityCards } from '../pages/AdminGeoDigest.jsx'

const POLL_MS = 3000
const HOLD_MS = 240000

function fmtDate(iso, localeTag) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(localeTag || undefined, { dateStyle: 'medium', timeStyle: 'short' })
  } catch {
    return String(iso)
  }
}

export default function GeoBusinessOpportunitiesPanel() {
  const { t, localeTag } = useI18n()
  const tx = useCallback((k, vars) => t(`geoAccionables.opportunities.${k}`, vars), [t])
  const gd = useCallback((k, vars) => t(`adminTesting.geoDigest.${k}`, vars), [t])

  const [payload, setPayload] = useState(null)
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const holdUntilRef = useRef(0)
  const pollRef = useRef(null)

  const applyPayload = useCallback((data) => {
    setPayload(data || null)
    const running = Boolean(data?.running || data?.status === 'running')
    setGenerating(running)
    if (!running) holdUntilRef.current = 0
  }, [])

  const load = useCallback(async () => {
    try {
      const data = await getGeoBusinessOpportunities()
      applyPayload(data)
      setError('')
      return data
    } catch (e) {
      setError(e?.message || tx('error'))
      return null
    } finally {
      setLoading(false)
    }
  }, [applyPayload, tx])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    if (!generating) {
      if (pollRef.current) {
        window.clearInterval(pollRef.current)
        pollRef.current = null
      }
      return undefined
    }
    pollRef.current = window.setInterval(() => {
      if (holdUntilRef.current && Date.now() > holdUntilRef.current) {
        setGenerating(false)
        setError(tx('timeout'))
        return
      }
      load()
    }, POLL_MS)
    return () => {
      if (pollRef.current) {
        window.clearInterval(pollRef.current)
        pollRef.current = null
      }
    }
  }, [generating, load, tx])

  async function onGenerate() {
    setError('')
    setGenerating(true)
    holdUntilRef.current = Date.now() + HOLD_MS
    try {
      const data = await generateGeoBusinessOpportunities()
      applyPayload(data)
    } catch (e) {
      setGenerating(false)
      holdUntilRef.current = 0
      setError(e?.message || tx('error'))
    }
  }

  const items = (payload?.items || []).map((row, idx) => {
    if (row?.payload) return row
    return {
      id: row?.id || `opp-${idx}`,
      kind: 'opportunity',
      title: row?.title || '',
      payload: row,
      dismissed: false,
      done: false,
    }
  })
  const hasRun = Boolean(payload?.updated_at) || Boolean(payload?.status && payload.status !== 'idle')
  const emptyDone = payload?.status === 'done' && !items.length

  return (
    <div className="space-y-5">
      <section className="crece-card space-y-4 p-4 sm:p-6">
        <p className="text-sm text-crece-muted">{tx('intro')}</p>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={onGenerate}
            disabled={loading || generating}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
          >
            {hasRun ? tx('ctaAgain') : tx('cta')}
          </button>
          {payload?.updated_at ? (
            <span className="text-xs text-crece-muted">
              {tx('lastRun', { date: fmtDate(payload.updated_at, localeTag) })}
              {items.length ? ` · ${tx('count', { n: items.length })}` : ''}
            </span>
          ) : null}
        </div>
        {error || payload?.error_message ? (
          <p className="text-sm text-red-600 dark:text-red-300">{error || payload.error_message}</p>
        ) : null}
        {generating ? (
          <div className="space-y-1">
            <p className="text-sm font-medium text-crece-ink dark:text-zinc-100">{tx('generating')}</p>
            <p className="text-xs text-crece-muted">{tx('generatingHint')}</p>
          </div>
        ) : null}
      </section>

      {loading && !payload ? (
        <p className="text-sm text-crece-muted">{tx('loading')}</p>
      ) : !hasRun && !generating ? (
        <p className="text-sm text-crece-muted">{tx('empty')}</p>
      ) : emptyDone && !generating ? (
        <p className="text-sm text-crece-muted">{gd('emptyOpportunities')}</p>
      ) : items.length ? (
        <section className="crece-card p-4 sm:p-6">
          <BusinessOpportunityCards items={items} t={gd} showActions={false} />
        </section>
      ) : null}

      {Array.isArray(payload?.warnings) && payload.warnings.length && !generating ? (
        <ul className="text-xs text-crece-muted space-y-1">
          {payload.warnings.slice(0, 5).map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      ) : null}
    </div>
  )
}

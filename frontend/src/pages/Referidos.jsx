import { useEffect, useState } from 'react'
import { Navigate, useOutletContext } from 'react-router-dom'
import { getMyReferral } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'
import { referralDiscountSentence } from '../utils/referralCapture.js'

function money(cents, currency, localeTag) {
  if (cents == null) return '—'
  return new Intl.NumberFormat(localeTag, { style: 'currency', currency: currency || 'USD' }).format(Number(cents) / 100)
}

function buckets(rows, localeTag) {
  if (!rows?.length) return '0'
  return rows.map((row) => money(row.cents, row.currency, localeTag)).join(' · ')
}

export default function Referidos() {
  const { user } = useOutletContext() || {}
  const { t, localeTag } = useI18n()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!user?.is_referrer) return undefined
    let cancelled = false
    getMyReferral()
      .then((payload) => {
        if (!cancelled) setData(payload)
      })
      .catch((e) => {
        if (!cancelled) setError(e.message || t('referrals.loadError'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [user?.is_referrer, t])

  if (user && !user.is_referrer) {
    return <Navigate to="/perfil" replace />
  }

  const discount = referralDiscountSentence(t, data?.discount)
  const commissionLine =
    data?.commission_scope === 'every_renewal'
      ? t('referrals.commissionRenewal', { percent: data?.commission_percent ?? 0 })
      : t('referrals.commissionFirst', { percent: data?.commission_percent ?? 0 })

  async function copyLink() {
    if (!data?.link) return
    try {
      await navigator.clipboard.writeText(data.link)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className="w-full max-w-4xl mx-auto">
      <h1 className="text-2xl sm:text-3xl font-bold text-crece-ink tracking-tight mb-1">{t('referrals.title')}</h1>
      <p className="text-sm text-crece-muted mb-6 max-w-2xl">{t('referrals.intro')}</p>
      {loading ? <p className="text-sm text-crece-muted">…</p> : null}
      {error ? <p className="text-sm text-red-600 mb-4">{error}</p> : null}
      {data ? (
        <>
          {data.active ? null : (
            <p className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950 dark:border-amber-800/50 dark:bg-amber-950/40 dark:text-amber-100">
              {t('referrals.paused')}
            </p>
          )}
          <div className="crece-card p-5 mb-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-2">{t('referrals.link')}</p>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <code className="min-w-0 flex-1 break-all rounded-lg bg-black/5 px-3 py-2 text-sm dark:bg-white/10">{data.link}</code>
              <button
                type="button"
                onClick={copyLink}
                className="rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950"
              >
                {copied ? t('referrals.copied') : t('referrals.copy')}
              </button>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-3 mb-4">
            {[
              [t('referrals.clicks'), data.clicks],
              [t('referrals.signups'), data.signups],
              [t('referrals.sales'), data.sales],
            ].map(([label, value]) => (
              <div key={label} className="crece-card p-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted">{label}</p>
                <p className="mt-1 text-2xl font-bold text-crece-ink">{value}</p>
              </div>
            ))}
          </div>
          <div className="grid gap-3 sm:grid-cols-2 mb-6">
            <div className="crece-card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted">{t('referrals.pending')}</p>
              <p className="mt-1 text-lg font-semibold text-crece-ink">{buckets(data.commission_pending, localeTag)}</p>
            </div>
            <div className="crece-card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted">{t('referrals.paid')}</p>
              <p className="mt-1 text-lg font-semibold text-crece-ink">{buckets(data.commission_paid, localeTag)}</p>
            </div>
          </div>
          <div className="crece-card p-5 mb-6">
            <h2 className="text-sm font-semibold text-crece-ink mb-1">{t('referrals.discountTitle')}</h2>
            <p className="text-sm text-crece-muted">{discount || t('referrals.noDiscount')}</p>
            <p className="text-sm text-crece-muted mt-2">{commissionLine}</p>
          </div>
          <h2 className="text-sm font-semibold text-crece-ink mb-2">{t('referrals.salesTitle')}</h2>
          {data.sales_detail?.length ? (
            <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10">
              <table className="w-full text-sm">
                <thead className="text-left text-crece-muted">
                  <tr>
                    <th className="px-3 py-2 font-medium">{t('referrals.colDate')}</th>
                    <th className="px-3 py-2 font-medium">{t('referrals.colPlan')}</th>
                    <th className="px-3 py-2 font-medium">{t('referrals.colAmount')}</th>
                    <th className="px-3 py-2 font-medium">{t('referrals.colCommission')}</th>
                    <th className="px-3 py-2 font-medium">{t('referrals.colStatus')}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.sales_detail.map((sale, index) => (
                    <tr key={`${sale.created_at}-${index}`} className="border-t border-black/5 dark:border-white/10">
                      <td className="px-3 py-2">{sale.created_at ? new Date(sale.created_at).toLocaleString(localeTag) : '—'}</td>
                      <td className="px-3 py-2">{sale.source === 'apple' ? t('referrals.appleSale') : sale.plan_code || '—'}</td>
                      <td className="px-3 py-2">{sale.amount_cents == null ? '—' : money(sale.amount_cents, sale.currency, localeTag)}</td>
                      <td className="px-3 py-2">
                        {sale.commission_cents == null ? '—' : money(sale.commission_cents, sale.currency, localeTag)}
                      </td>
                      <td className="px-3 py-2">
                        {sale.status === 'paid'
                          ? t('referrals.statusPaid')
                          : sale.status === 'pending'
                            ? t('referrals.statusPending')
                            : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-crece-muted">{t('referrals.salesEmpty')}</p>
          )}
        </>
      ) : null}
    </div>
  )
}

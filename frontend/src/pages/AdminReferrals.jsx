import { useCallback, useEffect, useState } from 'react'
import { Link, Navigate, useOutletContext } from 'react-router-dom'
import {
  createAdminReferral,
  getAdminReferral,
  listAdminReferrals,
  markReferralCommissionPaid,
  searchReferralCandidates,
  updateAdminReferral,
} from '../api'

const EMPTY_FORM = {
  user_id: '',
  email: '',
  slug: '',
  active: true,
  discount_type: 'percentage',
  discount_percent: 10,
  discount_amount_cents: '',
  discount_duration: 'once',
  discount_duration_months: '',
  commission_percent: 20,
  commission_scope: 'first_payment',
  polar_discount_id: '',
  signup_plan: '',
}

function slugFromEmail(email) {
  const local = String(email || '').split('@')[0] || 'ref'
  const slug = local
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 32)
  return slug.length >= 2 ? slug : `ref-${slug || 'user'}`.slice(0, 32)
}

function money(cents, currency) {
  if (cents == null) return '—'
  return new Intl.NumberFormat('es-UY', { style: 'currency', currency: currency || 'USD' }).format(Number(cents) / 100)
}

function bucketText(rows) {
  if (!rows?.length) return '0'
  return rows.map((row) => money(row.cents, row.currency)).join(' · ')
}

function formFromReferral(row) {
  return {
    user_id: row.user_id,
    email: row.email,
    slug: row.slug,
    active: row.active,
    discount_type: row.discount_type || 'none',
    discount_percent: row.discount_percent ?? '',
    discount_amount_cents: row.discount_amount_cents ?? '',
    discount_duration: row.discount_duration || 'once',
    discount_duration_months: row.discount_duration_months ?? '',
    commission_percent: row.commission_percent ?? 0,
    commission_scope: row.commission_scope || 'first_payment',
    polar_discount_id: row.polar_discount_code || row.polar_discount_id || '',
    signup_plan: row.signup_plan || '',
  }
}

function payloadFromForm(form) {
  return {
    user_id: form.user_id,
    slug: form.slug,
    active: Boolean(form.active),
    discount_type: form.discount_type,
    discount_percent: form.discount_percent === '' ? 0 : Number(form.discount_percent),
    discount_amount_cents: form.discount_amount_cents === '' ? 0 : Number(form.discount_amount_cents),
    discount_duration: form.discount_duration,
    discount_duration_months: form.discount_duration_months === '' ? null : Number(form.discount_duration_months),
    commission_percent: Number(form.commission_percent || 0),
    commission_scope: form.commission_scope,
    polar_discount_id: String(form.polar_discount_id || '').trim() || null,
    signup_plan: form.signup_plan === 'cortesia' ? 'cortesia' : '',
  }
}

export default function AdminReferrals({ embedded = false }) {
  const { user } = useOutletContext() || {}
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [notice, setNotice] = useState('')
  const [query, setQuery] = useState('')
  const [candidates, setCandidates] = useState([])
  const [form, setForm] = useState(null)
  const [editingId, setEditingId] = useState(null)
  const [saving, setSaving] = useState(false)
  const [detail, setDetail] = useState(null)
  const [detailId, setDetailId] = useState(null)

  const load = useCallback(() => {
    setLoading(true)
    setError('')
    listAdminReferrals()
      .then((data) => setRows(data.referrals || []))
      .catch((e) => setError(e.message || 'No se pudieron cargar los referidos'))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    if (!user?.is_platform_admin) return
    load()
  }, [user?.is_platform_admin, load])

  if (user && !user.is_platform_admin) return <Navigate to="/dashboard" replace />

  function setField(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }))
  }

  async function onSearch(event) {
    event.preventDefault()
    setMessage('')
    try {
      const data = await searchReferralCandidates(query)
      setCandidates(data.users || [])
    } catch (e) {
      setError(e.message || 'No se pudo buscar')
    }
  }

  function startCreate(candidate) {
    setEditingId(null)
    setDetail(null)
    setDetailId(null)
    setForm({
      ...EMPTY_FORM,
      user_id: candidate.id,
      email: candidate.email,
      slug: slugFromEmail(candidate.email),
    })
  }

  function startEdit(row) {
    setEditingId(row.id)
    setForm(formFromReferral(row))
    setMessage('')
  }

  async function onSave(event) {
    event.preventDefault()
    if (!form) return
    setSaving(true)
    setError('')
    setMessage('')
    try {
      const body = payloadFromForm(form)
      const saved = editingId ? await updateAdminReferral(editingId, body) : await createAdminReferral(body)
      setForm(null)
      setEditingId(null)
      setNotice(saved.polar_warning || '')
      setMessage(saved.polar_warning ? '' : 'Guardado')
      load()
    } catch (e) {
      setError(e.message || 'No se pudo guardar')
    } finally {
      setSaving(false)
    }
  }

  async function openDetail(id) {
    if (detailId === id) {
      setDetailId(null)
      setDetail(null)
      return
    }
    setDetailId(id)
    setDetail(null)
    try {
      setDetail(await getAdminReferral(id))
    } catch (e) {
      setError(e.message || 'No se pudo abrir el referido')
    }
  }

  async function pay(commissionId) {
    try {
      await markReferralCommissionPaid(commissionId)
      if (detailId) setDetail(await getAdminReferral(detailId))
      load()
    } catch (e) {
      setError(e.message || 'No se pudo marcar como pagada')
    }
  }

  async function copy(text) {
    try {
      await navigator.clipboard.writeText(text)
      setMessage('Copiado')
    } catch {
      setMessage('')
    }
  }

  return (
    <div className={embedded ? '' : 'w-full max-w-6xl mx-auto'}>
      {embedded ? null : (
        <Link to="/perfil" className="text-sm text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100">
          ← Perfil
        </Link>
      )}
      {embedded ? null : <h1 className="mt-4 text-2xl sm:text-3xl font-bold text-crece-ink tracking-tight mb-1">Referidos</h1>}
      <p className="text-sm text-crece-muted mb-6 max-w-3xl">
        Elige un usuario que ya existe y conviértelo en referido. Tú defines el link, el descuento de su gente y la
        comisión. El pago de la comisión lo marcas aquí; no se transfiere solo.
      </p>
      {error ? <p className="mb-3 text-sm text-red-600">{error}</p> : null}
      {notice ? (
        <p className="mb-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950 dark:border-amber-800/50 dark:bg-amber-950/40 dark:text-amber-100">
          {notice}
        </p>
      ) : null}
      {message ? <p className="mb-3 text-sm text-crece-ink">{message}</p> : null}

      <form onSubmit={onSearch} className="mb-4 flex flex-col gap-2 sm:flex-row">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Busca por email o nombre"
          className="flex-1 rounded-xl border border-black/10 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-900"
        />
        <button type="submit" className="rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950">
          Buscar usuarios
        </button>
      </form>
      {candidates.length ? (
        <ul className="mb-6 divide-y divide-black/5 rounded-xl border border-black/10 dark:divide-white/10 dark:border-white/10">
          {candidates.map((candidate) => (
            <li key={candidate.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
              <span>
                {candidate.email}
                {candidate.name ? <span className="text-crece-muted"> · {candidate.name}</span> : null}
              </span>
              {candidate.is_referrer ? (
                <span className="text-crece-muted">Ya es referido</span>
              ) : (
                <button type="button" className="font-semibold text-crece-ink underline" onClick={() => startCreate(candidate)}>
                  Hacer referido
                </button>
              )}
            </li>
          ))}
        </ul>
      ) : null}

      {form ? (
        <form onSubmit={onSave} className="crece-card mb-6 grid gap-3 p-5 sm:grid-cols-2">
          <p className="sm:col-span-2 text-sm font-semibold text-crece-ink">{form.email}</p>
          <label className="text-sm">
            Link
            <input
              value={form.slug}
              onChange={(e) => setField('slug', e.target.value)}
              className="mt-1 w-full rounded-lg border border-black/10 px-3 py-2 dark:border-white/10 dark:bg-zinc-900"
            />
          </label>
          <label className="text-sm flex items-end gap-2">
            <input type="checkbox" checked={form.active} onChange={(e) => setField('active', e.target.checked)} />
            Activo
          </label>
          <label className="text-sm sm:col-span-2 flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={form.signup_plan === 'cortesia'}
              onChange={(e) => setField('signup_plan', e.target.checked ? 'cortesia' : '')}
            />
            <span>
              Quien se registre con este link entra con el plan Inicial incluido (1 marca, 10 prompts, ChatGPT, AI
              Overview y Gemini). El análisis no corre cada semana: lo lanzan a mano.
            </span>
          </label>
          <label className="text-sm">
            Descuento
            <select
              value={form.discount_type}
              onChange={(e) => setField('discount_type', e.target.value)}
              className="mt-1 w-full rounded-lg border border-black/10 px-3 py-2 dark:border-white/10 dark:bg-zinc-900"
            >
              <option value="none">Ninguno</option>
              <option value="percentage">Porcentaje</option>
              <option value="fixed_usd">Monto fijo USD</option>
            </select>
          </label>
          {form.discount_type === 'percentage' ? (
            <label className="text-sm">
              Porcentaje
              <input
                type="number"
                min="0"
                max="100"
                value={form.discount_percent}
                onChange={(e) => setField('discount_percent', e.target.value)}
                className="mt-1 w-full rounded-lg border border-black/10 px-3 py-2 dark:border-white/10 dark:bg-zinc-900"
              />
            </label>
          ) : null}
          {form.discount_type === 'fixed_usd' ? (
            <label className="text-sm">
              Centavos USD
              <input
                type="number"
                min="0"
                value={form.discount_amount_cents}
                onChange={(e) => setField('discount_amount_cents', e.target.value)}
                className="mt-1 w-full rounded-lg border border-black/10 px-3 py-2 dark:border-white/10 dark:bg-zinc-900"
              />
            </label>
          ) : null}
          <label className="text-sm">
            Duración del descuento
            <select
              value={form.discount_duration}
              onChange={(e) => setField('discount_duration', e.target.value)}
              className="mt-1 w-full rounded-lg border border-black/10 px-3 py-2 dark:border-white/10 dark:bg-zinc-900"
            >
              <option value="once">Primera factura</option>
              <option value="forever">Siempre</option>
              <option value="repeating">Por meses</option>
            </select>
          </label>
          {form.discount_duration === 'repeating' ? (
            <label className="text-sm">
              Meses
              <input
                type="number"
                min="1"
                max="36"
                value={form.discount_duration_months}
                onChange={(e) => setField('discount_duration_months', e.target.value)}
                className="mt-1 w-full rounded-lg border border-black/10 px-3 py-2 dark:border-white/10 dark:bg-zinc-900"
              />
            </label>
          ) : null}
          {form.discount_type !== 'none' ? (
            <label className="text-sm sm:col-span-2">
              Código del cupón en Polar
              <input
                value={form.polar_discount_id}
                onChange={(e) => setField('polar_discount_id', e.target.value)}
                placeholder="pacs20"
                className="mt-1 w-full rounded-lg border border-black/10 px-3 py-2 dark:border-white/10 dark:bg-zinc-900"
              />
              <span className="mt-1 block text-xs text-crece-muted">
                Pega el código del cupón, el mismo que ves en Polar. Con pacs20 alcanza. Si lo dejas vacío,
                intentamos crearlo.
              </span>
            </label>
          ) : null}
          <label className="text-sm">
            Comisión %
            <input
              type="number"
              min="0"
              max="100"
              value={form.commission_percent}
              onChange={(e) => setField('commission_percent', e.target.value)}
              className="mt-1 w-full rounded-lg border border-black/10 px-3 py-2 dark:border-white/10 dark:bg-zinc-900"
            />
          </label>
          <label className="text-sm">
            La comisión aplica a
            <select
              value={form.commission_scope}
              onChange={(e) => setField('commission_scope', e.target.value)}
              className="mt-1 w-full rounded-lg border border-black/10 px-3 py-2 dark:border-white/10 dark:bg-zinc-900"
            >
              <option value="first_payment">Solo la primera venta</option>
              <option value="every_renewal">Cada renovación</option>
            </select>
          </label>
          <div className="sm:col-span-2 flex gap-2">
            <button type="submit" disabled={saving} className="rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950 disabled:opacity-50">
              {saving ? 'Guardando…' : 'Guardar'}
            </button>
            <button type="button" className="rounded-xl border border-black/10 px-4 py-2 text-sm dark:border-white/15" onClick={() => setForm(null)}>
              Cancelar
            </button>
          </div>
        </form>
      ) : null}

      {loading ? <p className="text-sm text-crece-muted">Cargando…</p> : null}
      <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10">
        <table className="w-full text-sm">
          <thead className="text-left text-crece-muted">
            <tr>
              <th className="px-3 py-2 font-medium">Usuario</th>
              <th className="px-3 py-2 font-medium">Link</th>
              <th className="px-3 py-2 font-medium">Visitas</th>
              <th className="px-3 py-2 font-medium">Registros</th>
              <th className="px-3 py-2 font-medium">Ventas</th>
              <th className="px-3 py-2 font-medium">Pendiente</th>
              <th className="px-3 py-2 font-medium">Pagada</th>
              <th className="px-3 py-2 font-medium" />
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className="border-t border-black/5 align-top dark:border-white/10">
                <td className="px-3 py-2">
                  {row.email}
                  <div className="text-xs text-crece-muted">{row.active ? 'Activo' : 'En pausa'}</div>
                </td>
                <td className="px-3 py-2">
                  <button type="button" className="underline" onClick={() => copy(row.link)}>
                    {row.slug}
                  </button>
                  {row.signup_plan === 'cortesia' ? (
                    <div className="text-xs text-crece-muted">Inicial incluido, análisis manual</div>
                  ) : null}
                </td>
                <td className="px-3 py-2">{row.clicks}</td>
                <td className="px-3 py-2">{row.signups}</td>
                <td className="px-3 py-2">{row.sales}</td>
                <td className="px-3 py-2">{bucketText(row.commission_pending)}</td>
                <td className="px-3 py-2">{bucketText(row.commission_paid)}</td>
                <td className="px-3 py-2 whitespace-nowrap">
                  <button type="button" className="mr-3 underline" onClick={() => startEdit(row)}>
                    Editar
                  </button>
                  <button type="button" className="underline" onClick={() => openDetail(row.id)}>
                    {detailId === row.id ? 'Cerrar' : 'Detalle'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {detail ? (
        <div className="mt-6 grid gap-6 lg:grid-cols-2">
          <div>
            <h2 className="mb-2 text-sm font-semibold">Registros</h2>
            <ul className="text-sm">
              {(detail.registrations || []).map((item) => (
                <li key={item.user_id} className="border-b border-black/5 py-2 dark:border-white/10">
                  {item.email || item.user_id}
                  <span className="ml-2 text-crece-muted">{item.created_at ? new Date(item.created_at).toLocaleString('es-UY') : ''}</span>
                </li>
              ))}
              {!detail.registrations?.length ? <li className="text-crece-muted">Sin registros</li> : null}
            </ul>
          </div>
          <div>
            <h2 className="mb-2 text-sm font-semibold">Ventas</h2>
            <ul className="text-sm">
              {(detail.sales_detail || []).map((sale) => (
                <li key={sale.id} className="border-b border-black/5 py-2 dark:border-white/10">
                  <div>
                    {sale.email || '—'} · {sale.source === 'apple' ? 'App Store' : sale.plan_code || 'Polar'}
                  </div>
                  <div className="text-crece-muted">
                    {sale.amount_cents == null ? 'Sin monto' : money(sale.amount_cents, sale.currency)}
                    {sale.commission_cents == null ? '' : ` · comisión ${money(sale.commission_cents, sale.currency)}`}
                    {sale.status === 'pending' ? ' · pendiente' : ''}
                    {sale.status === 'paid' ? ' · pagada' : ''}
                  </div>
                  {sale.source === 'polar' && sale.status === 'pending' ? (
                    <button type="button" className="mt-1 underline" onClick={() => pay(sale.id)}>
                      Marcar pagada
                    </button>
                  ) : null}
                </li>
              ))}
              {!detail.sales_detail?.length ? <li className="text-crece-muted">Sin ventas</li> : null}
            </ul>
          </div>
        </div>
      ) : null}
    </div>
  )
}

import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { Link, Navigate, useOutletContext } from 'react-router-dom'
import {
  adminDeleteBrand,
  adminDeletePolarDiscount,
  adminDeleteUser,
  adminImpersonate,
  adminListPolarDiscounts,
  adminListUserBrands,
  adminSetUserPlan,
  getAdminKpis,
  getPosthogPublicConfig,
  listAdminUsers,
} from '../api'
import AdminReferrals from './AdminReferrals.jsx'
import LoadingQuipRotator from '../components/LoadingQuipRotator.jsx'
import {
  mergePosthogAdminConfig,
  posthogPersonUrl,
  posthogPersonsSearchUrl,
} from '../utils/posthogAdminLink.js'

const PLAN_OPTIONS = [
  { value: 'prueba', label: 'Prueba gratis' },
  { value: 'cortesia', label: 'Inicial incluido (manual)' },
  { value: 'inicial', label: 'Inicial' },
  { value: 'profesional', label: 'Profesional' },
  { value: 'agencia', label: 'Agencia' },
  { value: 'equipo', label: 'Equipo interno' },
  { value: 'admin', label: 'Admin' },
]

/** Orden de plan para columnas “mayor → menor” (agencia antes que profesional, etc.). */
const PLAN_SORT_RANK = { prueba: 0, cortesia: 1, inicial: 2, profesional: 3, agencia: 4, equipo: 5, admin: 6 }

const DEFAULT_USER_SORT = { key: 'last_activity_at', dir: 'desc' }

/** Oculto en Usuarios. Cambia a true para volver a mostrar el listado de cupones. */
const SHOW_POLAR_COUPONS = false

function compareIsoDatesNullsLast(aIso, bIso, dir) {
  const aMissing = !aIso
  const bMissing = !bIso
  if (aMissing && bMissing) return 0
  if (aMissing) return 1
  if (bMissing) return -1
  const ta = new Date(aIso).getTime()
  const tb = new Date(bIso).getTime()
  const aNa = Number.isNaN(ta)
  const bNa = Number.isNaN(tb)
  if (aNa && bNa) return 0
  if (aNa) return 1
  if (bNa) return -1
  return dir === 'desc' ? tb - ta : ta - tb
}

function compareUsersForSort(a, b, key, dir) {
  const sign = dir === 'asc' ? 1 : -1
  switch (key) {
    case 'email': {
      const va = (a.email || '').toLowerCase()
      const vb = (b.email || '').toLowerCase()
      if (va < vb) return -sign
      if (va > vb) return sign
      return 0
    }
    case 'created_at':
      return compareIsoDatesNullsLast(a.created_at, b.created_at, dir)
    case 'last_activity_at':
      return compareIsoDatesNullsLast(a.last_activity_at, b.last_activity_at, dir)
    case 'brand_count': {
      const va = typeof a.brand_count === 'number' ? a.brand_count : 0
      const vb = typeof b.brand_count === 'number' ? b.brand_count : 0
      return dir === 'desc' ? vb - va : va - vb
    }
    case 'plan_db': {
      const va = PLAN_SORT_RANK[(a.plan_db || 'inicial').toLowerCase()] ?? 1
      const vb = PLAN_SORT_RANK[(b.plan_db || 'inicial').toLowerCase()] ?? 1
      return dir === 'desc' ? vb - va : va - vb
    }
    default:
      return 0
  }
}

function formatAdminDateTime(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('es-UY', { dateStyle: 'short', timeStyle: 'short' })
}

export default function AdminUsers() {
  const { user } = useOutletContext() || {}
  const [rows, setRows] = useState([])
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [savingId, setSavingId] = useState(null)
  const [impersonatingId, setImpersonatingId] = useState(null)
  const [message, setMessage] = useState('')
  const [expandedUserId, setExpandedUserId] = useState(null)
  const [brandsByUser, setBrandsByUser] = useState({})
  const [brandsLoadingUserId, setBrandsLoadingUserId] = useState(null)
  const [deletingBrandId, setDeletingBrandId] = useState(null)
  const [deletingUserId, setDeletingUserId] = useState(null)
  const [kpis, setKpis] = useState(null)
  const [kpiLoading, setKpiLoading] = useState(true)
  const [kpiError, setKpiError] = useState('')
  const [polarCouponsOk, setPolarCouponsOk] = useState(null)
  const [polarDisc, setPolarDisc] = useState([])
  const [polarDiscLoading, setPolarDiscLoading] = useState(false)
  const [polarDiscErr, setPolarDiscErr] = useState('')
  const [deletingDiscountId, setDeletingDiscountId] = useState(null)
  const [userSort, setUserSort] = useState(DEFAULT_USER_SORT)
  const [posthogCfg, setPosthogCfg] = useState(null)
  const [tab, setTab] = useState(() => {
    try {
      return new URLSearchParams(window.location.search).get('tab') === 'referidos' ? 'referidos' : 'usuarios'
    } catch {
      return 'usuarios'
    }
  })

  function selectTab(id) {
    setTab(id)
    try {
      const url = new URL(window.location.href)
      if (id === 'usuarios') url.searchParams.delete('tab')
      else url.searchParams.set('tab', id)
      window.history.replaceState({}, '', url)
    } catch {
      /* noop */
    }
  }

  const sortedRows = useMemo(() => {
    if (!rows.length) return rows
    const { key, dir } = userSort
    return [...rows].sort((a, b) => {
      const c = compareUsersForSort(a, b, key, dir)
      if (c !== 0) return c
      return compareUsersForSort(a, b, 'email', 'asc')
    })
  }, [rows, userSort])

  const toggleUserSort = (key) => {
    setUserSort((prev) => {
      if (prev.key === key) {
        return { key, dir: prev.dir === 'desc' ? 'asc' : 'desc' }
      }
      return { key, dir: key === 'email' ? 'asc' : 'desc' }
    })
  }

  const loadKpis = useCallback(() => {
    setKpiLoading(true)
    setKpiError('')
    getAdminKpis()
      .then((d) => setKpis(d))
      .catch((e) => {
        setKpiError(e.message || 'No se pudieron cargar los KPIs')
        setKpis(null)
      })
      .finally(() => setKpiLoading(false))
  }, [])

  const load = useCallback(() => {
    setLoading(true)
    setError('')
    listAdminUsers(query)
      .then((d) => {
        setRows(d.users || [])
      })
      .catch((e) => {
        setError(e.message || 'Error al cargar usuarios')
        setRows([])
      })
      .finally(() => setLoading(false))
  }, [query])

  const loadPolarDiscounts = useCallback(() => {
    setPolarDiscLoading(true)
    setPolarDiscErr('')
    adminListPolarDiscounts({ page: 1, limit: 50 })
      .then((d) => {
        setPolarCouponsOk(true)
        setPolarDisc(d.items || [])
      })
      .catch((e) => {
        const msg = e.message || ''
        const http = e.status ? ` (HTTP ${e.status})` : ''
        if (/no está configurado|Polar no está|503/i.test(msg)) {
          setPolarCouponsOk(false)
          setPolarDisc([])
          setPolarDiscErr('')
        } else if (/invalid_token|expired|revoked|malformed|401|403/i.test(msg)) {
          setPolarCouponsOk(true)
          setPolarDisc([])
          setPolarDiscErr(
            `Token de Polar inválido o sin permisos${http}. En Polar → Developers: «New Token» con scopes discounts:read/write, pegá polar_oat_… en POLAR_ACCESS_TOKEN en Render y redeploy. Quitá POLAR_ORGANIZATION_ID si usás token polar_oat_*.`,
          )
        } else if (
          (!e.status && /failed to fetch|Sin respuesta del servidor/i.test(msg)) ||
          /Sin respuesta del servidor/i.test(msg)
        ) {
          setPolarCouponsOk(true)
          setPolarDisc([])
          setPolarDiscErr(
            'El API devolvió un error que el navegador no pudo leer (suele ser HTTP 500 sin CORS). En F12 → Red mirá el status de /auth/admin/polar/discounts: si es 500, revisá logs en Render; si es 502, renová POLAR_ACCESS_TOKEN (polar_oat_*, scopes discounts:read/write) y quitá POLAR_ORGANIZATION_ID con token de org.',
          )
        } else {
          setPolarCouponsOk(true)
          setPolarDisc([])
          setPolarDiscErr((msg || 'No se pudieron cargar los cupones') + http)
        }
      })
      .finally(() => setPolarDiscLoading(false))
  }, [])

  useEffect(() => {
    if (!user?.is_platform_admin) return
    getPosthogPublicConfig()
      .then((cfg) => setPosthogCfg(mergePosthogAdminConfig(cfg)))
      .catch(() =>
        setPosthogCfg(
          mergePosthogAdminConfig({
            host: import.meta.env.VITE_PUBLIC_POSTHOG_HOST,
            key: import.meta.env.VITE_PUBLIC_POSTHOG_KEY,
          }),
        ),
      )
  }, [user?.is_platform_admin])

  useEffect(() => {
    if (!user?.is_platform_admin) return
    load()
    loadKpis()
    if (SHOW_POLAR_COUPONS) loadPolarDiscounts()
  }, [user?.is_platform_admin, load, loadKpis, loadPolarDiscounts])

  const applySearch = (e) => {
    e?.preventDefault()
    setQuery(search.trim())
  }

  const removePolarDiscount = async (id) => {
    if (!id || !window.confirm('¿Eliminar este descuento en Polar? Los códigos dejarán de funcionar.')) return
    setDeletingDiscountId(id)
    setMessage('')
    try {
      await adminDeletePolarDiscount(id)
      setMessage('Descuento eliminado en Polar')
      loadPolarDiscounts()
    } catch (err) {
      alert(err.message || 'No se pudo eliminar')
    } finally {
      setDeletingDiscountId(null)
    }
  }

  const savePlan = async (row, newPlan) => {
    if (newPlan === row.plan_db) return
    setSavingId(row.id)
    setMessage('')
    try {
      const out = await adminSetUserPlan(row.id, newPlan)
      setRows((prev) =>
        prev.map((r) =>
          r.id === row.id
            ? {
                ...r,
                plan_db: out.plan_db,
                plan: out.plan_effective,
                plan_effective: out.plan_effective,
                plan_effective_name: out.plan_effective_name,
                platform_admin: out.platform_admin,
              }
            : r,
        ),
      )
      setMessage(`Plan actualizado: ${row.email}`)
      loadKpis()
    } catch (e) {
      alert(e.message || 'No se pudo guardar')
    } finally {
      setSavingId(null)
    }
  }

  const impersonate = async (userId) => {
    setImpersonatingId(userId)
    setMessage('')
    try {
      await adminImpersonate(userId)
      window.location.href = '/dashboard'
    } catch (e) {
      alert(e.message || 'Error')
    } finally {
      setImpersonatingId(null)
    }
  }

  const toggleBrandsPanel = async (userId) => {
    if (expandedUserId === userId) {
      setExpandedUserId(null)
      return
    }
    setExpandedUserId(userId)
    if (brandsByUser[userId]) return
    setBrandsLoadingUserId(userId)
    try {
      const d = await adminListUserBrands(userId)
      setBrandsByUser((prev) => ({ ...prev, [userId]: d.brands || [] }))
    } catch (e) {
      alert(e.message || 'No se pudieron cargar las marcas')
      setExpandedUserId(null)
    } finally {
      setBrandsLoadingUserId(null)
    }
  }

  const deleteUser = async (row) => {
    if (row.id === user?.id) return
    const extra =
      row.platform_admin === true
        ? '\n\nEs cuenta con privilegios de admin de plataforma (ADMIN_EMAILS o plan admin).'
        : ''
    if (
      !window.confirm(
        `¿Eliminar definitivamente la cuenta ${row.email}?\n\nSe borrarán todas sus marcas, análisis, prompts y facturas asociadas. No se puede deshacer.${extra}`,
      )
    ) {
      return
    }
    setDeletingUserId(row.id)
    setMessage('')
    try {
      await adminDeleteUser(row.id)
      setRows((prev) => prev.filter((r) => r.id !== row.id))
      setBrandsByUser((prev) => {
        const next = { ...prev }
        delete next[row.id]
        return next
      })
      if (expandedUserId === row.id) setExpandedUserId(null)
      setMessage(`Usuario eliminado: ${row.email}`)
      loadKpis()
    } catch (e) {
      alert(e.message || 'No se pudo eliminar el usuario')
    } finally {
      setDeletingUserId(null)
    }
  }

  const deleteBrandForUser = async (userId, brandId) => {
    if (
      !window.confirm(
        '¿Eliminar esta marca? Se borrarán análisis, prompts y datos asociados. No se puede deshacer.',
      )
    ) {
      return
    }
    setDeletingBrandId(brandId)
    setMessage('')
    try {
      await adminDeleteBrand(brandId)
      setBrandsByUser((prev) => ({
        ...prev,
        [userId]: (prev[userId] || []).filter((b) => b.id !== brandId),
      }))
      setRows((prev) =>
        prev.map((r) =>
          r.id === userId
            ? { ...r, brand_count: Math.max(0, (r.brand_count ?? 0) - 1) }
            : r,
        ),
      )
      setMessage('Marca eliminada')
      loadKpis()
    } catch (e) {
      alert(e.message || 'No se pudo borrar la marca')
    } finally {
      setDeletingBrandId(null)
    }
  }

  if (!user?.is_platform_admin) {
    return <Navigate to="/dashboard" replace />
  }

  return (
    <div className="w-full max-w-6xl mx-auto">
      <div className="flex flex-wrap items-center gap-3 mb-6">
        <Link to="/perfil" className="text-sm text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100">
          ← Perfil
        </Link>
      </div>

      <h1 className="text-2xl sm:text-3xl font-bold text-crece-ink tracking-tight mb-1">Usuarios y planes</h1>
      <div className="mb-5 flex flex-wrap gap-1 rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-1 w-fit" role="tablist">
        {[
          { id: 'usuarios', label: 'Usuarios' },
          { id: 'referidos', label: 'Referidos' },
        ].map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => selectTab(item.id)}
            className={`rounded-lg px-3 py-1.5 text-sm font-semibold ${
              tab === item.id ? 'bg-crece-mint text-zinc-950' : 'text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100'
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
      {tab === 'referidos' ? <AdminReferrals embedded /> : null}
      {tab === 'usuarios' ? (
      <>
      <p className="text-sm text-crece-muted mb-4 max-w-3xl">
        Listado de cuentas y <strong>plan en la base</strong> (inicial / profesional / agencia / equipo interno / admin). Si el
        correo está en{' '}
        <code className="text-xs bg-black/5 dark:bg-white/10 px-1 rounded">ADMIN_EMAILS</code>, la app puede aplicar
        privilegios de admin aunque en BD figure otro plan. <strong>Última actividad</strong>: último evento de
        auditoría con ese usuario como actor (login, análisis manuales, etc.); no cuenta análisis automáticos del
        cron. Si solo hubo autos, queda vacío. <strong>Fuente registro</strong>: UTM si existía al
        registrarse; si no, canal inferido (Google / Email) desde auditoría o perfil. <strong>PostHog</strong>:{' '}
        <code className="text-xs bg-black/5 dark:bg-white/10 px-1 rounded">distinct_id = id</code> del usuario (válido
        para cuentas viejas si ya tenían sesión identificada).
      </p>
      {posthogCfg && !mergePosthogAdminConfig(posthogCfg).project_id ? (
        <p className="text-xs text-amber-800 dark:text-amber-200/90 bg-amber-500/15 rounded-lg px-3 py-2 mb-4 max-w-3xl">
          PostHog: agregá el ID numérico del proyecto en PostHog (
          <code className="text-[10px]">…/project/12345/…</code>):{' '}
          <code className="text-[10px]">PUBLIC_POSTHOG_PROJECT_ID</code> en la raíz del repo o{' '}
          <code className="text-[10px]">VITE_PUBLIC_POSTHOG_PROJECT_ID</code> en{' '}
          <code className="text-[10px]">frontend/.env</code>, y reiniciá backend + Vite.
        </p>
      ) : null}

      {kpiError ? (
        <p className="text-sm text-red-600 dark:text-red-400 mb-3">{kpiError}</p>
      ) : null}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-8 gap-3 mb-4">
        {[
          { label: 'Usuarios registrados', value: kpis?.total_users },
          { label: 'Marcas activas (cron)', value: kpis?.active_brands_weekly_cron },
          { label: 'Plan prueba (BD)', value: kpis?.plan_prueba },
          { label: 'Inicial incluido (BD)', value: kpis?.plan_cortesia },
          { label: 'Plan inicial (BD)', value: kpis?.plan_inicial },
          { label: 'Plan profesional (BD)', value: kpis?.plan_profesional },
          { label: 'Plan agencia (BD)', value: kpis?.plan_agencia },
          { label: 'Plan equipo (BD)', value: kpis?.plan_equipo },
          { label: 'Marcas', value: kpis?.total_brands },
        ].map((k) => (
          <div
            key={k.label}
            className="rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 px-3 py-3 shadow-sm"
          >
            <p className="text-[11px] font-semibold uppercase tracking-wide text-crece-muted leading-tight">
              {k.label}
            </p>
            <p className="mt-1 text-2xl font-bold tabular-nums text-crece-ink dark:text-zinc-100">
              {kpiLoading ? '…' : typeof k.value === 'number' ? k.value.toLocaleString('es') : '—'}
            </p>
          </div>
        ))}
      </div>
      {!kpiLoading && kpis?.active_brands_weekly_cron_note ? (
        <p className="text-[11px] text-crece-muted mb-4 max-w-4xl">{kpis.active_brands_weekly_cron_note}</p>
      ) : null}

      <form onSubmit={applySearch} className="flex flex-wrap gap-2 mb-4">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filtrar por email (vacío = todos, máx. 500)"
          className="flex-1 min-w-[14rem] rounded-xl border border-black/10 dark:border-white/15 dark:bg-zinc-900 px-3 py-2 text-sm"
        />
        <button
          type="submit"
          className="rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950"
        >
          Buscar
        </button>
        <button
          type="button"
          onClick={() => {
            load()
            loadKpis()
            if (SHOW_POLAR_COUPONS) loadPolarDiscounts()
          }}
          className="rounded-xl border border-black/10 dark:border-white/15 px-4 py-2 text-sm font-medium text-crece-ink dark:text-zinc-100"
        >
          Actualizar
        </button>
      </form>

      {SHOW_POLAR_COUPONS ? (
      <section
        className="mb-8 rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-4 sm:p-5 shadow-sm"
        aria-labelledby="polar-coupons-heading"
      >
        <h2 id="polar-coupons-heading" className="text-lg font-bold text-crece-ink dark:text-zinc-100 mb-1">
          Cupones Polar activos
        </h2>
        <p className="text-sm text-crece-muted mb-4 max-w-3xl">
          Descuentos con <strong>código</strong> vigentes en Polar (dentro de fechas y con canjes disponibles). Los
          usuarios pueden ingresarlos en el checkout embebido (Pagos). Para crear o editar cupones usá el panel de
          Polar. En el servidor alcanza con{' '}
          <code className="text-xs bg-black/5 dark:bg-white/10 px-1 rounded">POLAR_ACCESS_TOKEN</code> con scope{' '}
          <code className="text-xs bg-black/5 dark:bg-white/10 px-1 rounded">discounts:read</code>.
        </p>
        {polarCouponsOk === false ? (
          <p className="text-sm text-crece-muted">
            Polar no está disponible: falta <code className="text-xs bg-black/5 dark:bg-white/10 px-1 rounded">
              POLAR_ACCESS_TOKEN
            </code>{' '}
            en el entorno del servidor (p. ej. Render). Si ya lo cargaste, redeploy o revisá que no quede en blanco.
          </p>
        ) : null}
        {polarDiscErr ? <p className="text-sm text-red-600 dark:text-red-400 mb-3">{polarDiscErr}</p> : null}
        {polarCouponsOk === true ? (
          polarDiscLoading ? (
            <LoadingQuipRotator className="text-sm text-crece-muted" intervalMs={2800} />
          ) : polarDisc.length === 0 ? (
            <p className="text-sm text-crece-muted">No hay cupones activos en Polar.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-black/10 dark:border-white/10 text-xs uppercase tracking-wide text-crece-muted">
                    <th className="py-2 pr-2 font-semibold">Código</th>
                    <th className="py-2 pr-2 font-semibold">Nombre</th>
                    <th className="py-2 pr-2 font-semibold">Tipo / valor</th>
                    <th className="py-2 pr-2 font-semibold">Duración</th>
                    <th className="py-2 pr-2 font-semibold">Canjes</th>
                    <th className="py-2 font-semibold w-24">Acción</th>
                  </tr>
                </thead>
                <tbody>
                  {polarDisc.map((d) => (
                    <tr key={d.id} className="border-b border-black/5 dark:border-white/10">
                      <td className="py-2 pr-2 font-mono text-xs">{d.code || '—'}</td>
                      <td className="py-2 pr-2">{d.name || '—'}</td>
                      <td className="py-2 pr-2 text-crece-muted">
                        {d.type === 'percentage' && typeof d.basis_points === 'number'
                          ? `${(d.basis_points / 100).toLocaleString('es-UY', { maximumFractionDigits: 2 })}%`
                          : d.type === 'fixed' && d.amounts && typeof d.amounts.usd === 'number'
                            ? `USD ${(d.amounts.usd / 100).toFixed(2)}`
                            : d.type && d.type !== 'percentage' && d.type !== 'fixed'
                              ? String(d.type)
                              : '—'}
                      </td>
                      <td className="py-2 pr-2 capitalize text-crece-muted">{d.duration || '—'}</td>
                      <td className="py-2 pr-2 tabular-nums text-crece-muted">
                        {typeof d.redemptions_count === 'number' ? d.redemptions_count : '—'}
                        {typeof d.max_redemptions === 'number' ? ` / ${d.max_redemptions}` : ''}
                      </td>
                      <td className="py-2">
                        <button
                          type="button"
                          disabled={deletingDiscountId === d.id}
                          onClick={() => removePolarDiscount(d.id)}
                          className="text-xs font-semibold text-red-700 hover:underline dark:text-red-400 disabled:opacity-40"
                        >
                          {deletingDiscountId === d.id ? '…' : 'Eliminar'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : polarCouponsOk === null && polarDiscLoading ? (
          <LoadingQuipRotator className="text-sm text-crece-muted" intervalMs={2800} />
        ) : null}
      </section>
      ) : null}

      {message ? (
        <p className="text-sm text-emerald-700 dark:text-emerald-400 mb-3" role="status">
          {message}
        </p>
      ) : null}
      {error ? <p className="text-sm text-red-600 dark:text-red-400 mb-4">{error}</p> : null}
      {loading ? <LoadingQuipRotator className="text-crece-muted text-sm" intervalMs={3000} /> : null}

      {!loading && !error && (
        <div className="overflow-x-auto rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-black/10 dark:border-white/10 text-xs uppercase tracking-wide text-crece-muted">
                <AdminUsersSortTh
                  label="Email"
                  sortKey="email"
                  userSort={userSort}
                  onSort={toggleUserSort}
                  className="px-3 py-3 font-semibold text-left"
                />
                <AdminUsersSortTh
                  label="Registro"
                  sortKey="created_at"
                  userSort={userSort}
                  onSort={toggleUserSort}
                  className="px-3 py-3 font-semibold whitespace-nowrap text-left"
                />
                <AdminUsersSortTh
                  label="Última actividad"
                  sortKey="last_activity_at"
                  userSort={userSort}
                  onSort={toggleUserSort}
                  className="px-3 py-3 font-semibold whitespace-nowrap text-left"
                />
                <AdminUsersSortTh
                  label="Marcas"
                  sortKey="brand_count"
                  userSort={userSort}
                  onSort={toggleUserSort}
                  className="px-3 py-3 font-semibold text-right"
                  align="right"
                />
                <AdminUsersSortTh
                  label="Plan en BD"
                  sortKey="plan_db"
                  userSort={userSort}
                  onSort={toggleUserSort}
                  className="px-3 py-3 font-semibold text-left"
                />
                <th className="px-3 py-3 font-semibold text-left whitespace-nowrap">Fuente registro</th>
                <th className="px-3 py-3 font-semibold text-left whitespace-nowrap">PostHog</th>
                <th className="px-3 py-3 font-semibold w-40">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {sortedRows.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-3 py-8 text-center text-crece-muted">
                    No hay usuarios para este filtro.
                  </td>
                </tr>
              ) : (
                sortedRows.map((u) => (
                  <Fragment key={u.id}>
                    <UserPlanRow
                      u={u}
                      posthogCfg={posthogCfg}
                      currentUserId={user?.id}
                      saving={savingId === u.id}
                      impersonating={impersonatingId === u.id}
                      deletingUser={deletingUserId === u.id}
                      brandsExpanded={expandedUserId === u.id}
                      brandsLoading={brandsLoadingUserId === u.id}
                      onSave={(plan) => savePlan(u, plan)}
                      onImpersonate={() => impersonate(u.id)}
                      onToggleBrands={() => toggleBrandsPanel(u.id)}
                      onDeleteUser={() => deleteUser(u)}
                    />
                    {expandedUserId === u.id ? (
                      <tr className="border-b border-black/5 dark:border-white/10 bg-black/[0.02] dark:bg-white/[0.03]">
                        <td colSpan={8} className="px-3 py-3 align-top">
                          <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-2">
                            Marcas de {u.email}
                          </p>
                          {brandsLoadingUserId === u.id ? (
                            <LoadingQuipRotator className="text-sm text-crece-muted" intervalMs={2800} />
                          ) : (brandsByUser[u.id] || []).length === 0 ? (
                            <p className="text-sm text-crece-muted">Sin marcas.</p>
                          ) : (
                            <ul className="space-y-2 text-sm">
                              {(brandsByUser[u.id] || []).map((b) => (
                                <li
                                  key={b.id}
                                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-black/10 dark:border-white/10 px-3 py-2"
                                >
                                  <div className="min-w-0">
                                    <span className="font-medium text-crece-ink dark:text-zinc-100 break-all">
                                      {b.url}
                                    </span>
                                    <span className="ml-2 text-crece-muted">
                                      {b.country_iso}
                                      {typeof b.scan_count === 'number'
                                        ? ` · ${b.scan_count} análisis`
                                        : ''}
                                    </span>
                                  </div>
                                  <button
                                    type="button"
                                    disabled={deletingBrandId === b.id}
                                    onClick={() => deleteBrandForUser(u.id, b.id)}
                                    className="shrink-0 rounded-lg border border-red-300 bg-red-50 px-2 py-1 text-xs font-semibold text-red-800 hover:bg-red-100 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200 dark:hover:bg-red-950/70 disabled:opacity-40"
                                  >
                                    {deletingBrandId === b.id ? 'Borrando…' : 'Borrar marca'}
                                  </button>
                                </li>
                              ))}
                            </ul>
                          )}
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}
      </>
      ) : null}
    </div>
  )
}

function AdminUsersSortTh({ label, sortKey, userSort, onSort, className, align }) {
  const active = userSort.key === sortKey
  const dir = userSort.dir
  const ariaSort = active ? (dir === 'asc' ? 'ascending' : 'descending') : 'none'
  const hint = active ? (dir === 'desc' ? ' (mayor a menor)' : ' (menor a mayor)') : ''
  return (
    <th scope="col" className={className} aria-sort={ariaSort}>
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        title={`Ordenar por ${label}${hint}`}
        className={`inline-flex max-w-full items-center gap-1 rounded-md -mx-1 px-1 py-0.5 text-left uppercase tracking-wide hover:bg-black/[0.06] dark:hover:bg-white/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-crece-mint/80 ${active ? 'text-crece-ink dark:text-zinc-100 font-bold' : 'font-semibold'} ${align === 'right' ? 'ml-auto w-full justify-end' : ''}`}
      >
        <span>{label}</span>
        {active ? (
          <span className="tabular-nums text-[10px] opacity-80" aria-hidden>
            {dir === 'desc' ? '↓' : '↑'}
          </span>
        ) : (
          <span className="text-[10px] opacity-40" aria-hidden>
            ↕
          </span>
        )}
      </button>
    </th>
  )
}

function PosthogUserLink({ user, posthogCfg }) {
  const cfg = mergePosthogAdminConfig(posthogCfg)
  const personUrl = posthogPersonUrl(cfg, user)
  const emailSearchUrl = posthogPersonsSearchUrl(cfg, user?.email)
  const personsListUrl = posthogPersonsSearchUrl(cfg, user?.id)
  if (!cfg?.project_id) {
    return (
      <span
        className="text-[10px] text-crece-muted leading-snug"
        title="Agregá PUBLIC_POSTHOG_PROJECT_ID en .env del backend o VITE_PUBLIC_POSTHOG_PROJECT_ID en frontend/.env (número en la URL …/project/12345/… en PostHog)"
      >
        Sin project ID
      </span>
    )
  }
  return (
    <div className="flex flex-col gap-0.5">
      {personUrl ? (
        <a
          href={personUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="text-xs font-semibold text-crece-mint-hover hover:underline whitespace-nowrap"
          title={`Perfil por distinct_id (users.id): ${user.id}`}
        >
          Perfil ↗
        </a>
      ) : null}
      {personsListUrl ? (
        <a
          href={personsListUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="text-[10px] text-crece-muted hover:text-crece-ink dark:hover:text-zinc-200 hover:underline"
          title="Búsqueda por UUID en Persons"
        >
          buscar id
        </a>
      ) : null}
      {emailSearchUrl ? (
        <a
          href={emailSearchUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="text-[10px] text-crece-muted hover:text-crece-ink dark:hover:text-zinc-200 hover:underline"
          title="Búsqueda por email (signup antes de identify con UUID)"
        >
          buscar email
        </a>
      ) : null}
    </div>
  )
}

function UserPlanRow({
  u,
  posthogCfg,
  currentUserId,
  saving,
  impersonating,
  deletingUser,
  brandsExpanded,
  brandsLoading,
  onSave,
  onImpersonate,
  onToggleBrands,
  onDeleteUser,
}) {
  const [selected, setSelected] = useState(u.plan_db || 'inicial')

  useEffect(() => {
    setSelected(u.plan_db || 'inicial')
  }, [u.id, u.plan_db])

  const dirty = selected !== (u.plan_db || 'inicial')
  const isSelf = currentUserId && u.id === currentUserId

  return (
    <tr className="border-b border-black/5 dark:border-white/10 last:border-0">
      <td className="px-3 py-2.5 align-middle">
        <span className="font-medium text-crece-ink dark:text-zinc-100 break-all">{u.email}</span>
        {u.platform_admin ? (
          <span className="ml-2 text-[10px] font-bold uppercase text-amber-700 dark:text-amber-400">Admin plataforma</span>
        ) : null}
      </td>
      <td className="px-3 py-2.5 align-middle text-crece-muted whitespace-nowrap text-xs">
        {formatAdminDateTime(u.created_at)}
      </td>
      <td className="px-3 py-2.5 align-middle text-crece-muted whitespace-nowrap text-xs">
        {formatAdminDateTime(u.last_activity_at)}
      </td>
      <td className="px-3 py-2.5 align-middle text-right tabular-nums font-medium text-crece-ink dark:text-zinc-100">
        {typeof u.brand_count === 'number' ? u.brand_count : '—'}
      </td>
      <td className="px-3 py-2.5 align-middle">
        <select
          value={selected}
          onChange={(e) => setSelected(e.target.value)}
          disabled={saving}
          className="w-full max-w-[11rem] rounded-lg border border-black/10 dark:border-white/15 dark:bg-zinc-950 px-2 py-1.5 text-sm"
        >
          {PLAN_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </td>
      <td className="px-3 py-2.5 align-middle text-xs text-crece-muted max-w-[200px]">
        <span className="font-medium text-crece-ink dark:text-zinc-200">
          {u.signup_source_display || u.signup_channel || '—'}
        </span>
        {u.signup_utm_source && u.signup_channel ? (
          <span className="block text-[10px] text-crece-muted mt-0.5">
            utm: {[u.signup_utm_source, u.signup_utm_medium, u.signup_utm_campaign].filter(Boolean).join(' / ')}
          </span>
        ) : null}
      </td>
      <td className="px-3 py-2.5 align-middle">
        <PosthogUserLink user={u} posthogCfg={posthogCfg} />
      </td>
      <td className="px-3 py-2.5 align-middle">
        <div className="flex flex-col gap-1.5">
          <button
            type="button"
            disabled={!dirty || saving}
            onClick={() => onSave(selected)}
            className="rounded-lg bg-amber-500 px-2 py-1.5 text-xs font-semibold text-amber-950 disabled:opacity-40 disabled:cursor-not-allowed"
          >
            {saving ? 'Guardando…' : 'Guardar plan'}
          </button>
          <button
            type="button"
            disabled={impersonating}
            onClick={onImpersonate}
            className="text-left text-xs font-semibold text-crece-muted hover:text-crece-ink dark:hover:text-zinc-200"
          >
            {impersonating ? '…' : 'Entrar como…'}
          </button>
          <button
            type="button"
            disabled={brandsLoading}
            onClick={onToggleBrands}
            className="text-left text-xs font-semibold text-emerald-700 dark:text-emerald-400 hover:underline"
          >
            {brandsLoading ? 'Cargando marcas…' : brandsExpanded ? 'Ocultar marcas' : 'Marcas (borrar duplicados)'}
          </button>
          <button
            type="button"
            disabled={isSelf || deletingUser}
            title={isSelf ? 'No podés eliminar tu propia cuenta' : undefined}
            onClick={onDeleteUser}
            className="text-left text-xs font-semibold text-red-700 hover:text-red-900 disabled:cursor-not-allowed disabled:opacity-40 dark:text-red-400 dark:hover:text-red-300"
          >
            {deletingUser ? 'Eliminando…' : 'Eliminar usuario'}
          </button>
        </div>
      </td>
    </tr>
  )
}

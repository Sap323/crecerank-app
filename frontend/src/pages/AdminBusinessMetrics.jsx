import { useEffect, useMemo, useState } from 'react'
import { adminBusinessMetrics, adminBusinessMetricsLive } from '../api'
import { buildSignupSources } from '../utils/signupSources'

const USER_PAGE_SIZE = 20

const RANGES = [
  { id: 'today', label: 'Hoy' },
  { id: 'yesterday', label: 'Ayer' },
  { id: '7d', label: '7 días' },
  { id: '30d', label: '30 días' },
  { id: '90d', label: '90 días' },
]

const BILLING_STEPS = [
  ['signup_completed', 'Registro completado'],
  ['brand_created', 'Crean marca'],
  ['billing_page_viewed', 'Abren página de pagos'],
  ['billing_purchase_clicked', 'Click en Suscribirte'],
  ['billing_checkout_started', 'Abren checkout Polar'],
  ['billing_checkout_success', 'Pago exitoso'],
]

function initialRange() {
  try {
    const value = new URLSearchParams(window.location.search).get('range')
    return RANGES.some((item) => item.id === value) ? value : '30d'
  } catch {
    return '30d'
  }
}

function formatNumber(value) {
  return new Intl.NumberFormat('es-AR').format(Number(value) || 0)
}

function formatPercent(ratio) {
  if (ratio == null || Number.isNaN(Number(ratio))) return '—'
  return `${Math.round(Number(ratio) * 1000) / 10}%`
}

function formatMoney(cents) {
  return new Intl.NumberFormat('es-AR', { style: 'currency', currency: 'USD' }).format((Number(cents) || 0) / 100)
}

function formatDate(iso) {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return String(iso).slice(0, 16)
  return date.toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short' })
}

const DAY_MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']

function formatDay(iso) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''))
  if (!match) return String(iso || '')
  return `${Number(match[3])} ${DAY_MONTHS[Number(match[2]) - 1] || match[2]}`
}

function relativeTime(iso) {
  if (!iso) return '—'
  const then = new Date(iso).getTime()
  if (Number.isNaN(then)) return '—'
  const minutes = Math.round((Date.now() - then) / 60000)
  if (minutes < 1) return 'ahora'
  if (minutes < 60) return `hace ${minutes} min`
  const hours = Math.round(minutes / 60)
  if (hours < 48) return `hace ${hours} h`
  const days = Math.round(hours / 24)
  return `hace ${days} días`
}

function Card({ children }) {
  return (
    <div className="rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-4 shadow-sm">
      {children}
    </div>
  )
}

function Spark({ series, pick, color, formatValue = formatNumber }) {
  const [hover, setHover] = useState(null)
  const rows = (series || []).map((row) => {
    const value = Number(pick(row)) || 0
    return { date: row.date, value, label: formatDay(row.date), text: formatValue(value) }
  })
  const max = Math.max(1, ...rows.map((row) => row.value))
  if (!rows.length) return null
  const active = hover == null ? null : rows[hover]
  return (
    <div className="relative mt-3">
      {active ? (
        <div
          role="tooltip"
          className="pointer-events-none absolute bottom-full z-10 mb-1 -translate-x-1/2 whitespace-nowrap rounded-lg border border-black/10 bg-white px-2 py-1 text-xs shadow-sm dark:border-white/15 dark:bg-zinc-800"
          style={{ left: `${((hover + 0.5) / rows.length) * 100}%` }}
        >
          <span className="font-medium text-crece-ink dark:text-zinc-100">{active.label}</span>
          <span className="ml-2 tabular-nums text-crece-muted">{active.text}</span>
        </div>
      ) : null}
      <div className="flex h-12 items-end gap-px">
        {rows.map((row, index) => (
          <button
            key={row.date || index}
            type="button"
            aria-label={`${row.label}: ${row.text}`}
            className="flex h-full min-w-0 flex-1 items-end rounded-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-crece-mint"
            onMouseEnter={() => setHover(index)}
            onMouseLeave={() => setHover(null)}
            onFocus={() => setHover(index)}
            onBlur={() => setHover(null)}
          >
            {row.value > 0 ? (
              <span
                className="block w-full rounded-sm"
                style={{
                  height: `${Math.max(8, (row.value / max) * 100)}%`,
                  background: color,
                  opacity: hover === index ? 1 : 0.85,
                }}
              />
            ) : null}
          </button>
        ))}
      </div>
    </div>
  )
}

function MetricCard({ label, value, sub, series, pick, color, formatValue }) {
  return (
    <Card>
      <p className="text-sm text-crece-muted">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums text-crece-ink dark:text-zinc-100">{value}</p>
      {sub ? <p className="mt-1 text-xs text-crece-muted">{sub}</p> : null}
      <Spark series={series} pick={pick} color={color} formatValue={formatValue} />
    </Card>
  )
}

function Kpi({ label, value, sub }) {
  return (
    <Card>
      <p className="text-sm text-crece-muted">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums text-crece-ink dark:text-zinc-100">{value}</p>
      {sub ? <p className="mt-1 text-xs text-crece-muted">{sub}</p> : null}
    </Card>
  )
}

function Group({ children }) {
  return <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-crece-muted">{children}</h2>
}

function Funnel({ stages }) {
  const first = stages.find((stage) => stage.value != null)?.value || 0
  return (
    <ol className="space-y-2">
      {stages.map((stage, index) => {
        const prev = index === 0 ? null : stages[index - 1].value
        const width =
          stage.value == null || !first || stage.value <= 0
            ? 0
            : Math.max(4, Math.round((stage.value / first) * 100))
        const step =
          prev == null || stage.value == null || !prev ? null : stage.value / prev
        return (
          <li key={stage.label}>
            <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
              <span className="text-crece-ink dark:text-zinc-100">{stage.label}</span>
              <span className="tabular-nums text-crece-muted">
                {stage.value == null ? '—' : formatNumber(stage.value)}
                {step != null ? ` · ${formatPercent(step)}` : ''}
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-black/5 dark:bg-white/10">
              {width > 0 ? (
                <div className="h-full rounded-full bg-crece-mint" style={{ width: `${width}%` }} />
              ) : null}
            </div>
            {stage.note ? <p className="mt-1 text-[11px] text-crece-muted">{stage.note}</p> : null}
          </li>
        )
      })}
    </ol>
  )
}

function eventCount(events, name) {
  const row = (events || []).find((item) => item.event === name)
  return row ? Number(row.count) || 0 : 0
}

export default function AdminBusinessMetrics() {
  const [range, setRange] = useState(initialRange)
  const [data, setData] = useState(null)
  const [live, setLive] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [userPage, setUserPage] = useState(0)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    setLive(null)
    adminBusinessMetrics({ range })
      .then((payload) => {
        if (!cancelled) {
          setData(payload)
          setUserPage(0)
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'No se pudieron cargar las métricas')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    adminBusinessMetricsLive({ range })
      .then((payload) => {
        if (!cancelled) setLive(payload)
      })
      .catch(() => {
        if (!cancelled) setLive({ configured: false, error: 'No se pudo consultar PostHog' })
      })
    return () => {
      cancelled = true
    }
  }, [range])

  const chooseRange = (next) => {
    setRange(next)
    try {
      const url = new URL(window.location.href)
      url.searchParams.set('tab', 'metrics')
      if (next === '30d') url.searchParams.delete('range')
      else url.searchParams.set('range', next)
      window.history.replaceState({}, '', url)
    } catch {
      /* noop */
    }
  }

  const kpis = data?.kpis || {}
  const series = data?.series || []
  const polarSeries = data?.polar?.series || []
  const country = data?.country || []
  const maxCountry = Math.max(1, ...country.map((row) => row.count))
  const paid = data?.polar?.paid_orders || 0
  const billingStages = BILLING_STEPS.map(([key, label]) => ({
    label,
    value: live?.billing ? Number(live.billing[key]) || 0 : data ? eventCount(data.posthog_events, key) : null,
    note: live?.billing ? 'PostHog · personas distintas' : 'Eventos sincronizados',
  }))
  if (billingStages.length) {
    const last = billingStages[billingStages.length - 1]
    const posthogPaid = last.value
    last.value = live?.billing ? Math.max(posthogPaid || 0, paid) : data ? Math.max(posthogPaid || 0, paid) : null
    last.note = paid ? 'Polar · primeros pagos, sin renovaciones' : last.note
  }
  const productStages = [
    {
      label: 'Visitantes nuevos',
      value: live?.product ? live.product.app_users : null,
      note: 'PostHog · personas nuevas',
    },
    { label: 'Se registran', value: data ? data.product?.registros ?? 0 : null, note: 'Base de datos' },
    {
      label: 'Crean marca + análisis',
      value: data ? data.product?.scan_users ?? 0 : null,
      note: 'BD · marca + scan manual',
    },
    {
      label: 'Vuelven a ver resultados',
      value: live?.product ? live.product.result_viewers : null,
      note: 'PostHog · app o /dashboard',
    },
  ]
  const retention = data?.product?.retention
  const native = live?.native
  const newUsers = data?.new_users || []
  const userPages = Math.max(1, Math.ceil(newUsers.length / USER_PAGE_SIZE))
  const userSlice = newUsers.slice(userPage * USER_PAGE_SIZE, (userPage + 1) * USER_PAGE_SIZE)
  const signupSources = useMemo(
    () =>
      buildSignupSources(
        newUsers,
        live?.signup_attribution || [],
        data?.ga4_sources || [],
        data?.ga4_channels || [],
      ),
    [newUsers, live?.signup_attribution, data?.ga4_sources, data?.ga4_channels],
  )

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-crece-muted">
          {data ? `${data.start} → ${data.end}` : 'Usuarios, marcas, análisis e ingresos.'}{' '}
          <span className="text-xs">Hora de Uruguay.</span>
        </p>
        <div className="flex flex-wrap gap-1 rounded-xl border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 p-1" role="group" aria-label="Rango">
          {RANGES.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-pressed={range === item.id}
              onClick={() => chooseRange(item.id)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${
                range === item.id ? 'bg-crece-mint text-zinc-950' : 'text-crece-muted hover:text-crece-ink dark:hover:text-zinc-100'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      {error ? (
        <p className="mb-4 rounded-lg bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">{error}</p>
      ) : null}
      {loading && !data ? <p className="text-sm text-crece-muted">Cargando métricas…</p> : null}

      {data ? (
        <div className="space-y-8">
          <section>
            <Group>Usuarios</Group>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <MetricCard label="Usuarios nuevos" value={formatNumber(kpis.new_users)} sub="en el rango" series={series} pick={(row) => row.new_users} color="#5eead4" />
              <MetricCard label="Usuarios acumulados" value={formatNumber(kpis.total_users)} sub="al cierre del rango" series={series} pick={(row) => row.cum_users} color="#5eead4" />
              <MetricCard label="Usuarios activos" value={formatNumber(kpis.active_users)} sub="con análisis manual" series={series} pick={(row) => row.active_users} color="#5eead4" />
            </div>
          </section>

          <section>
            <Group>Marcas</Group>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <MetricCard label="Marcas nuevas" value={formatNumber(kpis.new_brands)} sub="en el rango" series={series} pick={(row) => row.new_brands} color="#38bdf8" />
              <MetricCard label="Marcas acumuladas" value={formatNumber(kpis.total_brands)} sub="al cierre del rango" series={series} pick={(row) => row.cum_brands} color="#38bdf8" />
            </div>
          </section>

          <section>
            <Group>Apps · iOS / Android</Group>
            <p className="mb-3 text-sm text-crece-muted">
              Solo la app nativa. El navegador del celular no cuenta.
            </p>
            {!live ? (
              <p className="text-sm text-crece-muted">Consultando PostHog…</p>
            ) : !live.configured ? (
              <Card>
                <p className="text-sm text-crece-muted">
                  PostHog en vivo no está configurado en este backend. En Render, servicio CreceRank-Backend, pegá POSTHOG_API_KEY (clave personal, empieza con phx_) y POSTHOG_PROJECT_ID. La clave pública phc_ no alcanza para estas consultas.
                </p>
              </Card>
            ) : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Kpi label="iOS · registros" value={formatNumber(native?.ios?.signups)} sub={`${formatNumber(native?.ios?.active_users)} activos`} />
                <Kpi label="iOS · marcas" value={formatNumber(native?.ios?.brands)} sub="brand_created en la app" />
                <Kpi label="Android · registros" value={formatNumber(native?.android?.signups)} sub={`${formatNumber(native?.android?.active_users)} activos`} />
                <Kpi label="Android · marcas" value={formatNumber(native?.android?.brands)} sub="brand_created en la app" />
              </div>
            )}
            {live?.error ? <p className="mt-2 text-xs text-red-600 dark:text-red-300">{live.error}</p> : null}
          </section>

          <section>
            <Group>Análisis</Group>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <MetricCard label="Análisis nuevos" value={formatNumber(kpis.new_scans)} sub={`${formatNumber(kpis.new_scans_auto)} automáticos`} series={series} pick={(row) => row.new_scans} color="#34d399" />
              <MetricCard label="Análisis automáticos" value={formatNumber(kpis.new_scans_auto)} sub="origen daily_cron" series={series} pick={(row) => row.new_scans_auto} color="#34d399" />
              <MetricCard label="Análisis acumulados" value={formatNumber(kpis.total_scans)} sub="al cierre del rango" series={series} pick={(row) => row.cum_scans} color="#34d399" />
            </div>
          </section>

          <section>
            <Group>Ingresos y geografía</Group>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <MetricCard
                label="Ingresos (Polar)"
                value={formatMoney(data.polar?.revenue_cents)}
                sub="órdenes pagadas, con renovaciones"
                series={polarSeries}
                pick={(row) => row.revenue_cents}
                formatValue={formatMoney}
                color="#fbbf24"
              />
              <Card>
                <p className="text-sm text-crece-muted">Registros por país</p>
                {country.length === 0 ? (
                  <p className="mt-3 text-sm text-crece-muted">Sin marcas nuevas en el rango.</p>
                ) : (
                  <div className="mt-3 space-y-2">
                    {country.map((row) => (
                      <div key={row.country} className="flex items-center gap-2">
                        <span className="w-8 text-xs font-medium uppercase text-crece-muted">{row.country}</span>
                        <div className="h-2 flex-1 overflow-hidden rounded-full bg-black/5 dark:bg-white/10">
                          <div className="h-full rounded-full bg-crece-mint" style={{ width: `${(row.count / maxCountry) * 100}%` }} />
                        </div>
                        <span className="w-8 text-right text-xs tabular-nums text-crece-muted">{formatNumber(row.count)}</span>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </div>
          </section>

          <section>
            <Card>
              <div className="mb-3 flex items-center justify-between gap-2">
                <h2 className="text-sm font-medium text-crece-ink dark:text-zinc-100">Nuevos usuarios y su visibilidad</h2>
                <span className="text-xs text-crece-muted">
                  {newUsers.length} en el rango · {USER_PAGE_SIZE} por página
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead className="text-xs text-crece-muted">
                    <tr>
                      <th className="py-2 pr-3 font-medium">Usuario</th>
                      <th className="py-2 pr-3 font-medium">Marca</th>
                      <th className="py-2 pr-3 font-medium">Visibilidad</th>
                      <th className="py-2 pr-3 font-medium">Teléfono</th>
                      <th className="py-2 font-medium">Registro</th>
                    </tr>
                  </thead>
                  <tbody>
                    {userSlice.map((user) => (
                      <tr key={`${user.email}-${user.created_at}`} className="border-t border-black/5 dark:border-white/10">
                        <td className="py-2 pr-3">
                          <div className="font-medium text-crece-ink dark:text-zinc-100">{user.name || user.email}</div>
                          {user.name ? <div className="text-xs text-crece-muted">{user.email}</div> : null}
                        </td>
                        <td className="py-2 pr-3">
                          {user.brand_url ? (
                            <a href={user.brand_url} target="_blank" rel="noreferrer" className="text-crece-ink underline decoration-black/20 dark:text-zinc-100">
                              {user.brand_name || user.brand_url}
                            </a>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td className="py-2 pr-3 tabular-nums">{user.visibility_pct == null ? '—' : `${Math.round(user.visibility_pct)}%`}</td>
                        <td className="py-2 pr-3">{user.has_phone ? 'Sí' : 'No'}</td>
                        <td className="py-2 text-crece-muted">{formatDate(user.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {newUsers.length === 0 ? <p className="py-3 text-sm text-crece-muted">Sin usuarios nuevos en el rango.</p> : null}
              </div>
              {newUsers.length > USER_PAGE_SIZE ? (
                <div className="mt-3 flex items-center justify-between text-xs text-crece-muted">
                  <span>
                    {userPage * USER_PAGE_SIZE + 1}–{Math.min((userPage + 1) * USER_PAGE_SIZE, newUsers.length)} de{' '}
                    {newUsers.length}
                  </span>
                  <div className="flex gap-2">
                    <button type="button" disabled={userPage === 0} onClick={() => setUserPage((p) => Math.max(0, p - 1))} className="disabled:opacity-40">
                      Anterior
                    </button>
                    <button type="button" disabled={userPage + 1 >= userPages} onClick={() => setUserPage((p) => p + 1)} className="disabled:opacity-40">
                      Siguiente
                    </button>
                  </div>
                </div>
              ) : null}
            </Card>
          </section>

          <section>
            <Card>
              <h2 className="text-sm font-medium text-crece-ink dark:text-zinc-100">Origen de cada registro</h2>
              <p className="mt-1 text-xs text-crece-muted">
                Cómo llegan a la web (GA4) y al alta en la app. El paso por crecerank.com o app.crecerank.com no cuenta
                como origen: si el registro no trae UTM, gclid o fbclid de campaña, queda en Sitio web.
              </p>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[520px] text-left text-sm">
                  <thead className="text-xs text-crece-muted">
                    <tr>
                      <th className="py-2 pr-3 font-medium">Origen</th>
                      <th className="py-2 pr-3 font-medium">Registros</th>
                      <th className="py-2 pr-3 font-medium">Sesiones web</th>
                      <th className="py-2 font-medium">Leads web</th>
                    </tr>
                  </thead>
                  <tbody>
                    {signupSources.summary.map((row) => (
                      <tr key={row.channel} className="border-t border-black/5 dark:border-white/10">
                        <td className="py-2 pr-3">{row.label}</td>
                        <td className="py-2 pr-3 tabular-nums">{formatNumber(row.signups)}</td>
                        <td className="py-2 pr-3 tabular-nums">{formatNumber(row.ga4Sessions)}</td>
                        <td className="py-2 tabular-nums">{formatNumber(row.ga4Leads)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </section>

          <section className="space-y-3">
            <Group>Cuello de botella · monetización</Group>
            <Card>
              <Funnel stages={billingStages} />
            </Card>
            <Card>
              <h2 className="mb-3 text-sm font-medium text-crece-ink dark:text-zinc-100">Embudo de producto</h2>
              <Funnel stages={productStages} />
              {retention ? (
                <div className="mt-4 border-t border-black/5 pt-3 dark:border-white/10">
                  <p className="mb-2 text-xs text-crece-muted">
                    Vuelven a correr un análisis manual. Semana 1 = días 7 a 13. Semana 2 = días 14 a 20.
                    {retention.week1_eligible
                      ? ` ${formatNumber(retention.week1_returned)} de ${formatNumber(retention.week1_eligible)} volvieron en la semana 1.`
                      : ''}
                  </p>
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[520px] text-left text-xs">
                      <thead className="text-crece-muted">
                        <tr>
                          <th className="py-1 pr-3 font-medium">Semana</th>
                          <th className="py-1 pr-3 font-medium">Altas</th>
                          <th className="py-1 pr-3 font-medium">Semana 1</th>
                          <th className="py-1 font-medium">Semana 2</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(retention.rows || []).slice(0, 8).map((row) => (
                          <tr key={row.week_start} className="border-t border-black/5 dark:border-white/10">
                            <td className="py-1.5 pr-3">{row.week_start}</td>
                            <td className="py-1.5 pr-3 tabular-nums">{formatNumber(row.size)}</td>
                            <td className="py-1.5 pr-3 tabular-nums">
                              {row.week1_eligible ? `${formatNumber(row.week1_returned)}/${formatNumber(row.week1_eligible)}` : '—'}
                            </td>
                            <td className="py-1.5 tabular-nums">
                              {row.week2_eligible ? `${formatNumber(row.week2_returned)}/${formatNumber(row.week2_eligible)}` : '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : null}
            </Card>
          </section>

          <section>
            <Group>SEO (Ahrefs)</Group>
            {data.ahrefs?.target ? (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <MetricCard
                  label="Domain Rating"
                  value={Math.round(data.ahrefs.domain_rating)}
                  sub={data.ahrefs.updated_at ? relativeTime(data.ahrefs.updated_at) : data.ahrefs.target}
                  series={data.ahrefs.series}
                  pick={(row) => row.domain_rating}
                  color="#fb923c"
                />
                <MetricCard
                  label="Keywords orgánicas"
                  value={formatNumber(data.ahrefs.org_keywords)}
                  sub={`Tráfico est.: ${formatNumber(data.ahrefs.org_traffic)}/mes`}
                  series={data.ahrefs.series}
                  pick={(row) => row.org_keywords}
                  color="#38bdf8"
                />
              </div>
            ) : (
              <Card><p className="text-sm text-crece-muted">Sin snapshot de Ahrefs.</p></Card>
            )}
          </section>

          {(data.sync || []).length ? (
            <section>
              <Group>Última sincronización</Group>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {data.sync.map((row) => (
                  <Card key={row.source}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium text-crece-ink dark:text-zinc-100">{row.source}</span>
                      <span className={`h-2 w-2 rounded-full ${row.status === 'ok' ? 'bg-emerald-500' : 'bg-red-500'}`} />
                    </div>
                    <p className="mt-1 text-xs text-crece-muted">
                      {formatNumber(row.rows)} filas · {relativeTime(row.ran_at)}
                    </p>
                  </Card>
                ))}
              </div>
            </section>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

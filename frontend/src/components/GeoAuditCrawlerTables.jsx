import { GeoTooltip, GeoTooltipTitle } from './GeoTooltip.jsx'

const TABLE_WRAP = 'overflow-x-auto rounded-xl border border-gray-200 dark:border-white/10 mt-4'
const TABLE_HEAD =
  'text-left px-4 py-3 text-xs font-semibold uppercase tracking-wide text-crece-muted dark:text-zinc-400 bg-gray-50/90 dark:bg-zinc-800/90 border-b border-gray-100 dark:border-white/10'
const ROW_BASE =
  'border-b border-gray-100 dark:border-white/10 transition-colors hover:bg-gray-50/80 dark:hover:bg-zinc-800/60'
const ROW_EVEN = 'bg-white dark:bg-zinc-900/85'
const ROW_ODD = 'bg-gray-50/60 dark:bg-zinc-900/70'

function auditScoreClass(score) {
  const n = Number(score) || 0
  if (n <= 39) return 'text-rose-700 dark:text-rose-300 font-semibold tabular-nums'
  if (n <= 69) return 'text-amber-800 dark:text-amber-300 font-semibold tabular-nums'
  return 'text-emerald-800 dark:text-emerald-300 font-semibold tabular-nums'
}

function crawlerStatusClass(status) {
  const s = (status || '').toLowerCase()
  if (s === 'allowed') return 'text-emerald-800 dark:text-emerald-300 font-semibold'
  if (s === 'blocked') return 'text-rose-700 dark:text-rose-300 font-semibold'
  return 'text-crece-muted dark:text-zinc-400'
}

function AuditPillarLabel({ pillarId, t }) {
  const title = t(`dashboard.auditPillar.${pillarId}`)
  return (
    <span className="inline-flex items-center gap-1.5 min-w-0">
      <span className="min-w-0">{title}</span>
      <GeoTooltip label={t('dashboard.geoAuditPillarHelpLabel')} maxWidth={340}>
        <GeoTooltipTitle>{title}</GeoTooltipTitle>
        <p className="text-sm text-crece-muted dark:text-zinc-300 leading-relaxed">
          {t(`dashboard.auditPillarTip.${pillarId}`)}
        </p>
      </GeoTooltip>
    </span>
  )
}

/** Tabla de puntaje GEO por pilar (misma data que el panel GEO del dashboard). */
export function GeoAuditTable({ summary, t }) {
  const pillars = summary?.pillars
  if (!Array.isArray(pillars) || pillars.length === 0) return null
  const overall = Number(summary?.overall)
  const overallNum = Number.isFinite(overall) ? overall : 0

  return (
    <section className="mb-8" aria-label={t('dashboard.geoAuditTitle')}>
      <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{t('dashboard.geoAuditTitle')}</h2>
      <div className={TABLE_WRAP}>
        <table className="w-full text-sm border-collapse min-w-[400px]">
          <thead>
            <tr>
              <th className={TABLE_HEAD}>{t('dashboard.geoAuditColComponent')}</th>
              <th className={TABLE_HEAD}>{t('dashboard.geoAuditColScore')}</th>
              <th className={TABLE_HEAD}>{t('dashboard.geoAuditColWeight')}</th>
            </tr>
          </thead>
          <tbody>
            {pillars.map((p, i) => (
              <tr
                key={p.id}
                className={`${ROW_BASE} ${i % 2 === 0 ? ROW_EVEN : ROW_ODD}`}
              >
                <td className="px-4 py-2.5 font-semibold text-crece-ink dark:text-zinc-100">
                  <AuditPillarLabel pillarId={p.id} t={t} />
                </td>
                <td className={`px-4 py-2.5 ${auditScoreClass(p.score)}`}>
                  {p.score}/100
                </td>
                <td className="px-4 py-2.5 text-crece-muted dark:text-zinc-400 tabular-nums">{p.weight_pct}%</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-gray-200 dark:border-white/10 bg-gray-50/95 dark:bg-zinc-800/90 font-bold">
              <td className="px-4 py-3 text-crece-ink dark:text-zinc-100">{t('dashboard.geoAuditOverall')}</td>
              <td className={`px-4 py-3 ${auditScoreClass(overallNum)}`}>{overallNum}/100</td>
              <td className="px-4 py-3 text-crece-muted dark:text-zinc-400 tabular-nums">100%</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  )
}

/** Tabla de crawlers de IA permitidos / bloqueados según robots.txt. */
export function GeoCrawlerTable({ rows, t }) {
  if (!Array.isArray(rows) || rows.length === 0) return null

  return (
    <section className="mb-8" aria-label={t('dashboard.geoCrawlerTitle')}>
      <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{t('dashboard.geoCrawlerTitle')}</h2>
      <div className={TABLE_WRAP}>
        <table className="w-full text-sm border-collapse min-w-[480px]">
          <thead>
            <tr>
              <th className={TABLE_HEAD}>{t('dashboard.geoCrawlerColCrawler')}</th>
              <th className={TABLE_HEAD}>{t('dashboard.geoCrawlerColPlatform')}</th>
              <th className={TABLE_HEAD}>{t('dashboard.geoCrawlerColStatus')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const pk = r.platform_key || ''
              const plat = t(`dashboard.crawlerPlatform.${pk}`)
              const st = (r.status || 'unknown').toLowerCase()
              const statusKey = ['allowed', 'blocked', 'unknown'].includes(st) ? st : 'unknown'
              return (
                <tr
                  key={r.crawler}
                  className={`${ROW_BASE} ${i % 2 === 0 ? ROW_EVEN : ROW_ODD}`}
                >
                  <td className="px-4 py-2.5 font-medium text-crece-ink dark:text-zinc-100">{r.crawler}</td>
                  <td className="px-4 py-2.5 text-crece-muted dark:text-zinc-400">{plat}</td>
                  <td className={`px-4 py-2.5 ${crawlerStatusClass(statusKey)}`}>
                    {t(`dashboard.crawlerStatus.${statusKey}`)}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}

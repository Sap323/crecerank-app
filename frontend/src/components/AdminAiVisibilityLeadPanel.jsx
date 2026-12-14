/**
 * Admin testing: resumen general del análisis (con CTA Accionables GEO).
 */
function splitParagraphs(text) {
  return String(text || '')
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean)
}

export default function AdminAiVisibilityLeadPanel({
  t,
  leadResult,
  leadError,
  leadLoading,
  onRun,
  runDisabled,
}) {
  const ctx = leadResult?.context
  const lead = ctx?.leadership
  const paragraphs = splitParagraphs(leadResult?.paragraph)

  return (
    <section className="crece-card p-5 sm:p-8 space-y-6">
      <div className="space-y-2">
        <h2 className="text-base font-semibold text-crece-ink dark:text-zinc-100">
          {t('adminTesting.aiLeadTitle')}
        </h2>
        <p className="text-sm text-crece-muted leading-relaxed max-w-3xl">
          {t('adminTesting.aiLeadSubtitle')}
        </p>
      </div>

      <button
        type="button"
        onClick={onRun}
        disabled={runDisabled}
        className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-40"
      >
        {leadLoading ? t('adminTesting.aiLeadRunning') : t('adminTesting.aiLeadRun')}
      </button>

      {leadError ? (
        <p className="text-sm leading-relaxed text-red-600 dark:text-red-400">{leadError}</p>
      ) : null}

      {paragraphs.length > 0 ? (
        <div className="space-y-4 pt-1">
          {lead ? (
            <p className="text-xs text-crece-muted leading-relaxed">
              {lead.leader_name
                ? lead.analyzed_is_leader
                  ? t('adminTesting.aiLeadLeaderAnalyzed', { name: lead.leader_name })
                  : t('adminTesting.aiLeadLeaderOther', {
                      leader: lead.leader_name,
                      analyzed: lead.analyzed_brand_name || ctx?.analyzed_brand_name || '—',
                    })
                : t('adminTesting.aiLeadLeadsUnknown')}
              {typeof lead.analyzed_visibility_pct === 'number'
                ? ` · ${t('adminTesting.aiLeadAnalyzedVis')}: ${lead.analyzed_visibility_pct}%`
                : ''}
              {typeof lead.analyzed_rank === 'number' && typeof lead.ranked_count === 'number'
                ? ` · ${t('adminTesting.aiLeadAnalyzedRank')}: ${lead.analyzed_rank} de ${lead.ranked_count}`
                : typeof lead.analyzed_rank === 'number'
                  ? ` · ${t('adminTesting.aiLeadAnalyzedRank')}: ${lead.analyzed_rank}`
                  : ''}
              {leadResult.cached ? ` · ${t('adminTesting.aiLeadCached')}` : ''}
            </p>
          ) : null}

          <div className="rounded-xl border border-black/10 dark:border-white/15 bg-black/[0.03] dark:bg-white/[0.04] px-5 py-4 sm:px-6 sm:py-5 space-y-3">
            {paragraphs.map((para, i) => (
              <p
                key={i}
                className="text-sm sm:text-[15px] leading-6 sm:leading-7 text-crece-ink dark:text-zinc-100"
              >
                {para}
              </p>
            ))}
          </div>

          {ctx ? (
            <details className="text-xs pt-1">
              <summary className="cursor-pointer font-semibold text-crece-mint-hover hover:underline py-1">
                {t('adminTesting.aiLeadContextToggle')}
              </summary>
              <pre className="mt-3 max-h-64 overflow-auto rounded-lg bg-black/5 dark:bg-white/5 p-3 text-[10px] leading-relaxed">
                {JSON.stringify(ctx, null, 2)}
              </pre>
            </details>
          ) : null}
        </div>
      ) : null}
    </section>
  )
}

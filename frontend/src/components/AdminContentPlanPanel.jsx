import { useState } from 'react'

function IconYouTube({ className = 'h-9 w-9' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <rect x="1" y="4" width="22" height="16" rx="3" fill="#FF0000" />
      <path d="M10 9.5v5l4.5-2.5L10 9.5z" fill="#fff" />
    </svg>
  )
}

function IconReddit({ className = 'h-9 w-9' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <circle cx="12" cy="12" r="11" fill="#FF4500" />
      <circle cx="12" cy="13.1" r="5.6" fill="#fff" />
      <circle cx="9.8" cy="12.8" r="1.05" fill="#1a1a1a" />
      <circle cx="14.2" cy="12.8" r="1.05" fill="#1a1a1a" />
      <path d="M9.7 15.2c.7.6 1.5.9 2.3.9.8 0 1.6-.3 2.3-.9" fill="none" stroke="#1a1a1a" strokeWidth="1.1" strokeLinecap="round" />
      <circle cx="7.2" cy="10.8" r="1.05" fill="#fff" />
      <circle cx="16.8" cy="10.8" r="1.05" fill="#fff" />
      <path d="M13 7.5l.7-2.1 2 .5" fill="none" stroke="#fff" strokeWidth="1.1" strokeLinecap="round" />
      <circle cx="15.8" cy="6.2" r=".8" fill="#fff" />
    </svg>
  )
}

function IconSocial({ className = 'h-9 w-9' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <rect x="2" y="2" width="9" height="9" rx="2" fill="#6366f1" />
      <rect x="13" y="2" width="9" height="9" rx="2" fill="#8b5cf6" />
      <rect x="2" y="13" width="9" height="9" rx="2" fill="#a855f7" />
      <rect x="13" y="13" width="9" height="9" rx="2" fill="#ec4899" />
    </svg>
  )
}

function IconGmb({ className = 'h-9 w-9' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <path
        d="M12 2C8.5 2 5.5 5 5.5 8.5c0 4.2 5.2 10.8 6.1 11.8.3.4.9.4 1.2 0 .9-1 6.2-7.6 6.2-11.8C18.5 5 15.5 2 12 2z"
        fill="#4285F4"
      />
      <circle cx="12" cy="8.5" r="2.5" fill="#fff" />
    </svg>
  )
}

function IconBlog({ className = 'h-9 w-9' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <path
        d="M6 3h12a2 2 0 012 2v14a2 2 0 01-2 2H6a2 2 0 01-2-2V5a2 2 0 012-2z"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        className="text-zinc-600 dark:text-zinc-300"
      />
      <path d="M8 8h8M8 12h8M8 16h5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" className="text-zinc-600 dark:text-zinc-300" />
    </svg>
  )
}

function channelIcon(channel) {
  switch (channel) {
    case 'youtube':
      return <IconYouTube />
    case 'reddit':
      return <IconReddit />
    case 'social_media':
      return <IconSocial />
    case 'gmb':
      return <IconGmb />
    case 'owned_blog':
      return <IconBlog />
    default:
      return null
  }
}

function channelLabel(channel, t) {
  switch (channel) {
    case 'youtube':
      return t('adminTesting.channelYoutube')
    case 'reddit':
      return t('adminTesting.channelReddit')
    case 'social_media':
      return t('adminTesting.channelSocial')
    case 'gmb':
      return t('adminTesting.channelGmb')
    case 'owned_blog':
      return t('adminTesting.channelBlog')
    default:
      return t('adminTesting.channelOther')
  }
}

export default function AdminContentPlanPanel({
  t,
  planResult,
  planError,
  planLoading,
  onRun,
  runDisabled,
}) {
  const [openId, setOpenId] = useState(null)

  const ideas = planResult?.plan?.ideas || []
  const groupedIdeas = ideas.reduce((acc, row) => {
    const key = row?.channel || 'other'
    if (!acc[key]) acc[key] = []
    acc[key].push(row)
    return acc
  }, {})
  const channelOrder = ['youtube', 'reddit', 'social_media', 'gmb', 'owned_blog', 'other']
  const toggle = (id) => setOpenId((cur) => (cur === id ? null : id))

  const playbookClass =
    'rounded-2xl border border-black/[0.08] dark:border-white/10 bg-white/80 dark:bg-zinc-900/60 p-4 shadow-sm'

  return (
    <section className="crece-card p-4 sm:p-6 space-y-5 overflow-x-hidden">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
        <h2 className="min-w-0 text-lg font-semibold leading-snug text-crece-ink dark:text-zinc-100">
          {t('adminTesting.contentPlanTitle')}
        </h2>
        <button
          type="button"
          onClick={() => onRun()}
          disabled={runDisabled}
          className="shrink-0 rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 transition hover:bg-crece-mint-hover disabled:opacity-50 dark:ring-white/15"
        >
          {planLoading ? t('adminTesting.contentPlanRunning') : t('adminTesting.contentPlanRun')}
        </button>
      </div>

      {planError ? <p className="text-sm text-red-600 dark:text-red-400">{planError}</p> : null}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className={playbookClass}>
          <div className="flex items-center gap-2 mb-2">
            <IconReddit className="h-7 w-7 shrink-0" />
            <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('adminTesting.redditPlaybookTitle')}</p>
          </div>
          <p className="text-xs text-crece-muted leading-relaxed">{t('adminTesting.redditPlaybookBody')}</p>
        </div>
        <div className={playbookClass}>
          <div className="flex items-center gap-2 mb-2">
            <IconGmb className="h-7 w-7 shrink-0" />
            <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('adminTesting.gmbPlaybookTitle')}</p>
          </div>
          <p className="text-xs text-crece-muted leading-relaxed">{t('adminTesting.gmbPlaybookBody')}</p>
        </div>
        <div className={playbookClass}>
          <div className="flex items-center gap-2 mb-2">
            <IconSocial className="h-7 w-7 shrink-0" />
            <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('adminTesting.rrssPlaybookTitle')}</p>
          </div>
          <p className="text-xs text-crece-muted leading-relaxed">{t('adminTesting.rrssPlaybookBody')}</p>
        </div>
      </div>

      {ideas.length ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{t('adminTesting.contentPlanIdeasTitle')}</h3>
            <span className="inline-flex items-center rounded-full border border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900 px-2.5 py-1 text-[11px] font-semibold text-crece-muted">
              {t('adminTesting.contentPlanIdeasCount', { n: ideas.length })}
            </span>
          </div>
          <div className="space-y-4">
            {channelOrder.map((channel) => {
              const rows = groupedIdeas[channel] || []
              if (!rows.length) return null
              return (
                <section
                  key={channel}
                  className="rounded-2xl border border-black/[0.08] dark:border-white/10 bg-white/70 dark:bg-zinc-900/45 p-3 sm:p-4"
                >
                  <div className="flex items-center justify-between gap-2 mb-3">
                    <div className="flex items-center gap-2">
                      <span className="shrink-0">{channelIcon(channel)}</span>
                      <h4 className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{channelLabel(channel, t)}</h4>
                    </div>
                    <span className="text-xs font-semibold text-crece-muted">
                      {t('adminTesting.contentPlanIdeasCount', { n: rows.length })}
                    </span>
                  </div>
                  <ul className="space-y-3">
                    {rows.map((row) => {
                      const expanded = openId === row.idea_id
                      const redditSerpEv = Array.isArray(row.evidence)
                        ? row.evidence.find((e) => e?.source === 'dataforseo_serp' && e?.result_url)
                        : null
                      return (
                        <li
                          key={row.idea_id}
                          className="rounded-xl border border-black/[0.08] dark:border-white/10 bg-zinc-50/90 dark:bg-zinc-900/40 shadow-sm overflow-hidden transition"
                        >
                          <button
                            type="button"
                            onClick={() => toggle(row.idea_id)}
                            className="w-full text-left flex gap-3 p-4 sm:p-5 hover:bg-white/60 dark:hover:bg-zinc-800/50 transition"
                          >
                            <div className="min-w-0 flex-1">
                              <p className="font-semibold text-crece-ink dark:text-zinc-100 text-sm sm:text-base leading-snug break-words whitespace-normal text-pretty">
                                {row.title}
                              </p>
                              {row.subtitle ? (
                                <p className="text-sm text-crece-muted mt-1.5 leading-relaxed break-words whitespace-normal text-pretty">
                                  {row.subtitle}
                                </p>
                              ) : null}
                              <p className="text-xs text-violet-600 dark:text-violet-300 mt-2 font-medium">
                                {expanded ? t('adminTesting.contentPlanCollapse') : t('adminTesting.contentPlanExpand')}
                              </p>
                            </div>
                          </button>
                          {expanded ? (
                            <div className="px-4 sm:px-5 pb-5 pt-3 space-y-4 border-t border-black/[0.06] dark:border-white/10">
                              {row.channel === 'reddit' && redditSerpEv ? (
                                <div className="rounded-xl border border-orange-300/60 dark:border-orange-500/35 bg-orange-500/10 dark:bg-orange-950/40 p-3 space-y-2">
                                  <p className="text-xs font-semibold uppercase tracking-wide text-orange-950 dark:text-orange-100">
                                    {t('adminTesting.redditOpenThread')}
                                  </p>
                                  <a
                                    href={redditSerpEv.result_url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="text-sm font-medium text-orange-800 dark:text-orange-200 underline break-all hover:opacity-90"
                                  >
                                    {redditSerpEv.result_url}
                                  </a>
                                  {redditSerpEv.result_title ? (
                                    <p className="text-sm text-crece-ink dark:text-zinc-200 leading-relaxed">{redditSerpEv.result_title}</p>
                                  ) : null}
                                </div>
                              ) : null}
                              {row.channel === 'reddit' && row.suggested_comment ? (
                                <div className="rounded-xl border border-emerald-300/60 dark:border-emerald-500/35 bg-emerald-500/10 dark:bg-emerald-950/40 p-3 space-y-2">
                                  <p className="text-xs font-semibold uppercase tracking-wide text-emerald-950 dark:text-emerald-100">
                                    {t('adminTesting.suggestedCommentTitle')}
                                  </p>
                                  <pre className="text-xs text-crece-ink dark:text-zinc-200 whitespace-pre-wrap break-words font-sans leading-relaxed max-h-64 overflow-auto">
                                    {row.suggested_comment}
                                  </pre>
                                </div>
                              ) : null}
                              <div>
                                <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">{t('adminTesting.contentPlanObjective')}</p>
                                <p className="text-sm text-crece-ink dark:text-zinc-200 leading-relaxed">{row.objective}</p>
                              </div>
                              {row.channel !== 'reddit' ? (
                                <div>
                                  <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">{t('adminTesting.contentPlanFormat')}</p>
                                  <p className="text-sm text-crece-ink dark:text-zinc-200">{row.format}</p>
                                </div>
                              ) : null}
                              {Array.isArray(row.visual_assets) && row.visual_assets.length ? (
                                <div>
                                  <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-2">
                                    {t('adminTesting.contentPlanVisualAssets')}
                                  </p>
                                  <div
                                    className={`grid gap-3 ${
                                      row.channel === 'youtube' || row.channel === 'gmb' ? 'grid-cols-1 sm:max-w-md' : 'grid-cols-2 sm:grid-cols-3 lg:grid-cols-4'
                                    }`}
                                  >
                                    {row.visual_assets.map((asset, ai) => {
                                      const src =
                                        asset.mime && asset.data_base64
                                          ? `data:${asset.mime};base64,${asset.data_base64}`
                                          : null
                                      const cap =
                                        asset.kind === 'carousel_slide' && asset.slide_index != null
                                          ? `${t('adminTesting.contentPlanSlide')} ${asset.slide_index}`
                                          : asset.kind === 'youtube_thumbnail'
                                            ? t('adminTesting.contentPlanThumbYoutube')
                                            : asset.kind === 'gmb_post_image'
                                              ? t('adminTesting.contentPlanGmbImage')
                                              : asset.kind || `#${ai + 1}`
                                      return (
                                        <figure key={`${row.idea_id}-va-${ai}`} className="space-y-1">
                                          {src ? (
                                            <img
                                              src={src}
                                              alt=""
                                              className={`w-full rounded-lg border border-black/10 dark:border-white/10 bg-zinc-100 dark:bg-zinc-800 object-cover ${
                                                row.channel === 'youtube' ? 'aspect-video' : 'aspect-square'
                                              }`}
                                            />
                                          ) : null}
                                          <figcaption className="text-[10px] text-crece-muted text-center">{cap}</figcaption>
                                        </figure>
                                      )
                                    })}
                                  </div>
                                </div>
                              ) : null}
                              <div className="rounded-lg bg-black/[0.03] dark:bg-white/[0.04] p-3 text-xs">
                                <p className="font-semibold text-crece-muted mb-1">{t('adminTesting.justUser')}</p>
                                <p className="text-crece-ink dark:text-zinc-200 leading-relaxed">{row.justification?.user_intent}</p>
                              </div>
                            </div>
                          ) : null}
                        </li>
                      )
                    })}
                  </ul>
                </section>
              )
            })}
          </div>
        </div>
      ) : null}
    </section>
  )
}

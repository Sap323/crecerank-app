import { useId, useState } from 'react'
import { useI18n } from '../i18n/I18nContext.jsx'

/** Convierte enlace de YouTube (watch o youtu.be) a URL de embed, o null. */
function youtubeEmbedUrl(watchOrShareUrl) {
  if (!watchOrShareUrl || typeof watchOrShareUrl !== 'string') return null
  const s = watchOrShareUrl.trim()
  if (!s) return null
  try {
    const u = new URL(s.startsWith('http') ? s : `https://${s}`)
    const h = u.hostname.replace(/^www\./, '')
    if (h === 'youtu.be') {
      const id = u.pathname.replace(/^\//, '').split(/[/?#]/)[0]
      return id ? `https://www.youtube.com/embed/${id}` : null
    }
    if (h === 'youtube.com' || h.endsWith('.youtube.com')) {
      const v = u.searchParams.get('v')
      if (v) return `https://www.youtube.com/embed/${v}`
      const m = u.pathname.match(/^\/embed\/([^/?]+)/)
      if (m) return `https://www.youtube.com/embed/${m[1]}`
    }
  } catch {
    return null
  }
  return null
}

const GUIA_TABS = [
  { id: 'videos', labelKey: 'guia.tabs.videos' },
  { id: 'glossary', labelKey: 'guia.tabs.glossary' },
]

const VIDEO_IDS = ['v1', 'v2', 'v3', 'v4', 'v5', 'v6']
const INTRO_VIDEO_URL = 'https://youtu.be/KCycO6mjSjM'

const GLOSSARY_IDS = [
  'seo',
  'geo',
  'llm',
  'prompt',
  'visibility',
  'sources',
  'relevance',
  'serp',
  'aiOverview',
  'schema',
  'eeat',
  'robots',
  'llmsTxt',
  'ugc',
  'dr',
  'brandMention',
]

export default function Guia() {
  const { t } = useI18n()
  const [tab, setTab] = useState('videos')
  const baseId = useId().replace(/:/g, '')
  const introEmbed = youtubeEmbedUrl(INTRO_VIDEO_URL)

  return (
    <div className="w-full max-w-[1400px] mx-auto space-y-6 sm:space-y-8 text-crece-ink">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-crece-ink tracking-tight mb-1">{t('guia.title')}</h1>
      </div>

      <div
        className="sticky top-0 z-20 -mx-4 mb-8 border-b border-gray-200/90 bg-crece-bg/95 px-4 pb-3 pt-1 backdrop-blur-md dark:border-white/10 sm:static sm:mx-0 sm:mb-10 sm:border-0 sm:bg-transparent sm:p-0 sm:backdrop-blur-none"
      >
        <div
          className="flex gap-1.5 overflow-x-auto pb-1 [-webkit-overflow-scrolling:touch] scroll-px-3 snap-x snap-mandatory sm:flex-wrap sm:overflow-visible sm:gap-2 sm:snap-none"
          role="tablist"
          aria-label={t('guia.tabs.aria')}
        >
          {GUIA_TABS.map(({ id, labelKey }) => {
            const selected = tab === id
            return (
              <button
                key={id}
                type="button"
                role="tab"
                id={`${baseId}-tab-${id}`}
                aria-selected={selected}
                aria-controls={`${baseId}-panel-${id}`}
                tabIndex={selected ? 0 : -1}
                onClick={() => setTab(id)}
                className={`shrink-0 snap-start whitespace-nowrap rounded-full px-3.5 py-2 text-sm font-semibold transition-colors sm:px-4 ${
                  selected
                    ? 'bg-crece-mint text-zinc-950 shadow-sm ring-1 ring-black/5 dark:ring-white/10'
                    : 'border border-transparent bg-white/70 text-crece-muted hover:bg-gray-100 hover:text-crece-ink dark:bg-zinc-900/70 dark:hover:bg-zinc-800 dark:hover:text-zinc-100'
                }`}
              >
                {t(labelKey)}
              </button>
            )
          })}
        </div>
      </div>

      <div
        id={`${baseId}-panel-videos`}
        role="tabpanel"
        aria-labelledby={`${baseId}-tab-videos`}
        hidden={tab !== 'videos'}
        className={tab !== 'videos' ? 'hidden' : undefined}
      >
        <div className="crece-card p-5 sm:p-6">
          <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 sm:gap-x-5 sm:gap-y-5">
            {introEmbed ? (
              <li className="flex w-full flex-col items-center rounded-xl border border-gray-200/90 bg-white/60 px-3 py-3 dark:border-white/10 dark:bg-zinc-900/40 sm:px-4 sm:py-4">
                <div className="relative aspect-video w-[80%] max-w-full overflow-hidden rounded-lg bg-black ring-1 ring-black/15 dark:ring-white/10">
                  <iframe
                    title={t('guia.videos.introTitle')}
                    src={introEmbed}
                    className="absolute inset-0 h-full w-full border-0"
                    allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                    allowFullScreen
                  />
                </div>
                <h2 className="mt-3 w-[80%] max-w-full text-center text-sm font-semibold leading-snug text-crece-ink dark:text-zinc-100">
                  {t('guia.videos.introTitle')}
                </h2>
                <p className="mt-1.5 w-[80%] max-w-full text-center text-xs leading-snug text-crece-muted dark:text-zinc-400 sm:text-[13px] line-clamp-4">
                  {t('guia.videos.introDesc')}
                </p>
                <div className="mt-2.5">
                  <a
                    href={INTRO_VIDEO_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center justify-center rounded-lg bg-crece-mint px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:opacity-95 sm:text-sm"
                  >
                    {t('guia.videos.open')}
                  </a>
                </div>
              </li>
            ) : null}
            {VIDEO_IDS.map((vid) => {
              const url = t(`guia.videos.${vid}.url`).trim()
              const title = t(`guia.videos.${vid}.title`)
              const desc = t(`guia.videos.${vid}.desc`)
              const embed = youtubeEmbedUrl(url)
              if (!embed) return null
              return (
                <li
                  key={vid}
                  className="flex w-full flex-col items-center rounded-xl border border-gray-200/90 bg-white/60 px-3 py-3 dark:border-white/10 dark:bg-zinc-900/40 sm:px-4 sm:py-4"
                >
                  <div className="relative aspect-video w-[80%] max-w-full overflow-hidden rounded-lg bg-black ring-1 ring-black/15 dark:ring-white/10">
                    <iframe
                      title={title}
                      src={embed}
                      className="absolute inset-0 h-full w-full border-0"
                      allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                      allowFullScreen
                    />
                  </div>
                  <h2 className="mt-3 w-[80%] max-w-full text-center text-sm font-semibold leading-snug text-crece-ink dark:text-zinc-100">
                    {title}
                  </h2>
                  <p className="mt-1.5 w-[80%] max-w-full text-center text-xs leading-snug text-crece-muted dark:text-zinc-400 sm:text-[13px] line-clamp-4">
                    {desc}
                  </p>
                  <div className="mt-2.5">
                    <a
                      href={url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center justify-center rounded-lg bg-crece-mint px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:opacity-95 sm:text-sm"
                    >
                      {t('guia.videos.open')}
                    </a>
                  </div>
                </li>
              )
            })}
          </ul>
        </div>
      </div>

      <div
        id={`${baseId}-panel-glossary`}
        role="tabpanel"
        aria-labelledby={`${baseId}-tab-glossary`}
        hidden={tab !== 'glossary'}
        className={tab !== 'glossary' ? 'hidden' : undefined}
      >
        <div className="crece-card p-6 sm:p-8">
          <p className="text-sm text-crece-muted dark:text-zinc-400 mb-6 leading-relaxed">{t('guia.glossary.intro')}</p>
          <dl className="space-y-5 divide-y divide-gray-100 dark:divide-white/10">
            {GLOSSARY_IDS.map((key) => (
              <div key={key} className="pt-5 first:pt-0 first:mt-0">
                <dt className="text-sm font-bold text-crece-ink dark:text-zinc-100">{t(`guia.glossary.${key}.term`)}</dt>
                <dd className="mt-2 text-sm text-crece-muted dark:text-zinc-400 leading-relaxed">
                  {t(`guia.glossary.${key}.def`)}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
    </div>
  )
}

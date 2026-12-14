const ICONS = {
  youtube: IconYouTube,
  reddit: IconReddit,
  linkedin: IconLinkedIn,
  instagram: IconInstagram,
  gmb: IconSource,
  social: IconSocial,
  social_media: IconSocial,
  technical: IconTechnical,
  custom_mentions: IconCustomMention,
  relevant_mentions: IconSource,
  other: IconTask,
}

const WRAPPER_CLASS =
  'border-crece-mint/80 bg-crece-mint/15 text-teal-700 dark:border-emerald-400/80 dark:bg-emerald-400/12 dark:text-emerald-400'

const COLORED_VARIANT_STYLES = {
  custom_mentions:
    'border-violet-300 bg-violet-100 text-violet-700 dark:border-violet-500/50 dark:bg-violet-950/50 dark:text-violet-300',
  relevant_mentions:
    'border-sky-300 bg-sky-100 text-sky-700 dark:border-sky-500/50 dark:bg-sky-950/50 dark:text-sky-300',
  technical:
    'border-amber-300 bg-amber-100 text-amber-800 dark:border-amber-500/50 dark:bg-amber-950/50 dark:text-amber-300',
  reddit:
    'border-orange-300 bg-orange-100 text-orange-700 dark:border-orange-500/50 dark:bg-orange-950/50 dark:text-orange-300',
  youtube: 'border-red-300 bg-red-100 text-red-700 dark:border-red-500/50 dark:bg-red-950/50 dark:text-red-300',
  linkedin:
    'border-blue-400 bg-blue-100 text-blue-700 dark:border-blue-500/50 dark:bg-blue-950/50 dark:text-blue-300',
  instagram:
    'border-pink-300 bg-pink-100 text-pink-700 dark:border-pink-500/50 dark:bg-pink-950/50 dark:text-pink-300',
  gmb:
    'border-emerald-300 bg-emerald-100 text-emerald-800 dark:border-emerald-500/50 dark:bg-emerald-950/50 dark:text-emerald-300',
  social:
    'border-pink-300 bg-pink-100 text-pink-700 dark:border-pink-500/50 dark:bg-pink-950/50 dark:text-pink-300',
  social_media:
    'border-pink-300 bg-pink-100 text-pink-700 dark:border-pink-500/50 dark:bg-pink-950/50 dark:text-pink-300',
  other: 'border-zinc-300 bg-zinc-100 text-zinc-600 dark:border-zinc-500/50 dark:bg-zinc-800/60 dark:text-zinc-300',
}

function IconYouTube() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <path d="M21.8 8.001a2.5 2.5 0 0 0-1.76-1.765C18.36 5.75 12 5.75 12 5.75s-6.36 0-8.04.486A2.5 2.5 0 0 0 2.2 8.001 26.3 26.3 0 0 0 1.75 12a26.3 26.3 0 0 0 .45 3.999 2.5 2.5 0 0 0 1.76 1.765c1.68.486 8.04.486 8.04.486s6.36 0 8.04-.486a2.5 2.5 0 0 0 1.76-1.765A26.3 26.3 0 0 0 22.25 12a26.3 26.3 0 0 0-.45-3.999zM10 15.25v-6.5L16 12l-6 3.25z" />
    </svg>
  )
}

function IconReddit() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <path d="M12 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0zm5.01 4.744c.688 0 1.25.561 1.25 1.249a1.25 1.25 0 0 1-2.498.056l-2.597-.547-.8 3.747c1.824.07 3.48.632 4.674 1.488.308-.309.73-.491 1.207-.491.968 0 1.754.786 1.754 1.754 0 .716-.435 1.333-1.01 1.614a3.111 3.111 0 0 1 .042.52c0 2.694-3.13 4.87-7.004 4.87-3.874 0-7.004-2.176-7.004-4.87 0-.183.015-.366.043-.534A1.748 1.748 0 0 1 4.028 12c0-.968.786-1.754 1.754-1.754.463 0 .898.196 1.207.49 1.207-.883 2.878-1.43 4.744-1.487l.885-4.182a.342.342 0 0 1 .14-.027l2.587-.545a1.25 1.25 0 0 1 1.249 1.25.987.987 0 0 1-.01.095l-2.395.507a6.957 6.957 0 0 1 3.905 3.066 6.963 6.963 0 0 1 .683 6.003 1.758 1.758 0 0 1 1.108-1.389 3.14 3.14 0 0 0 1.048-2.34 3.135 3.135 0 0 0-.68-1.953 6.928 6.928 0 0 0-1.042-1.092 3.117 3.117 0 0 0 .55-1.754 3.11 3.11 0 0 0-3.101-3.1z" />
    </svg>
  )
}

function IconInstagram() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <path d="M7 3h10a4 4 0 0 1 4 4v10a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4V7a4 4 0 0 1 4-4zm10 2H7a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zm-5 3.2A3.8 3.8 0 1 1 8.2 12 3.8 3.8 0 0 1 12 8.2zm0 2A1.8 1.8 0 1 0 13.8 12 1.8 1.8 0 0 0 12 10.2zM17.2 6.6a1 1 0 1 1-1 1 1 1 0 0 1 1-1z" />
    </svg>
  )
}

function IconLinkedIn() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <path d="M20.5 2h-17A1.5 1.5 0 0 0 2 3.5v17A1.5 1.5 0 0 0 3.5 22h17a1.5 1.5 0 0 0 1.5-1.5v-17A1.5 1.5 0 0 0 20.5 2zM8 19H5v-9h3zM6.5 8.25A1.75 1.75 0 1 1 8.25 6.5 1.75 1.75 0 0 1 6.5 8.25zM19 19h-3v-4.74c0-1.13-.02-2.58-1.57-2.58-1.57 0-1.81 1.23-1.81 2.5V19h-3v-9h2.89v1.23h.04a3.16 3.16 0 0 1 2.85-1.57c3.05 0 3.62 2.01 3.62 4.62V19z" />
    </svg>
  )
}

function IconTechnical() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <path d="M12 15.5A3.5 3.5 0 1 0 8.5 12 3.5 3.5 0 0 0 12 15.5z" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.604.852.997 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function IconCustomMention() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <path d="M18 8a3 3 0 1 0-6 0v8" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M6 8h12v8H6z" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M6 12H3" strokeLinecap="round" />
    </svg>
  )
}

function IconSocial() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </svg>
  )
}

function IconSource() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function IconTask() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <path d="M9 11l3 3L22 4" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function geoCheckIconVariant(check, categoryKey) {
  const id = String(check?.id || '').toLowerCase()
  const title = String(check?.title || check?.playbook_title || '').toLowerCase()
  if (id.includes('linkedin') || title.includes('linkedin')) return 'linkedin'
  if (id.includes('youtube') || title.includes('youtube')) return 'youtube'
  if (id.includes('reddit') || title.includes('reddit')) return 'reddit'
  if (String(categoryKey || '').toLowerCase() === 'technical') return 'technical'
  if (String(categoryKey || '').toLowerCase() === 'custom_mentions') return 'custom_mentions'
  if (String(categoryKey || '').toLowerCase() === 'relevant_mentions') return 'relevant_mentions'
  return 'other'
}

export default function PlaybookTaskIcon({ variant = 'other', className = '', colored = false }) {
  const Icon = ICONS[variant] || ICONS.other
  const wrapper = colored ? COLORED_VARIANT_STYLES[variant] || COLORED_VARIANT_STYLES.other : WRAPPER_CLASS
  return (
    <span
      className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] border ${wrapper} ${className}`}
      aria-hidden
    >
      <Icon />
    </span>
  )
}

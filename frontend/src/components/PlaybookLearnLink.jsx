import { Link } from 'react-router-dom'

function isExternalUrl(url) {
  return /^https?:\/\//i.test(String(url || ''))
}

export default function PlaybookLearnLink({ learn, t, className = '' }) {
  if (!learn || typeof learn !== 'object') return null
  const url = String(learn.url || '').trim()
  if (!url) return null
  const label = String(learn.label || '').trim() || t('geoPlaybook.learnHow')
  const external = isExternalUrl(url)
  const baseClass =
    'inline-flex items-center gap-1.5 rounded-xl border border-crece-mint/60 bg-crece-mint-soft/70 px-3 py-1.5 text-sm font-semibold text-crece-ink hover:bg-crece-mint-soft dark:bg-emerald-950/40 dark:text-emerald-100 dark:border-emerald-500/40'

  if (external) {
    return (
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className={`${baseClass} ${className}`}
      >
        {learn.type === 'video' ? '▶ ' : ''}
        {label}
      </a>
    )
  }

  return (
    <Link to={url} className={`${baseClass} ${className}`}>
      {learn.type === 'video' ? '▶ ' : ''}
      {label}
    </Link>
  )
}

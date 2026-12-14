import { Link } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'
import { useEffect } from 'react'
import McpShell from '../components/McpShell.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

const btnPrimary =
  'w-full py-3 px-4 bg-crece-mint text-zinc-950 font-semibold rounded-xl hover:bg-crece-mint-hover shadow-sm ring-1 ring-black/10 dark:ring-white/20 transition-colors'
const btnSecondary =
  'w-full py-3 px-4 border border-black/10 dark:border-white/15 bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100 font-semibold rounded-xl hover:bg-gray-50 dark:hover:bg-zinc-800 transition-colors shadow-sm'

export default function McpLanding() {
  const { t } = useI18n()
  const posthog = usePostHog()
  useEffect(() => {
    posthog?.capture('mcp_landing_viewed')
  }, [posthog])

  return (
    <McpShell title={t('mcpLanding.headline')}>
      <h2 className="mb-4 text-center text-xl font-bold text-crece-ink sm:text-2xl">{t('mcpLanding.cardTitle')}</h2>
      <p className="mb-6 text-sm leading-relaxed text-crece-muted">{t('mcpLanding.body')}</p>
      <ul className="mb-8 space-y-2 text-sm text-crece-ink">
        <li>{t('mcpLanding.bullet1')}</li>
        <li>{t('mcpLanding.bullet2')}</li>
        <li>{t('mcpLanding.bullet3')}</li>
      </ul>
      <Link to="/" className={`${btnPrimary} mb-3 inline-flex justify-center`}>
        {t('mcpLanding.trialCta')}
      </Link>
      <Link to="/integrations/mcp/agents" className={`${btnSecondary} mb-3 inline-flex justify-center`}>
        {t('mcpLanding.agentsCta')}
      </Link>
      <p className="text-center text-sm text-crece-muted">
        {t('mcpLanding.docsLead')}{' '}
        <Link to="/integrations/mcp/docs" className="font-semibold text-zinc-900 underline-offset-2 hover:underline dark:text-zinc-100">
          {t('mcpLanding.docsLink')}
        </Link>
      </p>
    </McpShell>
  )
}

import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'
import McpShell from '../components/McpShell.jsx'
import { mcpPublicDiscovery } from '../api'
import { useI18n } from '../i18n/I18nContext.jsx'

const btnPrimary =
  'w-full py-3 px-4 bg-crece-mint text-zinc-950 font-semibold rounded-xl hover:bg-crece-mint-hover shadow-sm ring-1 ring-black/10 dark:ring-white/20 transition-colors'
const inputCls =
  'w-full border border-black/10 dark:border-white/15 rounded-xl px-3 py-2.5 bg-zinc-50 dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100 font-mono text-xs'

export default function McpAgents() {
  const { t } = useI18n()
  const posthog = usePostHog()
  const [disc, setDisc] = useState(null)
  const [copied, setCopied] = useState('')

  useEffect(() => {
    posthog?.capture('mcp_agents_viewed')
    mcpPublicDiscovery()
      .then(setDisc)
      .catch(() => setDisc(null))
  }, [posthog])

  const mcpUrl = disc?.mcp_url || 'https://app.crecerank.com/mcp'
  const cursorJson = JSON.stringify({ mcpServers: { crecerank: { url: mcpUrl } } }, null, 2)
  const claudeCmd = `claude mcp add --transport http crecerank ${mcpUrl}`

  const copy = async (key, text) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(key)
      posthog?.capture('mcp_connect_copied', { snippet: key })
    } catch {
      setCopied('')
    }
  }

  return (
    <McpShell title={t('mcpAgents.headline')}>
      <h2 className="mb-4 text-center text-xl font-bold text-crece-ink sm:text-2xl">{t('mcpAgents.cardTitle')}</h2>
      <p className="mb-5 text-sm text-crece-muted">{t('mcpAgents.body')}</p>
      <label className="mb-1.5 block text-sm font-medium text-crece-ink">{t('mcpAgents.urlLabel')}</label>
      <input className={`${inputCls} mb-2`} readOnly value={mcpUrl} />
      <button type="button" className={`${btnPrimary} mb-6`} onClick={() => copy('url', mcpUrl)}>
        {copied === 'url' ? t('mcpAgents.copied') : t('mcpAgents.copyUrl')}
      </button>
      <p className="mb-2 text-sm font-medium text-crece-ink">{t('mcpAgents.cursor')}</p>
      <textarea className={`${inputCls} mb-2 h-28 resize-none`} readOnly value={cursorJson} />
      <button type="button" className={`${btnPrimary} mb-6`} onClick={() => copy('cursor', cursorJson)}>
        {copied === 'cursor' ? t('mcpAgents.copied') : t('mcpAgents.copyCursor')}
      </button>
      <p className="mb-2 text-sm font-medium text-crece-ink">{t('mcpAgents.claudeCode')}</p>
      <input className={`${inputCls} mb-2`} readOnly value={claudeCmd} />
      <button type="button" className={`${btnPrimary} mb-6`} onClick={() => copy('claude', claudeCmd)}>
        {copied === 'claude' ? t('mcpAgents.copied') : t('mcpAgents.copyClaude')}
      </button>
      <p className="mb-2 text-sm font-medium text-crece-ink">{t('mcpAgents.claudeDesktop')}</p>
      <textarea className={`${inputCls} mb-2 h-28 resize-none`} readOnly value={cursorJson} />
      <button type="button" className={`${btnPrimary} mb-6`} onClick={() => copy('desktop', cursorJson)}>
        {copied === 'desktop' ? t('mcpAgents.copied') : t('mcpAgents.copyDesktop')}
      </button>
      <p className="mb-2 text-sm font-medium text-crece-ink">{t('mcpAgents.chatgpt')}</p>
      <p className="mb-6 text-sm text-crece-muted">{t('mcpAgents.chatgptHint')}</p>
      <p className="text-sm text-crece-muted">
        {t('mcpAgents.claudeDir')}{' '}
        <a
          className="font-semibold underline-offset-2 hover:underline"
          href="https://claude.ai/settings/connectors"
          target="_blank"
          rel="noreferrer"
        >
          claude.ai → Connectors
        </a>
      </p>
      <p className="mt-4 text-xs leading-relaxed text-crece-muted">{t('mcpAgents.scopes')}</p>
      <p className="mt-4 text-center text-sm text-crece-muted">
        <Link to="/integrations/mcp/docs" className="font-semibold hover:underline">
          {t('mcpAgents.docs')}
        </Link>
      </p>
    </McpShell>
  )
}

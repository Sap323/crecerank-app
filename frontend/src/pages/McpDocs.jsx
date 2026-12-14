import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useI18n } from '../i18n/I18nContext.jsx'
import BrandLogo from '../components/BrandLogo.jsx'

export default function McpDocs() {
  const { t } = useI18n()
  const { toolName } = useParams()
  const [md, setMd] = useState('')
  const [err, setErr] = useState('')

  const path = useMemo(
    () => (toolName ? `/mcp/docs/${encodeURIComponent(toolName)}.md` : '/mcp/docs.md'),
    [toolName],
  )

  useEffect(() => {
    setErr('')
    fetch(path)
      .then((r) => {
        if (!r.ok) throw new Error('missing')
        return r.text()
      })
      .then(setMd)
      .catch(() => setErr(t('mcpDocs.loadError')))
  }, [path, t])

  return (
    <div className="min-h-screen bg-crece-bg px-4 py-10 sm:px-6">
      <div className="mx-auto max-w-3xl">
        <Link to="/integrations/mcp" className="mb-6 inline-flex">
          <BrandLogo className="h-8" />
        </Link>
        <h1 className="mb-2 text-2xl font-extrabold text-crece-ink">{t('mcpDocs.title')}</h1>
        <p className="mb-6 text-sm text-crece-muted">{t('mcpDocs.intro')}</p>
        {err ? <p className="text-sm text-red-600">{err}</p> : null}
        <pre className="crece-card overflow-x-auto whitespace-pre-wrap p-6 text-sm leading-relaxed text-crece-ink">
          {md || t('common.loading')}
        </pre>
      </div>
    </div>
  )
}

import { useState } from 'react'
import { providerLabels } from '../api'
import { LLM_ICON_URLS } from '../llmAssets.js'

/**
 * @param {{ provider: string, size?: 'sm' | 'md' }} props
 */
export function LlmProviderIcon({ provider, size = 'md' }) {
  const src = LLM_ICON_URLS[provider] || LLM_ICON_URLS.chatgpt
  const label = providerLabels[provider] || provider
  const initial = (label || '?').charAt(0).toUpperCase()
  const [broken, setBroken] = useState(false)

  const box = size === 'sm' ? 'h-9 w-9 rounded-lg' : 'h-11 w-11 rounded-xl'
  const img = size === 'sm' ? 'h-5 w-5' : 'h-8 w-8'
  const letter = size === 'sm' ? 'text-xs' : 'text-sm'

  return (
    <span
      className={`flex shrink-0 items-center justify-center bg-white border border-gray-200 shadow-sm overflow-hidden ${box}`}
      aria-label={label}
      role="img"
    >
      {!broken ? (
        <img src={src} alt="" className={`${img} object-contain`} onError={() => setBroken(true)} />
      ) : (
        <span className={`font-bold text-crece-muted ${letter}`} aria-hidden>
          {initial}
        </span>
      )}
    </span>
  )
}

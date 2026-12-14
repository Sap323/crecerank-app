import { useEffect, useMemo, useRef, useState } from 'react'
import {
  MAX_BLOCKS_RENDER,
  MAX_TABLE_ROWS,
  linkHostname,
  parseLlmMarkdownBlocks,
  ownBrandForLink,
  splitBrandHighlightParts,
  splitBrandMentionParts,
  tokenizeInlineMarkdown,
} from '../utils/llmMarkdownParse.js'
import { isVisuallyEmptyMarkdown } from '../utils/cloroEnrichedFormat.js'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'

const HEADING_CLASS = {
  1: 'text-xl font-bold mt-5 mb-2 text-crece-ink dark:text-zinc-100',
  2: 'text-lg font-bold mt-4 mb-2 text-crece-ink dark:text-zinc-100',
  3: 'text-base font-semibold mt-3 mb-1.5 text-crece-ink dark:text-zinc-100',
  4: 'text-[15px] font-semibold mt-3 mb-1 text-crece-ink dark:text-zinc-100',
  5: 'text-sm font-semibold mt-2 mb-1 text-crece-ink dark:text-zinc-100',
  6: 'text-sm font-semibold mt-2 mb-1 text-crece-muted dark:text-zinc-300',
}

function BrandMark({ children, domain, isOwnBrand = true }) {
  const style = isOwnBrand
    ? 'border-amber-300/90 bg-amber-100 text-amber-950 ring-1 ring-amber-400/35 dark:border-amber-500/40 dark:bg-amber-500/20 dark:text-amber-50 dark:ring-amber-400/35'
    : 'border-zinc-200 bg-zinc-100 text-crece-ink dark:border-zinc-600 dark:bg-zinc-800 dark:text-zinc-100'
  return (
    <mark
      className={`mx-0.5 inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 align-baseline text-[0.9em] font-semibold leading-none no-underline ${style}`}
    >
      <FaviconWithFallbacks
        hostOrUrl={domain}
        size={14}
        className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center overflow-hidden rounded-sm"
        imgClassName="h-3.5 w-3.5 rounded-sm object-contain"
        fallback={
          <span
            className={`inline-flex h-3.5 w-3.5 items-center justify-center rounded-sm text-[9px] font-bold ${
              isOwnBrand ? 'bg-amber-300/80 text-amber-950' : 'bg-zinc-300 text-zinc-700'
            }`}
            aria-hidden
          >
            {String(children || '?').trim().charAt(0).toUpperCase()}
          </span>
        }
      />
      {children}
    </mark>
  )
}

function CitationMark({ children }) {
  return (
    <span className="inline-block align-super text-[0.65rem] font-semibold text-zinc-500 dark:text-zinc-400 mx-0.5 tabular-nums">
      {children}
    </span>
  )
}

function truncateUrl(url, max = 64) {
  const s = String(url || '')
  if (s.length <= max) return s
  return `${s.slice(0, max - 1)}…`
}

/** Pill estilo Peec/Perplexity: dominio + favicon; hover muestra título y URL. */
function SourceLinkPill({ href, domain, title }) {
  const ref = useRef(null)
  const [open, setOpen] = useState(false)
  const [pos, setPos] = useState(null)
  const host = domain || linkHostname(href) || 'link'
  const tipTitle =
    title && title !== host && !/^https?:\/\//i.test(title) ? title : host

  useEffect(() => {
    if (!open || !ref.current) {
      setPos(null)
      return undefined
    }
    const update = () => {
      const r = ref.current.getBoundingClientRect()
      const width = 280
      const left = Math.min(
        Math.max(8, r.left + r.width / 2 - width / 2),
        window.innerWidth - width - 8,
      )
      const preferAbove = r.top > 140
      setPos({
        top: preferAbove ? r.top - 8 : r.bottom + 8,
        left,
        place: preferAbove ? 'above' : 'below',
        width,
      })
    }
    update()
    window.addEventListener('scroll', update, true)
    window.addEventListener('resize', update)
    return () => {
      window.removeEventListener('scroll', update, true)
      window.removeEventListener('resize', update)
    }
  }, [open])

  return (
    <span className="relative mx-0.5 inline-flex align-baseline">
      <a
        ref={ref}
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex max-w-[14rem] items-center gap-1 rounded-full border border-zinc-200/90 bg-zinc-100/90 px-1.5 py-0.5 text-[11px] font-medium text-zinc-600 no-underline transition-colors hover:border-zinc-300 hover:bg-zinc-200/80 hover:text-zinc-800 dark:border-zinc-600 dark:bg-zinc-800/80 dark:text-zinc-300 dark:hover:border-zinc-500 dark:hover:bg-zinc-700"
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
      >
        <FaviconWithFallbacks
          hostOrUrl={href}
          size={14}
          className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center"
          imgClassName="h-3.5 w-3.5 rounded-sm object-contain"
          fallback={<span className="inline-block h-3.5 w-3.5 rounded-sm bg-zinc-300 dark:bg-zinc-600" />}
        />
        <span className="truncate">{host}</span>
      </a>
      {open && pos ? (
        <span
          role="tooltip"
          className="pointer-events-none fixed z-[80] overflow-hidden rounded-lg border border-zinc-200 bg-white shadow-lg ring-1 ring-black/5 dark:border-zinc-600 dark:bg-zinc-900 dark:ring-white/10"
          style={
            pos.place === 'above'
              ? { bottom: `${window.innerHeight - pos.top}px`, left: pos.left, width: pos.width }
              : { top: pos.top, left: pos.left, width: pos.width }
          }
        >
          <span className="flex items-start gap-2 px-3 py-2.5">
            <FaviconWithFallbacks
              hostOrUrl={href}
              size={16}
              className="mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center"
              imgClassName="h-4 w-4 rounded-sm object-contain"
            />
            <span className="min-w-0 flex-1">
              <span className="block text-[12px] font-semibold leading-snug text-crece-ink line-clamp-3 dark:text-zinc-100">
                {tipTitle}
              </span>
              <span className="mt-1 block truncate text-[11px] text-crece-muted">{truncateUrl(href)}</span>
            </span>
          </span>
        </span>
      ) : null}
    </span>
  )
}

function renderBrandParts(parts, keyPrefix) {
  return parts.map((part, idx) => {
    if (typeof part === 'string') return part
    if (part?.type === 'brand') {
      return (
        <BrandMark
          key={`${keyPrefix}-b-${idx}`}
          domain={part.domain}
          isOwnBrand={part.isOwnBrand !== false}
        >
          {part.value}
        </BrandMark>
      )
    }
    return null
  })
}

function InlineMarkdown({ text, variations, brands, keyPrefix = 'inline', depth = 0 }) {
  if (depth > 12) return text
  const tokens = tokenizeInlineMarkdown(text)
  return tokens.map((token, idx) => {
    const key = `${keyPrefix}-${idx}`
    if (token.type === 'text') {
      const parts = brands?.length
        ? splitBrandMentionParts(token.value, brands)
        : splitBrandHighlightParts(token.value, variations)
      return (
        <span key={key}>{renderBrandParts(parts, key)}</span>
      )
    }
    if (token.type === 'bold') {
      return (
        <strong key={key} className="font-semibold text-crece-ink dark:text-zinc-100">
          <InlineMarkdown text={token.value} variations={variations} brands={brands} keyPrefix={`${key}-b`} depth={depth + 1} />
        </strong>
      )
    }
    if (token.type === 'italic') {
      return (
        <em key={key} className="italic">
          <InlineMarkdown text={token.value} variations={variations} brands={brands} keyPrefix={`${key}-i`} depth={depth + 1} />
        </em>
      )
    }
    if (token.type === 'code') {
      return (
        <code
          key={key}
          className="rounded bg-gray-100 px-1 py-0.5 text-[0.9em] font-mono text-crece-ink dark:bg-zinc-800 dark:text-zinc-100"
        >
          {token.value}
        </code>
      )
    }
    if (token.type === 'cite') {
      return <CitationMark key={key}>{token.value}</CitationMark>
    }
    if (token.type === 'link') {
      const ownBrand = ownBrandForLink(token, brands)
      if (ownBrand) {
        return (
          <a
            key={key}
            href={token.href}
            target="_blank"
            rel="noopener noreferrer"
            title={token.title || ownBrand.name}
            className="no-underline"
          >
            <BrandMark domain={ownBrand.domain || token.href} isOwnBrand>
              {token.text || ownBrand.name}
            </BrandMark>
          </a>
        )
      }
      return (
        <SourceLinkPill
          key={key}
          href={token.href}
          domain={token.text}
          title={token.title || token.text}
        />
      )
    }
    return null
  })
}

/** @param {{ text: string, variations?: string[], brands?: Array<object>, className?: string }} props */
export function LlmResponseMarkdown({ text, variations = [], brands = [], className = '' }) {
  const { blocks, truncated } = useMemo(() => {
    const all = parseLlmMarkdownBlocks(text)
    return {
      blocks: all.slice(0, MAX_BLOCKS_RENDER),
      truncated: all.length > MAX_BLOCKS_RENDER,
    }
  }, [text])
  if (!blocks.length) return null

  return (
    <div
      className={`llm-response-markdown min-w-0 break-words [overflow-wrap:anywhere] text-[15px] leading-relaxed text-crece-ink dark:text-zinc-100 ${className}`.trim()}
    >
      {blocks.map((block, idx) => {
        const key = `block-${idx}`
        if (block.type === 'hr') {
          return <hr key={key} className="my-4 border-gray-200 dark:border-zinc-700" />
        }
        if (block.type === 'heading') {
          const Tag = `h${Math.min(6, Math.max(1, block.level))}`
          const cls = HEADING_CLASS[block.level] || HEADING_CLASS[3]
          return (
            <Tag key={key} className={cls}>
              <InlineMarkdown text={block.text} variations={variations} brands={brands} keyPrefix={key} />
            </Tag>
          )
        }
        if (block.type === 'ul') {
          const items = (block.items || [])
            .map((item) => String(item || '').trim())
            .filter((item) => item && !isVisuallyEmptyMarkdown(item))
          if (!items.length) return null
          return (
            <ul key={key} className="mb-3 list-disc space-y-1.5 pl-5 marker:text-crece-muted">
              {items.map((item, itemIdx) => (
                <li key={`${key}-${itemIdx}`}>
                  <InlineMarkdown text={item} variations={variations} brands={brands} keyPrefix={`${key}-${itemIdx}`} />
                </li>
              ))}
            </ul>
          )
        }
        if (block.type === 'ol') {
          const items = (block.items || [])
            .map((item) => String(item || '').trim())
            .filter((item) => item && !isVisuallyEmptyMarkdown(item))
          if (!items.length) return null
          return (
            <ol key={key} className="mb-3 list-decimal space-y-1.5 pl-5 marker:font-medium marker:text-crece-muted">
              {items.map((item, itemIdx) => (
                <li key={`${key}-${itemIdx}`}>
                  <InlineMarkdown text={item} variations={variations} brands={brands} keyPrefix={`${key}-${itemIdx}`} />
                </li>
              ))}
            </ol>
          )
        }
        if (block.type === 'table') {
          const header = block.header || []
          const rows = (block.rows || []).slice(0, MAX_TABLE_ROWS)
          const colCount = Math.max(header.length, ...rows.map((r) => r.length), 1)
          return (
            <div
              key={key}
              className="mb-4 max-w-full overflow-x-auto overscroll-x-contain rounded-xl border border-gray-200 dark:border-zinc-700 [-webkit-overflow-scrolling:touch] [overflow-wrap:normal] break-normal"
            >
              <table className="w-max min-w-full text-sm border-collapse">
                {header.length > 0 ? (
                  <thead>
                    <tr className="bg-gray-50 dark:bg-zinc-800/80">
                      {header.map((cell, ci) => (
                        <th
                          key={`${key}-h-${ci}`}
                          className="whitespace-nowrap border-b border-gray-200 px-3 py-2 text-left text-xs font-semibold text-crece-ink dark:border-zinc-700 dark:text-zinc-100"
                        >
                          <InlineMarkdown text={cell} variations={variations} brands={brands} keyPrefix={`${key}-h-${ci}`} />
                        </th>
                      ))}
                    </tr>
                  </thead>
                ) : null}
                <tbody>
                  {rows.map((row, ri) => (
                    <tr key={`${key}-r-${ri}`} className="border-b border-gray-100 last:border-0 dark:border-zinc-800">
                      {Array.from({ length: colCount }).map((_, ci) => (
                        <td
                          key={`${key}-r-${ri}-c-${ci}`}
                          className="min-w-[8rem] px-3 py-2 align-top text-[13px] leading-snug text-crece-ink dark:text-zinc-100"
                        >
                          <InlineMarkdown
                            text={row[ci] || '—'}
                            variations={variations}
                            brands={brands}
                            keyPrefix={`${key}-r-${ri}-c-${ci}`}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
        return (
          <p key={key} className="mb-3 last:mb-0 whitespace-pre-wrap">
            <InlineMarkdown text={block.text} variations={variations} brands={brands} keyPrefix={key} />
          </p>
        )
      })}
      {truncated ? (
        <p className="text-xs text-crece-muted italic">…</p>
      ) : null}
    </div>
  )
}

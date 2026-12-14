import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import {
  adminContentStudioAnalyze,
  adminContentStudioGenerate,
  adminContentStudioGenerateImages,
  adminContentStudioGetRun,
  adminContentStudioLatest,
  adminContentStudioStop,
  contentStudioAnalyze,
  contentStudioGenerate,
  contentStudioGetRun,
  contentStudioLatest,
  contentStudioStop,
  listBrands,
} from '../api'
import PageLoadingSplash from '../components/PageLoadingSplash.jsx'
import ScanSectionLoading from '../components/ScanSectionLoading.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

const POLL_MS = 3000

function brandLabel(b) {
  return (b?.official_name || b?.display_name || b?.url || b?.id || '').replace(/^https?:\/\//, '')
}

function fmtNum(n) {
  if (n == null || n === '') return '—'
  const v = Number(n)
  return Number.isFinite(v) ? v.toLocaleString() : '—'
}

function isStoppingMessage(msg) {
  const text = String(msg || '').trim()
  return text.startsWith('Deteniendo') || text === 'Detenido.' || text === 'Detenido'
}

function isZeroVolume(n) {
  if (n == null || n === '') return true
  const v = Number(n)
  return !Number.isFinite(v) || v <= 0
}

function formatVolume(n, t) {
  return isZeroVolume(n) ? t('volumeZero') : fmtNum(n)
}

function HintLabel({ label, hint }) {
  return (
    <dt className="relative z-20 text-crece-muted" title={hint}>
      <span className="group/hint relative inline-flex max-w-full items-center gap-1">
        <span className="cursor-help underline decoration-dotted underline-offset-2">{label}</span>
        <span
          className="inline-flex h-3.5 w-3.5 shrink-0 cursor-help items-center justify-center rounded-full bg-crece-mint/40 text-[9px] font-bold leading-none text-emerald-800"
          aria-hidden="true"
        >
          ?
        </span>
        <span
          role="tooltip"
          className="pointer-events-none invisible absolute bottom-[calc(100%+6px)] left-0 z-50 w-64 rounded-lg bg-zinc-950 px-2.5 py-2 text-[11px] font-normal leading-snug text-white opacity-0 shadow-lg group-hover/hint:visible group-hover/hint:opacity-100 group-focus-within/hint:visible group-focus-within/hint:opacity-100 dark:bg-zinc-100 dark:text-zinc-950"
        >
          {hint}
        </span>
      </span>
    </dt>
  )
}

function KeywordListLoading({ label }) {
  return (
    <PageLoadingSplash
      ariaLabel={label}
      title={label}
      quipIntervalMs={5600}
    />
  )
}

function stripDisclaimer(htmlDoc) {
  return String(htmlDoc || '').replace(/<aside class="cs-disclaimer">[\s\S]*?<\/aside>/gi, '')
}

function stripCarousel(htmlDoc) {
  return String(htmlDoc || '').replace(/<section class="cs-carousel"[\s\S]*?<\/section>/gi, '')
}

function assetSrc(asset) {
  if (!asset?.data_base64) return ''
  return `data:${asset.mime || 'image/jpeg'};base64,${asset.data_base64}`
}

function CarouselLightbox({ slides, index, onClose, onPrev, onNext, t }) {
  useEffect(() => {
    if (index == null) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
      if (e.key === 'ArrowLeft') onPrev()
      if (e.key === 'ArrowRight') onNext()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [index, onClose, onPrev, onNext])
  if (index == null || !slides[index]) return null
  const src = assetSrc(slides[index])
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t('carousel')}
      className="fixed inset-0 z-[80] flex items-center justify-center bg-black/80 p-4"
      onClick={onClose}
    >
      <button
        type="button"
        aria-label={t('prevSlide')}
        className="absolute left-3 top-1/2 z-10 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full bg-white text-2xl font-bold text-zinc-950 shadow"
        onClick={(e) => {
          e.stopPropagation()
          onPrev()
        }}
      >
        ‹
      </button>
      {src ? (
        <img
          src={src}
          alt={slides[index].heading || ''}
          className="max-h-[90vh] max-w-[min(92vw,28rem)] object-contain"
          onClick={(e) => e.stopPropagation()}
        />
      ) : null}
      <button
        type="button"
        aria-label={t('nextSlide')}
        className="absolute right-3 top-1/2 z-10 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full bg-white text-2xl font-bold text-zinc-950 shadow"
        onClick={(e) => {
          e.stopPropagation()
          onNext()
        }}
      >
        ›
      </button>
      <button
        type="button"
        aria-label={t('closeSlide')}
        className="absolute right-4 top-4 rounded-full bg-white px-3 py-1 text-sm font-semibold text-zinc-950"
        onClick={onClose}
      >
        ✕
      </button>
    </div>
  )
}

function gapClass(status) {
  const base = 'inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold'
  if (status === 'covered') return `${base} bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200`
  if (status === 'weak') return `${base} bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200`
  return `${base} bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200`
}

const GAP_ORDER = { gap: 0, weak: 1, covered: 2 }

function gapStatus(row) {
  return row?.analysis?.gap_status || 'gap'
}

function sortKeywordsByGap(rows) {
  return [...(rows || [])].sort((a, b) => {
    const da = GAP_ORDER[gapStatus(a)] ?? 9
    const db = GAP_ORDER[gapStatus(b)] ?? 9
    if (da !== db) return da - db
    return (a.rank || 99) - (b.rank || 99)
  })
}

function IconChevron({ open }) {
  return (
    <svg
      className={`h-4 w-4 shrink-0 transition-transform ${open ? 'rotate-0' : '-rotate-90'}`}
      viewBox="0 0 20 20"
      fill="currentColor"
      aria-hidden="true"
    >
      <path
        fillRule="evenodd"
        d="M5.23 7.21a.75.75 0 011.06.02L10 11.17l3.71-3.94a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
        clipRule="evenodd"
      />
    </svg>
  )
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text || '')
    return true
  } catch {
    return false
  }
}

const FAKE_DR = /El DR medio(?: de Ahrefs)?(?: \(dominios medidos del top 10\)| del top 10)? es \d+\.?|Average (?:Ahrefs )?DR of the measured top-10 domains is \d+\.?|Average domain rating of the top 10 is \d+\.?/i

function topRefs(analysis) {
  const urls = Array.isArray(analysis?.top_urls) ? analysis.top_urls : []
  return urls.filter((row) => row?.url).slice(0, 3)
}

function KeywordCard({
  row,
  t,
  onGenerate,
  onGenerateImages,
  generating,
  isGeneratingArticle,
  isGeneratingImages,
  copied,
  onCopy,
  showCarousel = true,
  expanded = false,
  onToggle,
}) {
  const analysis = row.analysis || {}
  const just = analysis.justification || {}
  const reasons = (Array.isArray(just.reasons) ? just.reasons : [])
    .filter((reason) => reason && reason !== just.headline && !FAKE_DR.test(reason))
    .map((reason) =>
      /unas 0 búsquedas|about 0 monthly/i.test(reason) ? t('volumeZero') : reason,
    )
  const refs = topRefs(analysis)
  const article = row.article && row.article.html ? row.article : null
  const slides = Array.isArray(article?.carousel) ? article.carousel : []
  const [lightbox, setLightbox] = useState(null)
  const open = Boolean(expanded)
  const hasArticle = Boolean(article)
  const contentState = isGeneratingArticle || isGeneratingImages ? 'generating' : hasArticle ? 'ready' : 'pending'
  const generateBtnClass = hasArticle
    ? 'rounded-xl bg-crece-mint-ink px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-crece-mint-ink-hover disabled:opacity-50'
    : 'rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 hover:bg-crece-mint-hover disabled:opacity-50 dark:ring-white/15'

  return (
    <article
      data-keyword-card
      data-content-state={contentState}
      className={`overflow-visible rounded-2xl border p-4 shadow-sm ${
        hasArticle
          ? 'border-crece-mint/50 bg-crece-mint-soft dark:border-crece-mint/30 dark:bg-crece-mint/10'
          : 'border-black/[0.08] bg-white/80 dark:border-white/10 dark:bg-zinc-900/60'
      }`}
    >
      <div className="flex items-start gap-2">
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-label={open ? t('collapse') : t('expand')}
          className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-crece-muted hover:bg-black/[0.04] dark:hover:bg-white/[0.06]"
        >
          <IconChevron open={open} />
        </button>
        <div className="flex min-w-0 flex-1 flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <button
            type="button"
            onClick={onToggle}
            aria-expanded={open}
            className="min-w-0 flex-1 rounded-lg text-left hover:bg-black/[0.02] dark:hover:bg-white/[0.03]"
          >
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-base font-semibold text-crece-ink dark:text-zinc-100">{row.keyword}</p>
              <span className={gapClass(analysis.gap_status)}>{t(`gap_${analysis.gap_status || 'gap'}`)}</span>
              {isGeneratingArticle || isGeneratingImages ? (
                <span
                  className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-crece-mint/40 border-t-crece-mint-ink"
                  aria-hidden="true"
                />
              ) : null}
            </div>
            <p className="mt-1 text-sm text-crece-muted">{just.headline || t('noJustification')}</p>
          </button>
          <div className="flex shrink-0 items-start gap-2 sm:flex-col sm:items-end">
            <button
              type="button"
              onClick={() => onGenerate(row)}
              disabled={generating || isGeneratingImages}
              className={`inline-flex items-center justify-center gap-2 ${generateBtnClass}`}
            >
              {isGeneratingArticle ? (
                <span
                  className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent"
                  aria-hidden="true"
                />
              ) : null}
              {isGeneratingArticle ? t('generating') : article ? t('regenerate') : t('generate')}
            </button>
            {showCarousel && article && !isGeneratingArticle ? (
              <button
                type="button"
                onClick={() => onGenerateImages(row)}
                disabled={generating || isGeneratingImages}
                className="inline-flex items-center justify-center gap-2 rounded-xl border border-crece-mint-ink/20 bg-white px-4 py-2 text-sm font-semibold text-crece-mint-ink shadow-sm hover:bg-crece-mint-soft disabled:opacity-50 dark:border-crece-mint/30 dark:bg-zinc-900 dark:text-crece-mint dark:hover:bg-zinc-800"
              >
                {isGeneratingImages ? (
                  <span
                    className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent"
                    aria-hidden="true"
                  />
                ) : null}
                {isGeneratingImages ? t('generatingImages') : slides.length ? t('regenerateImages') : t('generateImages')}
              </button>
            ) : null}
          </div>
        </div>
      </div>

      {isGeneratingArticle || isGeneratingImages ? (
        <ScanSectionLoading
          className="mt-4"
          label={isGeneratingImages ? t('generatingImages') : t('generating')}
        />
      ) : null}

      {open ? (
        <>
      <dl className="mt-3 grid grid-cols-2 gap-3 overflow-visible text-xs sm:grid-cols-4">
        <div className="overflow-visible">
          <dt className="text-crece-muted">{t('volume')}</dt>
          <dd className="font-semibold text-crece-ink dark:text-zinc-100">{formatVolume(row.volume, t)}</dd>
        </div>
        <div className="relative z-20 overflow-visible">
          <HintLabel label={t('type')} hint={t('typeHint')} />
          <dd className="font-semibold text-crece-ink dark:text-zinc-100">{t(`type_${analysis.content_type || 'guide'}`)}</dd>
        </div>
        <div className="relative z-20 overflow-visible">
          <HintLabel label={t('targetWords')} hint={t('targetHint')} />
          <dd className="font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
            {fmtNum(analysis.target_word_count)}
          </dd>
        </div>
        <div>
          <dt className="text-crece-muted">{t('position')}</dt>
          <dd className="font-semibold tabular-nums text-crece-ink dark:text-zinc-100">
            {analysis.brand_position ? `#${analysis.brand_position}` : t('notRanking')}
          </dd>
        </div>
      </dl>

      {reasons.length ? (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-crece-ink dark:text-zinc-200">
          {reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      ) : null}

      {refs.length ? (
        <div className="mt-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-crece-muted">{t('top3')}</p>
          <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm">
            {refs.map((item) => (
              <li key={item.url}>
                <a
                  href={item.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="font-medium text-crece-mint-hover underline-offset-2 hover:underline"
                >
                  {item.title || item.domain || item.url}
                </a>
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      <p className="mt-3 rounded-xl bg-amber-50 px-3 py-2 text-sm font-medium leading-snug text-amber-950 dark:bg-amber-300/15 dark:text-amber-100">
        {t('disclaimer')}
      </p>

      {row.error_message && !isStoppingMessage(row.error_message) ? (
        <p className="mt-3 text-sm text-red-600 dark:text-red-400">{row.error_message}</p>
      ) : null}

      {article && !isGeneratingArticle ? (
        <div className="mt-4 space-y-4 border-t border-gray-100 pt-4 dark:border-white/10">
          <div className="flex flex-wrap items-center gap-3">
            <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">{article.title}</p>
            <span className="text-xs text-crece-muted">
              {t('wordsOut', { n: fmtNum(article.word_count), target: fmtNum(article.target_word_count) })}
            </span>
            <button
              type="button"
              onClick={() => onCopy(row.id, stripDisclaimer(article.html))}
              className="text-xs font-semibold text-crece-mint-hover hover:underline"
            >
              {copied === row.id ? t('copied') : t('copyHtml')}
            </button>
          </div>
          <div
            className="overflow-visible rounded-xl bg-white px-4 py-3 text-crece-ink dark:bg-zinc-950 dark:text-zinc-100"
            dangerouslySetInnerHTML={{
              __html: showCarousel ? stripDisclaimer(article.html) : stripCarousel(stripDisclaimer(article.html)),
            }}
            onClick={(e) => {
              const img = e.target.closest?.('.cs-carousel-slide img')
              if (!img || !slides.length) return
              const all = [...e.currentTarget.querySelectorAll('.cs-carousel-slide img')]
              const i = all.indexOf(img)
              if (i >= 0) setLightbox(i)
            }}
          />
          {showCarousel && slides.length && !String(article.html || '').includes('cs-carousel') ? (
            <div>
              <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-crece-muted">{t('carousel')}</p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {slides.map((slide, i) => {
                  const src = assetSrc(slide)
                  return (
                    <button
                      key={`${row.id}-slide-${i}`}
                      type="button"
                      onClick={() => setLightbox(i)}
                      className="overflow-hidden rounded-xl border border-black/5 bg-white text-left dark:border-white/10 dark:bg-zinc-950"
                    >
                      {src ? <img src={src} alt={slide.heading || ''} className="aspect-[4/5] w-full object-contain" /> : null}
                    </button>
                  )
                })}
              </div>
            </div>
          ) : null}
          <CarouselLightbox
            slides={slides}
            index={lightbox}
            onClose={() => setLightbox(null)}
            onPrev={() => setLightbox((i) => (i == null || !slides.length ? i : (i + slides.length - 1) % slides.length))}
            onNext={() => setLightbox((i) => (i == null || !slides.length ? i : (i + 1) % slides.length))}
            t={t}
          />
        </div>
      ) : null}
        </>
      ) : null}
    </article>
  )
}

export default function AdminContentStudio({
  brandId: forcedBrandId = '',
  hideBrandPicker = false,
  showCarousel = true,
  useUserApi = false,
} = {}) {
  const { t } = useI18n()
  const cs = (k, vars) => t(`adminTesting.contentStudio.${k}`, vars)
  useOutletContext()
  const studio = useMemo(
    () =>
      useUserApi
        ? {
            latest: contentStudioLatest,
            getRun: contentStudioGetRun,
            analyze: contentStudioAnalyze,
            generate: contentStudioGenerate,
            stop: contentStudioStop,
          }
        : {
            latest: adminContentStudioLatest,
            getRun: adminContentStudioGetRun,
            analyze: adminContentStudioAnalyze,
            generate: adminContentStudioGenerate,
            stop: adminContentStudioStop,
          },
    [useUserApi],
  )

  const [brands, setBrands] = useState([])
  const [brandId, setBrandId] = useState('')
  const [run, setRun] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [loadError, setLoadError] = useState('')
  const [copied, setCopied] = useState('')
  const [generatingId, setGeneratingId] = useState('')
  const [generatingImagesId, setGeneratingImagesId] = useState('')
  const [expandedId, setExpandedId] = useState('')
  const [gapFilter, setGapFilter] = useState('all')
  const [loadingLatest, setLoadingLatest] = useState(true)
  const stopRequestedRef = useRef(false)
  const loadSeqRef = useRef(0)

  const running = Boolean(run?.running)
  const keywords = useMemo(() => (Array.isArray(run?.keywords) ? run.keywords : []), [run])
  const visibleKeywords = useMemo(() => {
    const ordered = sortKeywordsByGap(keywords)
    if (gapFilter === 'all') return ordered
    return ordered.filter((row) => gapStatus(row) === gapFilter)
  }, [keywords, gapFilter])
  const waitingOnJob = running || Boolean(generatingId) || Boolean(generatingImagesId)

  const applyRun = (next) => {
    if (!next) {
      if (!stopRequestedRef.current) setRun(null)
      return
    }
    if (stopRequestedRef.current && next.running) return
    if (isStoppingMessage(next.error_message)) {
      setRun({
        ...next,
        running: false,
        status: next.status === 'analyzing' || next.status === 'generating' ? 'ready' : next.status,
        error_message: null,
        progress: { ...(next.progress || {}), phase: 'ready' },
        keywords: (next.keywords || []).map((k) =>
          k.status === 'generating'
            ? { ...k, status: k.article?.html ? 'ready' : 'pending', error_message: null }
            : k,
        ),
      })
      return
    }
    setRun(next)
  }

  const loadBrands = useCallback(() => {
    if (hideBrandPicker && forcedBrandId) {
      setBrandId(String(forcedBrandId))
      return
    }
    listBrands()
      .then((d) => {
        const list = Array.isArray(d?.brands) ? d.brands : []
        setBrands(list)
        setBrandId((prev) => {
          if (forcedBrandId && list.some((b) => String(b.id) === String(forcedBrandId))) return String(forcedBrandId)
          if (prev && list.some((b) => String(b.id) === prev)) return prev
          const active = list.find((b) => b.is_active) || list[0]
          return active ? String(active.id) : ''
        })
      })
      .catch((e) => {
        setLoadError(e.message || t('adminTesting.contentStudio.loadError'))
        setLoadingLatest(false)
      })
  }, [t, hideBrandPicker, forcedBrandId])

  useEffect(() => {
    loadBrands()
  }, [loadBrands])

  const refreshLatest = useCallback(
    async (id = brandId) => {
      if (!id) {
        setLoadingLatest(false)
        return
      }
      const seq = ++loadSeqRef.current
      setLoadingLatest(true)
      try {
        const d = await studio.latest({ brandId: id })
        if (seq !== loadSeqRef.current) return
        applyRun(d?.run || null)
      } finally {
        if (seq === loadSeqRef.current) setLoadingLatest(false)
      }
    },
    [brandId, studio],
  )

  useEffect(() => {
    if (!brandId) return
    refreshLatest(brandId).catch((e) => {
      setLoadError(e.message || '')
      setLoadingLatest(false)
    })
  }, [brandId, refreshLatest])

  useEffect(() => {
    if (!run?.id || !waitingOnJob) return undefined
    const timer = setInterval(() => {
      studio.getRun(run.id)
        .then((d) => applyRun(d))
        .catch(() => {})
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [run?.id, waitingOnJob, studio])

  const analyze = async () => {
    if (!brandId) return
    stopRequestedRef.current = false
    loadSeqRef.current += 1
    setLoadingLatest(false)
    setBusy(true)
    setError('')
    try {
      const d = await studio.analyze({ brandId })
      applyRun(d)
    } catch (e) {
      setError(e.message || cs('error'))
    } finally {
      setBusy(false)
    }
  }

  const generate = async (row) => {
    if (!run?.id || !row?.id) return
    stopRequestedRef.current = false
    setGeneratingImagesId('')
    setGeneratingId(row.id)
    setError('')
    try {
      const d = await studio.generate(run.id, row.id)
      applyRun(d)
      const kw = (d?.keywords || []).find((k) => k.id === row.id)
      if (!d?.running || kw?.status === 'ready' || kw?.status === 'failed') {
        setGeneratingId('')
        if (kw?.article?.html) setExpandedId(row.id)
      }
    } catch (e) {
      if (stopRequestedRef.current) return
      setGeneratingId('')
      setError(e.message || cs('error'))
    }
  }

  const generateImages = async (row) => {
    if (!run?.id || !row?.id) return
    stopRequestedRef.current = false
    setGeneratingId('')
    setGeneratingImagesId(row.id)
    setError('')
    try {
      const d = await adminContentStudioGenerateImages(run.id, row.id)
      applyRun(d)
      const kw = (d?.keywords || []).find((k) => k.id === row.id)
      if (!d?.running || kw?.status === 'ready' || kw?.status === 'failed') setGeneratingImagesId('')
    } catch (e) {
      if (stopRequestedRef.current) return
      setGeneratingImagesId('')
      setError(e.message || cs('error'))
    }
  }

  useEffect(() => {
    const row = keywords.find((k) => k.id === generatingId || k.id === generatingImagesId)
    if (!row) return
    if (row.status !== 'ready' && row.status !== 'failed') return
    if (generatingId === row.id) {
      setGeneratingId('')
      if (row.article?.html) setExpandedId(row.id)
    }
    if (generatingImagesId === row.id) setGeneratingImagesId('')
  }, [keywords, generatingId, generatingImagesId])

  const stop = async () => {
    if (!run?.id) return
    stopRequestedRef.current = true
    setGeneratingId('')
    setGeneratingImagesId('')
    setBusy(false)
    setError('')
    setRun((prev) => {
      if (!prev) return prev
      return {
        ...prev,
        running: false,
        status: 'ready',
        error_message: null,
        progress: { ...(prev.progress || {}), phase: 'ready' },
        keywords: (prev.keywords || []).map((k) =>
          k.status === 'generating'
            ? { ...k, status: k.article?.html ? 'ready' : 'pending', error_message: null }
            : k,
        ),
      }
    })
    try {
      applyRun(await studio.stop(run.id))
    } catch (e) {
      setError(e.message || cs('error'))
    }
  }

  const onCopy = async (id, htmlDoc) => {
    if (await copyText(htmlDoc)) {
      setCopied(id)
      setTimeout(() => setCopied(''), 1500)
    }
  }

  const progress = run?.progress || {}
  const analyzing = run?.status === 'analyzing'
  const loadingList = Boolean(loadingLatest || analyzing || busy)

  return (
    <section className="crece-card space-y-5 overflow-visible p-4 sm:p-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{cs('title')}</h2>
          <p className="mt-1 max-w-3xl text-sm text-crece-muted">
            {useUserApi ? t('geoAccionables.studioIntro') : cs('intro')}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {hideBrandPicker ? null : (
            <label className="text-sm text-crece-muted">
              {cs('brand')}
              <select
                className="ml-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-100"
                value={brandId}
                onChange={(e) => setBrandId(e.target.value)}
              >
                {brands.map((b) => (
                  <option key={b.id} value={b.id}>
                    {brandLabel(b)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button
            type="button"
            onClick={analyze}
            disabled={!brandId || busy || analyzing}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 hover:bg-crece-mint-hover disabled:opacity-50 dark:ring-white/15"
          >
            {analyzing ? cs('analyzing') : cs('analyze')}
          </button>
          {running ? (
            <button
              type="button"
              onClick={stop}
              className="rounded-xl border border-gray-200 px-3 py-2 text-sm font-semibold text-crece-ink dark:border-white/10 dark:text-zinc-100"
            >
              {cs('stop')}
            </button>
          ) : null}
          {keywords.length && !loadingList ? (
            <label className="text-sm text-crece-muted">
              {cs('filterGap')}
              <select
                className="ml-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-100"
                value={gapFilter}
                onChange={(e) => setGapFilter(e.target.value)}
                aria-label={cs('filterGap')}
              >
                <option value="all">{cs('filterAll')}</option>
                <option value="gap">{cs('gap_gap')}</option>
                <option value="weak">{cs('gap_weak')}</option>
                <option value="covered">{cs('gap_covered')}</option>
              </select>
            </label>
          ) : null}
        </div>
      </div>

      {loadError ? <p className="text-sm text-red-600 dark:text-red-400">{loadError}</p> : null}
      {error ? <p className="text-sm text-red-600 dark:text-red-400">{error}</p> : null}

      {run?.error_message && !isStoppingMessage(run.error_message) ? (
        <p className="text-sm text-red-600 dark:text-red-400">{run.error_message}</p>
      ) : null}

      {loadingList ? (
        <KeywordListLoading label={analyzing || busy ? cs('analyzing') : cs('loadingList')} />
      ) : (
        <>
          {!keywords.length ? <p className="text-sm text-crece-muted">{cs('empty')}</p> : null}

          {!visibleKeywords.length && keywords.length ? (
            <p className="text-sm text-crece-muted">{cs('filterEmpty')}</p>
          ) : null}

          <div className="space-y-4">
            {visibleKeywords.map((row) => {
              const imagesJob = generatingImagesId === row.id || (row.status === 'generating' && progress.phase === 'images')
              const articleJob =
                generatingId === row.id || (row.status === 'generating' && !imagesJob)
              const otherJob =
                (Boolean(generatingId) && generatingId !== row.id) ||
                (Boolean(generatingImagesId) && generatingImagesId !== row.id) ||
                keywords.some((k) => k.id !== row.id && k.status === 'generating')
              return (
                <KeywordCard
                  key={row.id}
                  row={row}
                  t={cs}
                  onGenerate={generate}
                  onGenerateImages={generateImages}
                  generating={analyzing || otherJob}
                  isGeneratingArticle={articleJob}
                  isGeneratingImages={imagesJob}
                  copied={copied}
                  onCopy={onCopy}
                  showCarousel={showCarousel}
                  expanded={expandedId === row.id}
                  onToggle={() => setExpandedId((prev) => (prev === row.id ? '' : row.id))}
                />
              )
            })}
          </div>
        </>
      )}
    </section>
  )
}

import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  PlaybookPreviewContentIntegrated,
  PlaybookPreviewGeoSections,
} from './GeoPlaybookPreviewSections.jsx'
import { computeFortnightProgressLive, computeMonthProgressLive } from '../utils/geoPlaybookUtils.js'
import {
  fortnightEstimatedRange,
  fortnightWeekLabel,
  playbookFortnightTitle,
  playbookMonthFocus,
  playbookMonthTitle,
} from '../utils/geoPlaybookLabels.js'
import { isAppleIapApp, isIosApp } from '../utils/nativeApp.js'
import { profilePaymentsPath } from '../utils/profilePaymentsNav.js'

function IconChevron({ open }) {
  return (
    <svg
      className={`h-5 w-5 shrink-0 transition-transform ${open ? 'rotate-180' : 'rotate-0'}`}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      aria-hidden
    >
      <path d="M5 8l5 5 5-5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function FortnightBlock({
  fortnight,
  doneMap,
  t,
  isEn,
  localeTag,
  programAnchorAt,
  onToggleDone,
  readOnly,
  showLockedPlaceholder,
  savingId,
}) {
  const locked = Boolean(fortnight.locked)
  const blurred = Boolean(fortnight.blurred)
  const liveProgress = computeFortnightProgressLive(fortnight, doneMap)
  const weekLabel = fortnightWeekLabel(fortnight, isEn)
  const fortnightTitle = playbookFortnightTitle(fortnight, isEn)
  const dateRange = fortnightEstimatedRange(fortnight, programAnchorAt, localeTag)
  const interactive = !readOnly && !blurred && !locked

  if (locked && showLockedPlaceholder && !blurred) {
    return (
      <div className="mx-4 sm:mx-5 my-5 rounded-xl border border-black/10 dark:border-white/10 overflow-hidden bg-zinc-50/80 dark:bg-zinc-800/40">
        <div className="px-4 sm:px-5 py-3.5">
          <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
            {weekLabel} · {fortnightTitle}
          </p>
          {dateRange ? <p className="text-xs text-crece-muted mt-0.5">{dateRange}</p> : null}
          <p className="text-xs text-crece-muted mt-1">{t('geoPlaybook.lockedFortnightHint')}</p>
        </div>
      </div>
    )
  }

  const taskBody = (
    <>
      <PlaybookPreviewGeoSections
        sections={fortnight.geo_sections || []}
        doneMap={doneMap}
        t={t}
        onToggleDone={interactive ? onToggleDone : undefined}
        readOnly={!interactive}
        embedded
        savingId={savingId}
        isEn={isEn}
      />
      <PlaybookPreviewContentIntegrated
        content={fortnight.content_integrated || {}}
        t={t}
        isEn={isEn}
        embedded
        doneMap={doneMap}
        readOnly={!interactive}
        onToggleDone={interactive ? onToggleDone : undefined}
        savingId={savingId}
      />
    </>
  )

  return (
    <div className="mx-4 sm:mx-5 my-5 rounded-xl border border-black/10 dark:border-white/10 overflow-hidden shadow-sm">
      <div className="px-4 sm:px-5 py-3.5 border-b border-black/8 dark:border-white/10 bg-zinc-50/80 dark:bg-zinc-800/40">
        <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100">
          {weekLabel} · {fortnightTitle}
          {blurred ? (
            <span className="ml-2 inline-flex rounded-full bg-zinc-200/80 dark:bg-zinc-700/80 px-2 py-0.5 text-[11px] font-bold uppercase tracking-wide text-zinc-700 dark:text-zinc-200">
              {t('geoPlaybook.planLockedBadge')}
            </span>
          ) : null}
        </p>
        {dateRange ? <p className="text-xs text-crece-muted mt-0.5">{dateRange}</p> : null}
        <p className="text-xs text-crece-muted mt-0.5">
          {liveProgress.done}/{liveProgress.total} {t('geoAccionables.doneLower')}
        </p>
      </div>
      <div className="relative space-y-0 bg-white dark:bg-zinc-900/70">
        {blurred ? (
          <>
            <div className="pointer-events-none select-none blur-[6px] opacity-60 saturate-50">{taskBody}</div>
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-white/55 dark:bg-zinc-900/55 backdrop-blur-[2px] px-6 py-10 text-center">
              <p className="text-sm font-semibold text-crece-ink dark:text-zinc-100 max-w-sm">{t('geoPlaybook.blurTitle')}</p>
              <p className="text-xs text-crece-muted max-w-sm">{t('geoPlaybook.blurBody')}</p>
              {isIosApp() && !isAppleIapApp() ? null : (
                <Link
                  to={profilePaymentsPath()}
                  className="inline-flex items-center rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-crece-ink hover:opacity-90"
                >
                  {t('geoPlaybook.upgradeCta')}
                </Link>
              )}
            </div>
          </>
        ) : (
          taskBody
        )}
      </div>
    </div>
  )
}

function MonthAccordion({
  month,
  defaultOpen,
  doneMap,
  t,
  isEn,
  localeTag,
  programAnchorAt,
  onToggleDone,
  readOnly,
  showLockedPlaceholder,
  savingId = '',
}) {
  const [open, setOpen] = useState(defaultOpen)
  const progress = computeMonthProgressLive(month, doneMap)

  return (
    <section
      data-onboarding="geo-playbook-month"
      className={`rounded-2xl border overflow-hidden ${
        month.blurred
          ? 'border-zinc-200/80 dark:border-zinc-700/80 bg-zinc-50/50 dark:bg-zinc-900/40'
          : 'border-black/10 dark:border-white/10 bg-white dark:bg-zinc-900/70'
      }`}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full px-4 sm:px-5 py-4 flex items-start justify-between gap-3 text-left hover:bg-zinc-50/80 dark:hover:bg-zinc-800/40 transition-colors"
      >
        <div className="min-w-0">
          <p className="text-lg font-semibold text-crece-ink dark:text-zinc-100">
            {t('geoPlaybook.monthLabel', { n: month.month })} · {playbookMonthTitle(month, isEn)}
            {month.blurred ? (
              <span className="ml-2 text-xs font-semibold uppercase tracking-wide text-crece-muted">
                {t('geoPlaybook.planLockedBadge')}
              </span>
            ) : null}
          </p>
          <p className="text-sm text-crece-muted mt-0.5 line-clamp-2">{playbookMonthFocus(month, isEn)}</p>
          <p className="text-sm text-crece-muted mt-1">
            <span className="font-semibold text-amber-700 dark:text-amber-300">{progress.pending}</span>{' '}
            {t('geoAccionables.pendingLower')} ·{' '}
            <span className="font-semibold text-zinc-700 dark:text-zinc-300">{progress.done}</span>{' '}
            {t('geoAccionables.doneLower')}
          </p>
        </div>
        <IconChevron open={open} />
      </button>
      {open ? (
        <div className="border-t border-black/8 dark:border-white/10 pb-2 space-y-1">
          {(month.fortnights || []).map((fn) => (
            <FortnightBlock
              key={fn.fortnight_id}
              fortnight={fn}
              doneMap={doneMap}
              t={t}
              isEn={isEn}
              localeTag={localeTag}
              programAnchorAt={programAnchorAt}
              onToggleDone={onToggleDone}
              readOnly={readOnly}
              showLockedPlaceholder={showLockedPlaceholder}
              savingId={savingId}
            />
          ))}
        </div>
      ) : null}
    </section>
  )
}

export default function GeoPlaybookMonths({
  months = [],
  doneMap = {},
  t,
  isEn = false,
  localeTag = 'es-AR',
  programAnchorAt = '',
  onToggleDone,
  readOnly = false,
  showLockedPlaceholder = true,
  defaultOpenMonth = null,
  savingId = '',
}) {
  const list = useMemo(() => (Array.isArray(months) ? months : []), [months])
  if (!list.length) {
    return <p className="text-sm text-crece-muted">{t('geoPlaybook.emptyProgram')}</p>
  }

  return (
    <div data-onboarding="geo-playbook-program" className="space-y-4 max-w-5xl w-full">
      {list.map((month) => (
        <MonthAccordion
          key={month.id || month.month}
          month={month}
          defaultOpen={defaultOpenMonth != null && Number(month.month) === Number(defaultOpenMonth)}
          doneMap={doneMap}
          t={t}
          isEn={isEn}
          localeTag={localeTag}
          programAnchorAt={programAnchorAt}
          onToggleDone={onToggleDone}
          readOnly={readOnly}
          showLockedPlaceholder={showLockedPlaceholder}
          savingId={savingId}
        />
      ))}
    </div>
  )
}

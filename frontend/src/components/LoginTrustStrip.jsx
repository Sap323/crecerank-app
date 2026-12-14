import { useI18n } from '../i18n/I18nContext.jsx'

const TRUST_RATING = 4.9

/** Official G2 mark (Simple Icons path). Brand color only for recognition; decorative. */
function G2Mark({ className }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden>
      <path
        fill="#FF492C"
        d="M12 0a12 12 0 1 0 0 24 12 12 0 0 0 0-24Zm.122 5.143c.45 0 .9.044 1.342.132l-1.342 2.806C9.962 8.08 8.203 9.84 8.203 12s1.76 3.92 3.92 3.92c.937 0 1.844-.338 2.553-.951l1.483 2.572A6.856 6.856 0 0 1 5.266 12a6.856 6.856 0 0 1 6.856-6.856Zm3.498.49a1.262 1.262 0 0 1 .026 0c.427 0 .792.113 1.101.34.31.229.466.546.466.946 0 .639-.36 1.03-1.035 1.376l-.377.191c-.403.204-.602.385-.657.706h2.05v.85h-3.101v-.144c0-.526.103-.96.314-1.306.211-.345.576-.65 1.102-.917l.242-.117c.427-.216.538-.401.538-.625 0-.266-.228-.458-.6-.458-.44 0-.773.228-1.004.694l-.592-.595c.13-.279.338-.502.619-.675a1.7 1.7 0 0 1 .908-.266Zm-2.094 5.388h3.394l1.697 2.937-1.697 2.94-1.697-2.94H11.83l1.696-2.937Z"
      />
    </svg>
  )
}

function StarIcon({ className }) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="currentColor">
      <path d="M9.049 2.927c.3-.921 1.603-.921 1.902 0l1.07 3.292a1 1 0 00.95.69h3.462c.969 0 1.371 1.24.588 1.81l-2.8 2.034a1 1 0 00-.364 1.118l1.07 3.292c.3.921-.755 1.688-1.54 1.118l-2.8-2.034a1 1 0 00-1.175 0l-2.8 2.034c-.784.57-1.838-.197-1.539-1.118l1.07-3.292a1 1 0 00-.364-1.118L2.98 8.72c-.783-.57-.38-1.81.588-1.81h3.461a1 1 0 00.951-.69l1.07-3.292z" />
    </svg>
  )
}

/** Cinco estrellas con la quinta al ~90 % (4.9). */
function Stars49() {
  const sz = 'h-4 w-4'
  return (
    <div className="flex shrink-0 gap-px" aria-hidden>
      {[0, 1, 2, 3].map((i) => (
        <StarIcon key={i} className={`${sz} text-amber-400`} />
      ))}
      <div className={`relative shrink-0 overflow-hidden ${sz}`} style={{ width: '0.9rem' }}>
        <StarIcon className={`${sz} text-amber-400`} />
      </div>
    </div>
  )
}

function TrustRow({ children, className = '', panel }) {
  const align = panel ? 'justify-start' : 'justify-center sm:justify-start'
  return <li className={`flex items-center gap-2.5 text-zinc-600 dark:text-zinc-400 ${align} ${className}`}>{children}</li>
}

/**
 * @param {{ className?: string, variant?: 'default' | 'panel', hideSecurity?: boolean, hideRating?: boolean }} props
 */
export default function LoginTrustStrip({
  className = '',
  variant = 'default',
  hideSecurity = false,
  hideRating = false,
}) {
  const { t } = useI18n()
  const panel = variant === 'panel'
  const listTop = panel ? '' : 'border-t border-black/[0.06] pt-5 dark:border-white/10'

  return (
    <div
      className={`w-full max-w-md sm:px-0 ${panel ? 'max-w-none px-0' : 'mt-7 px-1 sm:mt-8'} ${className}`.trim()}
    >
      <ul
        className={`flex flex-col gap-3.5 sm:gap-3 ${listTop}`.trim()}
        aria-label={hideRating || hideSecurity ? undefined : t('login.trust.sectionAria')}
      >
        {hideRating ? null : (
          <li className={`flex ${panel ? 'justify-start' : 'justify-center'}`}>
            <div
              className={`flex max-w-full flex-row items-center gap-2.5 ${panel ? 'text-left' : 'justify-center text-center sm:justify-start sm:text-left'}`}
            >
              <span className="sr-only">{t('login.trust.ratingSr', { score: TRUST_RATING })}</span>
              <div className="flex items-center gap-2" aria-hidden>
                <G2Mark className="h-7 w-7 shrink-0" />
                <Stars49 />
              </div>
              <p className="text-sm font-semibold tabular-nums text-zinc-800 dark:text-zinc-100" aria-hidden>
                {TRUST_RATING}
                <span className="ml-1.5 text-xs font-medium text-zinc-500 dark:text-zinc-400">
                  {t('login.trust.ratingOutOf')}
                </span>
              </p>
            </div>
          </li>
        )}

        {hideSecurity ? null : (
          <TrustRow panel={panel}>
            <span
              className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-zinc-100 dark:bg-zinc-800/80"
              aria-hidden
            >
              <svg className="h-3.5 w-3.5 text-zinc-500 dark:text-zinc-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"
                />
              </svg>
            </span>
            <span className="text-xs">{t('login.trust.security')}</span>
          </TrustRow>
        )}
      </ul>
    </div>
  )
}

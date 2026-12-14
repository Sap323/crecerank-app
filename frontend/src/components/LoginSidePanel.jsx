import LoginTrustStrip from './LoginTrustStrip.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

const PUBLIC = import.meta.env.BASE_URL
const OPENAI_BADGE = `${PUBLIC}login-testimonials/openai-select-partner.png`

const REVIEWS = [
  {
    id: 'gonzalo',
    avatar: `${PUBLIC}login-testimonials/gonzalo-mordecki.png`,
  },
  {
    id: 'giorgio',
    avatar: `${PUBLIC}login-testimonials/giorgio-zamparelli.jpg`,
  },
]

function ReviewCard({ avatar, quote, name, role }) {
  return (
    <div className="flex w-full max-w-md gap-4 sm:max-w-lg">
      <img
        src={avatar}
        alt=""
        width={48}
        height={48}
        loading="lazy"
        decoding="async"
        className="h-12 w-12 shrink-0 rounded-full object-cover ring-1 ring-black/[0.08] dark:ring-white/15"
      />
      <div className="min-w-0 flex-1 pt-0.5 text-left">
        <blockquote className="text-sm leading-relaxed text-zinc-700 dark:text-zinc-200">
          <span className="text-zinc-400 dark:text-zinc-500" aria-hidden>
            “
          </span>
          {quote}
          <span className="text-zinc-400 dark:text-zinc-500" aria-hidden>
            ”
          </span>
        </blockquote>
        <footer className="mt-3">
          <cite className="not-italic text-sm font-semibold text-zinc-900 dark:text-zinc-100">{name}</cite>
          <p className="text-xs text-zinc-500 dark:text-zinc-400">{role}</p>
        </footer>
      </div>
    </div>
  )
}

export default function LoginSidePanel() {
  const { t } = useI18n()

  return (
    <aside
      className="flex w-full max-w-md flex-col items-center sm:max-w-lg"
      aria-label={t('login.reviewsPanel.sectionAria')}
    >
      <div className="order-1 mb-8 flex w-full items-center gap-3 self-stretch sm:gap-4 lg:order-2 lg:mb-0 lg:mt-10 lg:border-t lg:border-black/[0.08] lg:pt-8 dark:lg:border-white/10">
        <img
          src={OPENAI_BADGE}
          alt={t('login.trust.openaiPartnerAlt')}
          width={168}
          height={78}
          loading="lazy"
          decoding="async"
          className="h-auto w-[7.2rem] shrink-0 rounded-xl border border-black/80 bg-white sm:w-[8.4rem]"
        />
        <LoginTrustStrip variant="panel" hideSecurity className="min-w-0 flex-1" />
      </div>
      <div className="order-2 flex w-full flex-col gap-8 lg:order-1">
        {REVIEWS.map((review) => (
          <ReviewCard
            key={review.id}
            avatar={review.avatar}
            quote={t(`login.reviews.${review.id}.quote`)}
            name={t(`login.reviews.${review.id}.name`)}
            role={t(`login.reviews.${review.id}.role`)}
          />
        ))}
      </div>
      <div className="order-3 mt-8 w-full self-stretch text-left">
        <LoginTrustStrip variant="panel" hideRating className="w-full" />
      </div>
    </aside>
  )
}

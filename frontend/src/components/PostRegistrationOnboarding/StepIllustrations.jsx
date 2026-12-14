import { useI18n } from '../../i18n/I18nContext.jsx'

const CheckIcon = ({ size = 11 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="#023635" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d="M4.5 12.75l6 6 9-13.5" />
  </svg>
)

export function Step1Illustration({ compact = false }) {
  const { t } = useI18n()
  const prompts = [
    t('onboarding.postRegistration.illustrations.prompt1'),
    t('onboarding.postRegistration.illustrations.prompt2'),
    t('onboarding.postRegistration.illustrations.prompt3'),
  ]
  if (compact) {
    prompts.push(t('onboarding.postRegistration.illustrations.prompt4'))
  }

  return (
    <div className="relative w-full max-w-[520px]">
      <div className="w-full rounded-2xl border border-black/8 bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.04),0_24px_56px_rgba(2,54,53,0.18)] sm:p-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="text-[10px] font-semibold tracking-[0.08em] text-gray-500 sm:text-[11px]">
            {t('onboarding.postRegistration.illustrations.promptsLabel')}
          </div>
          <div className="rounded-full bg-[#E8FFF6] px-2.5 py-0.5 text-[11px] font-bold text-[#023635] sm:text-xs">
            {t('onboarding.postRegistration.illustrations.promptCount')}
          </div>
        </div>
        <div className="mb-3 flex items-center gap-2 rounded-[10px] bg-[#F4F5F3] px-2.5 py-2 sm:gap-2.5 sm:px-3 sm:py-2.5">
          <svg width="14" height="14" viewBox="0 0 24 24" className="shrink-0" fill="none" stroke="#6B7280" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M21 21l-5.197-5.197m0 0A7.5 7.5 0 105.196 5.196a7.5 7.5 0 0010.607 10.607z" />
          </svg>
          <div className="h-3.5 flex-1 overflow-hidden sm:h-4">
            <div className="anim-crBar1 h-full rounded bg-[#E8FFF6] border-r-2 border-[#2AFEB7]" />
          </div>
          <div className="anim-o2Caret h-3 w-0.5 shrink-0 bg-[#2AFEB7]" aria-hidden />
        </div>
        <div className="flex flex-col gap-2 sm:gap-2.5">
          {prompts.map((text, i) => (
            <div key={text} className={`flex items-center gap-2 sm:gap-2.5 anim-o2Row${i + 1}`}>
              <div className={`flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full bg-[#2AFEB7] sm:h-5 sm:w-5 anim-o2Chk${i + 1}`}>
                <CheckIcon size={compact ? 10 : 11} />
              </div>
              <div className="text-xs font-medium text-gray-700 sm:text-sm">{text}</div>
            </div>
          ))}
        </div>
        <div className="mt-3 flex items-center gap-1.5 text-xs font-semibold text-[#126F5C] sm:text-[13px]">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#126F5C" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M12 4.5v15m7.5-7.5h-15" />
          </svg>
          {t('onboarding.postRegistration.illustrations.addPrompt')}
        </div>
      </div>
      {!compact ? (
        <div className="absolute -right-6 -top-5 hidden sm:block">
          <div className="anim-o2Float">
            <div className="flex items-center gap-2 rounded-xl border border-black/8 bg-white px-3.5 py-2.5 shadow-[0_12px_32px_rgba(0,0,0,0.16)]">
              <img src="/onboarding/llm/openai.svg" alt="" className="h-4 w-4" aria-hidden />
              <div className="flex flex-col">
                <span className="text-[10px] font-semibold text-gray-500">CHATGPT</span>
                <span className="max-w-[160px] text-xs font-bold text-black">{t('onboarding.postRegistration.illustrations.chatgptHint')}</span>
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}

export function Step2Illustration({ compact = false }) {
  const { t } = useI18n()
  const rows = compact
    ? [
        { icon: '/onboarding/llm/openai.svg', text: t('onboarding.postRegistration.illustrations.chatgptVisible'), badge: t('onboarding.postRegistration.illustrations.badgeVisible'), badgeClass: 'bg-[#E8FFF6] text-[#023635]' },
        { icon: '/onboarding/llm/gemini.svg', text: t('onboarding.postRegistration.illustrations.geminiAbsent'), badge: t('onboarding.postRegistration.illustrations.badgeAbsent'), badgeClass: 'bg-red-100 text-red-700' },
        { icon: '/onboarding/llm/perplexity.png', text: t('onboarding.postRegistration.illustrations.perplexityRank'), badge: '#2', badgeClass: 'bg-[#E8FFF6] text-[#023635]' },
        { icon: '/onboarding/llm/google.svg', text: t('onboarding.postRegistration.illustrations.googleSource'), badge: t('onboarding.postRegistration.illustrations.badgeSource'), badgeClass: 'bg-[#E8FFF6] text-[#023635]' },
      ]
    : [
        { icon: '/onboarding/llm/openai.svg', text: t('onboarding.postRegistration.illustrations.chatgptVisible'), badge: t('onboarding.postRegistration.illustrations.badgeVisible'), badgeClass: 'bg-[#E8FFF6] text-[#023635]' },
        { icon: '/onboarding/llm/gemini.svg', text: t('onboarding.postRegistration.illustrations.geminiAbsent'), badge: t('onboarding.postRegistration.illustrations.badgeAbsent'), badgeClass: 'bg-red-100 text-red-700' },
        { icon: '/onboarding/llm/perplexity.png', text: t('onboarding.postRegistration.illustrations.perplexityRankLong'), badge: '#2', badgeClass: 'bg-[#E8FFF6] text-[#023635]' },
      ]

  return (
    <div className="relative w-full max-w-[560px]">
      <div className="w-full rounded-2xl border border-black/8 bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.04),0_24px_56px_rgba(2,54,53,0.18)] sm:p-5">
        <div className="mb-4 flex items-center gap-3 sm:gap-3.5">
          <div className="relative h-12 w-12 shrink-0 sm:h-14 sm:w-14">
            <svg width="100%" height="100%" viewBox="0 0 56 56" aria-hidden>
              <circle cx="28" cy="28" r="22" fill="none" stroke="#EDEFEC" strokeWidth="6" />
              <circle cx="28" cy="28" r="22" transform="rotate(-90 28 28)" fill="none" stroke="#2AFEB7" strokeWidth="6" strokeLinecap="round" strokeDasharray="138.2" className="anim-crRing origin-center" />
            </svg>
            <div className="anim-crNum absolute inset-0 flex items-center justify-center text-[11px] font-extrabold text-black tabular-nums">
              56,2%
            </div>
          </div>
          <div className="flex flex-col gap-0.5">
            <div className="text-[10px] font-semibold tracking-[0.08em] text-gray-500 sm:text-[11px]">
              {t('onboarding.postRegistration.illustrations.visibilityLabel')}
            </div>
            <div className="text-sm font-bold text-[#126F5C] sm:text-[14px]">
              {t('onboarding.postRegistration.illustrations.visibilityDelta')}
            </div>
          </div>
        </div>
        <div className="mb-2.5 text-[10px] font-semibold tracking-[0.08em] text-gray-500 sm:text-[11px]">
          {t('onboarding.postRegistration.illustrations.aiViewLabel')}
        </div>
        <div className="flex flex-col gap-2 sm:gap-2.5">
          {rows.map((row, i) => (
            <div key={row.text} className={`flex items-center gap-2 rounded-[10px] bg-[#F4F5F3] px-2.5 py-2 sm:gap-2.5 sm:px-3 sm:py-2.5 anim-o2Row${i + 1}`}>
              <img src={row.icon} alt="" className="h-4 w-4 shrink-0" aria-hidden />
              <span className="flex-1 text-left text-xs font-medium text-gray-700 sm:text-sm">{row.text}</span>
              <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold sm:text-[11px] ${row.badgeClass}`}>{row.badge}</span>
            </div>
          ))}
        </div>
      </div>
      {!compact ? (
        <div className="absolute -bottom-6 -left-8 hidden sm:block">
          <div className="anim-o2Float">
            <div className="flex flex-col gap-1 rounded-xl border border-black/8 bg-white px-3.5 py-2.5 shadow-[0_12px_32px_rgba(0,0,0,0.16)]">
              <span className="text-[10px] font-semibold tracking-[0.08em] text-gray-500">
                {t('onboarding.postRegistration.illustrations.competitorsLabel')}
              </span>
              <div className="flex items-center gap-2.5 rounded-lg bg-[#E8FFF6] px-2 py-1">
                <span className="text-xs font-bold text-black">#2 · {t('onboarding.postRegistration.illustrations.yourBrand')}</span>
                <span className="text-xs font-extrabold tabular-nums text-[#023635]">56,2%</span>
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}

export function Step3Illustration({ compact = false }) {
  const { t } = useI18n()
  const tasks = [
    {
      bg: 'bg-[#F3E8FF]',
      stroke: '#7C3AED',
      icon: 'M17.25 6.75L22.5 12l-5.25 5.25m-10.5 0L1.5 12l5.25-5.25',
      text: t('onboarding.postRegistration.illustrations.task1'),
      anim: 'anim-o2Str1',
      check: 'anim-crTaskOn1',
    },
    {
      bg: 'bg-blue-100',
      stroke: '#2563EB',
      icon: 'M13.19 8.688a4.5 4.5 0 011.242 7.244l-4.5 4.5a4.5 4.5 0 01-6.364-6.364l1.757-1.757m13.35-.622l1.757-1.757a4.5 4.5 0 00-6.364-6.364l-4.5 4.5a4.5 4.5 0 001.242 7.244',
      text: t('onboarding.postRegistration.illustrations.task2'),
      anim: 'anim-o2Str2',
      check: 'anim-crTaskOn2',
    },
    {
      bg: 'bg-orange-100',
      stroke: '#EA580C',
      icon: 'M12 20.25c4.97 0 9-3.694 9-8.25s-4.03-8.25-9-8.25S3 7.444 3 12c0 2.104.859 4.023 2.273 5.48.432.447.74 1.04.586 1.641a4.483 4.483 0 01-.923 1.785A5.969 5.969 0 006 21c1.282 0 2.47-.402 3.445-1.087.81.22 1.668.337 2.555.337z',
      text: t('onboarding.postRegistration.illustrations.task3'),
      anim: 'anim-o2Str3',
      check: 'anim-crTaskOn3',
    },
  ]

  return (
    <div className="relative w-full max-w-[520px]">
      <div className="w-full rounded-2xl border border-black/8 bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.04),0_24px_56px_rgba(2,54,53,0.18)] sm:p-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="text-[10px] font-semibold tracking-[0.08em] text-gray-500 sm:text-[11px]">
            {t('onboarding.postRegistration.illustrations.geoMonthLabel')}
          </div>
          <div className="rounded-full bg-[#E8FFF6] px-2.5 py-0.5 text-[11px] font-bold tabular-nums text-[#023635] sm:text-xs">
            2/8
          </div>
        </div>
        <div className="flex flex-col gap-2.5 sm:gap-3">
          {tasks.map((task) => (
            <div key={task.text} className="flex items-center gap-2 sm:gap-2.5">
              <div className="relative h-[17px] w-[17px] shrink-0 rounded-[5px] border border-black/20 sm:h-[18px] sm:w-[18px]">
                <div className={`absolute inset-[-1.5px] flex items-center justify-center rounded-[5px] bg-[#2AFEB7] ${task.check}`}>
                  <CheckIcon size={9} />
                </div>
              </div>
              <div className={`flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-lg sm:h-[26px] sm:w-[26px] sm:rounded-[8px] ${task.bg}`}>
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke={task.stroke} strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                  <path d={task.icon} />
                </svg>
              </div>
              <div className="relative text-xs font-medium text-gray-700 sm:text-sm">
                {task.text}
                <div className={`absolute left-0 top-1/2 h-[1.5px] -translate-y-1/2 bg-gray-400 ${task.anim}`} />
              </div>
            </div>
          ))}
          {compact ? (
            <div className="flex items-center gap-2 sm:gap-2.5">
              <div className="h-[17px] w-[17px] shrink-0 rounded-[5px] border border-black/20 sm:h-[18px] sm:w-[18px]" />
              <div className="flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-lg bg-yellow-100 sm:h-[26px] sm:w-[26px]">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#CA8A04" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                  <path d="M19.5 14.25v-2.625a3.375 3.375 0 00-3.375-3.375h-1.5A1.125 1.125 0 0113.5 7.125v-1.5a3.375 3.375 0 00-3.375-3.375H8.25m2.25 0H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 00-9-9z" />
                </svg>
              </div>
              <div className="text-xs font-medium text-gray-700 sm:text-sm">
                {t('onboarding.postRegistration.illustrations.task4')}
              </div>
            </div>
          ) : null}
        </div>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-[#EDEFEC]">
          <div className="anim-crProg h-full rounded-full bg-[#2AFEB7]" />
        </div>
        <div className="anim-o2Badge mt-3 inline-flex rounded-full bg-[#E8FFF6] px-3 py-1 text-[11px] font-bold text-[#023635] sm:text-xs">
          {t('onboarding.postRegistration.illustrations.estimatedGain')}
        </div>
      </div>
      {!compact ? (
        <div className="absolute -right-5 -top-5 hidden sm:block">
          <div className="anim-o2Float">
            <div className="flex flex-col rounded-xl border border-black/8 bg-white px-3.5 py-2.5 shadow-[0_12px_32px_rgba(0,0,0,0.16)]">
              <span className="text-base font-extrabold text-[#126F5C]">+3.1 pp</span>
              <span className="text-[10px] font-semibold text-gray-500">{t('onboarding.postRegistration.illustrations.thisMonth')}</span>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}

export function StepIllustration({ stepIndex, compact = false }) {
  if (stepIndex === 0) return <Step1Illustration compact={compact} />
  if (stepIndex === 1) return <Step2Illustration compact={compact} />
  return <Step3Illustration compact={compact} />
}

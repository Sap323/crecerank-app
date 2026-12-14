import Lottie from 'lottie-react'
import lottieIsotipoLoading from '../assets/lottie-isotipo-loading.json'
import LoadingQuipRotator from './LoadingQuipRotator.jsx'
import { useI18n } from '../i18n/I18nContext.jsx'

/** Placeholder de sección (mismo patrón que Top sources: Lottie + Cargando + quip). */
export default function ScanSectionLoading({ label, className = '' }) {
  const { t } = useI18n()
  const text = label || t('dashboard.sectionLoading')
  return (
    <div
      className={`flex flex-1 flex-col items-center justify-center py-8 min-h-[220px] px-4 ${className}`}
      role="status"
      aria-busy="true"
      aria-live="polite"
      aria-label={text}
    >
      <Lottie
        animationData={lottieIsotipoLoading}
        loop
        className="w-16 h-16 sm:w-20 sm:h-20 max-w-[28vw]"
      />
      <p className="text-sm font-semibold text-crece-muted mt-3">{text}</p>
      <LoadingQuipRotator
        className="text-sm text-crece-muted dark:text-zinc-400 text-center max-w-xs mt-1 px-2"
        intervalMs={3000}
      />
    </div>
  )
}

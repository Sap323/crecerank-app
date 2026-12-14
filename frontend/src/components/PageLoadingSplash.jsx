import Lottie from 'lottie-react'
import lottieIsotipoLoading from '../assets/lottie-isotipo-loading.json'
import LoadingQuipRotator from './LoadingQuipRotator.jsx'

/**
 * Pantalla de carga centrada (Lottie + título + frases rotativas o subtítulo fijo).
 */
export default function PageLoadingSplash({
  ariaLabel,
  title,
  subtitle,
  showRotatingQuips = true,
  quipIntervalMs = 3200,
}) {
  return (
    <div
      className="flex flex-col items-center justify-center py-16 px-4 text-center min-h-[40vh]"
      aria-busy="true"
      aria-label={ariaLabel}
    >
      <Lottie
        animationData={lottieIsotipoLoading}
        loop
        className="w-16 h-16 sm:w-20 sm:h-20 max-w-[28vw] mb-5"
      />
      <h2 className="text-lg font-semibold text-crece-ink dark:text-zinc-100">{title}</h2>
      {showRotatingQuips ? (
        <LoadingQuipRotator
          intervalMs={quipIntervalMs}
          className="text-sm text-crece-muted dark:text-zinc-400 max-w-md mt-2 min-h-[3.25rem] flex items-center justify-center leading-relaxed px-2"
        />
      ) : subtitle ? (
        <p className="text-sm text-crece-muted dark:text-zinc-400 max-w-md mt-2 leading-relaxed">{subtitle}</p>
      ) : null}
    </div>
  )
}

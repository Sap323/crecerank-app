import { useI18n } from '../i18n/I18nContext.jsx'
import { openLegalUrl } from '../utils/nativeApp.js'

/** EULA estándar de Apple: es la que rige mientras no haya una EULA propia en App Store Connect. */
const APPLE_STANDARD_EULA_URL = 'https://www.apple.com/legal/internet-services/itunes/dev/stdeula/'

const LEGAL_URLS = {
  es: {
    service: 'https://crecerank.com/terminos-de-servicio/',
    privacy: 'https://crecerank.com/politicas-de-privacidad/',
  },
  en: {
    service: 'https://crecerank.com/terms-of-service/',
    privacy: 'https://crecerank.com/privacy-policies/',
  },
}

function appleLegalLinks(locale) {
  const urls = LEGAL_URLS[locale] || LEGAL_URLS.es
  return [
    { key: 'termsOfUse', url: APPLE_STANDARD_EULA_URL },
    { key: 'termsOfService', url: urls.service },
    { key: 'privacy', url: urls.privacy },
  ]
}

/**
 * Lo que App Review exige junto a la compra (3.1.2): renovación automática,
 * cómo cancelar y enlaces que funcionen a Términos de uso y Privacidad.
 */
export function AppleLegalLinks({ className = 'text-xs' }) {
  const { t, locale } = useI18n()
  return (
    <div className={`flex flex-wrap gap-x-4 gap-y-1 ${className}`}>
      {appleLegalLinks(locale).map(({ key, url }) => (
        <button
          key={key}
          type="button"
          onClick={() => openLegalUrl(url)}
          className="min-h-[32px] font-semibold text-zinc-800 underline underline-offset-2 dark:text-zinc-100"
        >
          {t(`perfil.billing.apple.${key}`)}
        </button>
      ))}
    </div>
  )
}

export default function AppleSubscriptionTerms({ className = 'text-xs', showLinks = true }) {
  const { t } = useI18n()
  return (
    <div className={`leading-relaxed text-crece-muted ${className}`}>
      <p>{t('perfil.billing.apple.autoRenew')}</p>
      <p className="mt-1">{t('perfil.billing.apple.footnote')}</p>
      {showLinks ? <AppleLegalLinks className="mt-2" /> : null}
    </div>
  )
}

/**
 * Banderas ISO 3166-1 alpha-2 (símbolos Regional Indicator).
 */
export function countryFlagEmoji(iso2) {
  const c = (iso2 || '').trim().toUpperCase()
  if (c.length !== 2 || !/^[A-Z]{2}$/.test(c)) return ''
  const base = 0x1f1e6
  return String.fromCodePoint(base + c.charCodeAt(0) - 65, base + c.charCodeAt(1) - 65)
}

export function dialCodeForCountry(iso2) {
  const c = (iso2 || '').trim().toUpperCase()
  return COUNTRY_DIAL_CODES[c] || ''
}

/**
 * Typeahead para selects que muestran una bandera antes del nombre.
 * El buscador nativo interpreta el emoji como primer carácter, así que
 * resolvemos la inicial contra el nombre real del país.
 */
export function countryCodeForTypedInitial(countries, key, currentCode = '') {
  if (typeof key !== 'string' || key.length !== 1 || !/\p{L}/u.test(key)) return null
  const initial = key.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('es')
  const matches = (Array.isArray(countries) ? countries : []).filter((country) => {
    const name = typeof country?.name === 'string' ? country.name.trim() : ''
    const first = name.normalize('NFD').replace(/\p{Diacritic}/gu, '').charAt(0).toLocaleLowerCase('es')
    return first === initial
  })
  if (matches.length === 0) return null

  const currentIndex = matches.findIndex((country) => country.code === currentCode)
  return matches[(currentIndex + 1) % matches.length]?.code || null
}

/** ISO → código de marcación internacional (sin +). */
export const COUNTRY_DIAL_CODES = {
  AR: '54',
  BO: '591',
  BR: '55',
  CA: '1',
  CL: '56',
  CO: '57',
  CR: '506',
  CU: '53',
  EC: '593',
  ES: '34',
  SV: '503',
  GT: '502',
  HN: '504',
  IE: '353',
  MX: '52',
  NI: '505',
  PA: '507',
  PY: '595',
  PE: '51',
  PR: '1',
  DO: '1',
  US: '1',
  UY: '598',
  VE: '58',
}

/**
 * Copia de app/setup/ai_logic.COUNTRY_NAMES (orden alfabético por nombre).
 * Fallback si GET /setup/countries falla (dominio del front sin VITE_API_URL, CDN, etc.).
 */
export const FALLBACK_COUNTRIES = [
  { code: 'AR', name: 'Argentina', dial_code: '54' },
  { code: 'BO', name: 'Bolivia', dial_code: '591' },
  { code: 'BR', name: 'Brasil', dial_code: '55' },
  { code: 'CA', name: 'Canadá', dial_code: '1' },
  { code: 'CL', name: 'Chile', dial_code: '56' },
  { code: 'CO', name: 'Colombia', dial_code: '57' },
  { code: 'CR', name: 'Costa Rica', dial_code: '506' },
  { code: 'CU', name: 'Cuba', dial_code: '53' },
  { code: 'EC', name: 'Ecuador', dial_code: '593' },
  { code: 'SV', name: 'El Salvador', dial_code: '503' },
  { code: 'ES', name: 'España', dial_code: '34' },
  { code: 'GT', name: 'Guatemala', dial_code: '502' },
  { code: 'HN', name: 'Honduras', dial_code: '504' },
  { code: 'IE', name: 'Irlanda', dial_code: '353' },
  { code: 'MX', name: 'México', dial_code: '52' },
  { code: 'NI', name: 'Nicaragua', dial_code: '505' },
  { code: 'PA', name: 'Panamá', dial_code: '507' },
  { code: 'PY', name: 'Paraguay', dial_code: '595' },
  { code: 'PE', name: 'Perú', dial_code: '51' },
  { code: 'PR', name: 'Puerto Rico', dial_code: '1' },
  { code: 'DO', name: 'República Dominicana', dial_code: '1' },
  { code: 'US', name: 'Estados Unidos', dial_code: '1' },
  { code: 'UY', name: 'Uruguay', dial_code: '598' },
  { code: 'VE', name: 'Venezuela', dial_code: '58' },
].sort((a, b) => a.name.localeCompare(b.name, 'es'))

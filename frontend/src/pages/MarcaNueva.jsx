import { useState, useEffect } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'
import {
  createBrand,
  createBrandProject,
  getBrand,
  getCountries,
  setActiveBrand,
} from '../api'
import { FALLBACK_COUNTRIES, countryCodeForTypedInitial, countryFlagEmoji } from '../countriesData'
import { useI18n } from '../i18n/I18nContext.jsx'
import { isTrialPlanRestricted } from '../utils/planAccess.js'
import { capturePosthogOnce } from '../utils/posthogUser.js'
import { trackGaEvent, trackMetaCustom } from '../utils/googleTag.js'
import { profilePaymentsPath } from '../utils/profilePaymentsNav.js'
import { normalizeBrandUrl, useBrandUrlValidation } from '../utils/brandUrlValidation.js'
import {
  DEFAULT_RUNS_PER_LLM,
  defaultAdminScanProviderSelection,
  isAdminPlanUser,
} from '../utils/adminScanProviders.js'

export default function MarcaNueva({ user }) {
  const { t } = useI18n()
  const posthog = usePostHog()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const wantsEdit = searchParams.get('edit') === '1'
  const [countries, setCountries] = useState(() => [...FALLBACK_COUNTRIES])
  const [url, setUrl] = useState('https://')
  const [countryIso, setCountryIso] = useState('AR')
  const [keywords, setKeywords] = useState([])
  const [editingBrandId, setEditingBrandId] = useState(null)
  const [loadedUrl, setLoadedUrl] = useState('')
  const [loadingBrand, setLoadingBrand] = useState(wantsEdit)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const isEditing = Boolean(editingBrandId)

  const { ensureValid: ensureBrandUrlValid } = useBrandUrlValidation(url)

  useEffect(() => {
    getCountries()
      .then((list) => {
        if (Array.isArray(list) && list.length > 0) setCountries(list)
      })
      .catch(() => {
        /* FALLBACK_COUNTRIES ya rellena el select (p. ej. front en dominio propio sin VITE_API_URL). */
      })
  }, [])

  useEffect(() => {
    if (!wantsEdit) {
      setLoadingBrand(false)
      return
    }
    let cancelled = false
    setLoadingBrand(true)
    getBrand()
      .then((b) => {
        if (cancelled || !b?.brand_id) return
        const u = (b.url || '').trim() || 'https://'
        setEditingBrandId(b.brand_id)
        setLoadedUrl(u)
        setUrl(u)
        setCountryIso(b.country_iso || 'AR')
        setKeywords(Array.isArray(b.keywords) ? b.keywords : [])
      })
      .catch(() => {
        /* Sin marca activa: queda el formulario de alta. */
      })
      .finally(() => {
        if (!cancelled) setLoadingBrand(false)
      })
    return () => {
      cancelled = true
    }
  }, [wantsEdit])

  const goToSetup = () => {
    window.location.href = '/setup?from=nueva'
  }

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (!url.trim()) {
      setError('Completa la URL')
      return
    }
    setSaving(true)
    try {
      const urlTrimmed = normalizeBrandUrl(url)
      const urlUnchanged = isEditing && urlTrimmed === normalizeBrandUrl(loadedUrl)
      if (!urlUnchanged) {
        await ensureBrandUrlValid(urlTrimmed)
      }
      setUrl(urlTrimmed)
      if (isEditing) {
        const payload = {
          url: urlTrimmed,
          country_iso: countryIso,
          keywords,
        }
        await createBrand(payload)
        goToSetup()
        return
      }
      const payload = {
        url: urlTrimmed,
        country_iso: countryIso,
        keywords: [],
      }
      if (isAdminPlanUser(user)) {
        payload.analysis_providers = defaultAdminScanProviderSelection()
        payload.runs_per_llm = DEFAULT_RUNS_PER_LLM
      }
      const res = await createBrandProject(payload)
      await setActiveBrand(res.brand_id)
      capturePosthogOnce(
        posthog,
        'brand_created',
        {
          brand_id: res.brand_id,
          url: urlTrimmed,
          country_iso: countryIso,
          source: 'marca_nueva',
        },
        `brand_created.${res.brand_id}`,
      )
      trackGaEvent('crea_marca_nueva')
      trackMetaCustom('CreaMarcaNueva')
      goToSetup()
    } catch (err) {
      setError(err.message || 'Error')
    } finally {
      setSaving(false)
    }
  }

  if (isTrialPlanRestricted(user)) {
    return (
      <div className="w-full max-w-lg mx-auto">
        <h1 className="text-2xl font-bold text-crece-ink mb-2">{t('marcaNueva.trialTitle')}</h1>
        <p className="text-sm text-crece-muted mb-6">{t('marcaNueva.trialBody')}</p>
        <div className="crece-card p-6 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
          <Link
            to="/setup"
            className="inline-flex justify-center rounded-xl bg-crece-mint px-5 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-crece-mint-hover"
          >
            {t('marcaNueva.goSetup')}
          </Link>
          <Link
            to={profilePaymentsPath()}
            className="inline-flex justify-center rounded-xl border border-black/10 px-5 py-2.5 text-sm font-semibold text-crece-ink hover:bg-black/[0.03] dark:border-white/15 dark:text-zinc-100 dark:hover:bg-white/10"
          >
            {t('perfil.billing.contratar')}
          </Link>
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="inline-flex justify-center rounded-xl px-5 py-2.5 text-sm text-crece-muted hover:text-crece-ink"
          >
            {t('login.back')}
          </button>
        </div>
      </div>
    )
  }

  if (loadingBrand) {
    return (
      <div className="w-full max-w-lg mx-auto">
        <p className="text-sm text-crece-muted">{t('marcaNueva.loadingEdit')}</p>
      </div>
    )
  }

  return (
    <div className="w-full max-w-lg mx-auto">
      <h1 className="text-2xl font-bold text-crece-ink mb-2">
        {isEditing ? t('marcaNueva.editTitle') : t('marcaNueva.title')}
      </h1>
      <p className="text-sm text-crece-muted mb-6">
        {isEditing ? t('marcaNueva.editBody') : t('marcaNueva.createBody')}
      </p>
      {error ? (
        <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-500/40 dark:bg-red-950/40 dark:text-red-200">
          {error}
        </div>
      ) : null}
      <form
        onSubmit={submit}
        className="crece-card p-6 space-y-4"
        toolname="crecerank_create_brand_form"
        tooldescription="Crear un proyecto de marca nuevo con URL y país; luego configurar en /setup."
        toolautosubmit="true"
      >
        <div>
          <label className="block text-sm font-medium text-crece-ink mb-1">URL</label>
          <input
            type="text"
            inputMode="url"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            name="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            onBlur={() => setUrl((current) => normalizeBrandUrl(current))}
            className="w-full rounded-xl border border-black/10 dark:border-white/15 dark:bg-zinc-900 px-3 py-2 text-sm"
            placeholder="https://…"
            toolparamtitle="URL de la marca"
            toolparamdescription="Sitio web de la marca, con https://"
          />
        </div>
        <div>
          <label className="block text-sm font-medium text-crece-ink mb-1">País</label>
          <select
            name="country_iso"
            value={countryIso}
            onChange={(e) => setCountryIso(e.target.value)}
            onKeyDown={(e) => {
              if (e.altKey || e.ctrlKey || e.metaKey) return
              const nextCode = countryCodeForTypedInitial(countries, e.key, countryIso)
              if (!nextCode) return
              e.preventDefault()
              setCountryIso(nextCode)
            }}
            className="w-full rounded-xl border border-black/10 dark:border-white/15 dark:bg-zinc-900 px-3 py-2 text-sm"
            toolparamtitle="País"
            toolparamdescription="Código ISO del mercado (AR, UY, ES, …)"
          >
            {countries.map((c) => (
              <option key={c.code} value={c.code}>
                {c.name} {countryFlagEmoji(c.code)}
              </option>
            ))}
          </select>
        </div>
        <div className="flex gap-2 pt-2">
          <button
            type="button"
            onClick={() => (isEditing ? navigate('/setup?from=nueva') : navigate(-1))}
            className="rounded-xl px-4 py-2 text-sm text-crece-muted hover:text-crece-ink"
          >
            Cancelar
          </button>
          <button
            type="submit"
            disabled={saving}
            className="rounded-xl bg-crece-mint px-5 py-2 text-sm font-semibold text-zinc-950 disabled:opacity-50"
          >
            {saving
              ? isEditing
                ? t('marcaNueva.saving')
                : t('marcaNueva.creating')
              : isEditing
                ? t('marcaNueva.saveAndContinue')
                : t('marcaNueva.createAndConfigure')}
          </button>
        </div>
      </form>
    </div>
  )
}

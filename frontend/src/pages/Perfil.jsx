import { useState, useEffect, useMemo, useRef, useCallback, useId } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { usePostHog } from 'posthog-js/react'
import {
  getScans,
  listBrands,
  deleteBrand,
  deleteScan,
  deleteMyAccount,
  updateVariations,
  patchBrandOfficialName,
  createBrandShareInvite,
  listBrandMembers,
  leaveSharedBrand,
  revokeBrandMember,
  getProfileBrandShareLog,
  mcpAccountDiscovery,
  mcpListCalls,
  mcpListGrants,
  mcpRevokeGrant,
  saveWhiteLabel,
  fetchWhiteLabelLogo,
} from '../api'
import { AdminDashboardVisibilityOverride } from '../components/AdminDashboardVisibilityOverride.jsx'
import { BrandAnalysisProviderEditor } from '../components/BrandAnalysisProviderEditor.jsx'
import { countryFlagEmoji } from '../countriesData'
import { getTheme, setTheme } from '../theme'
import { useI18n } from '../i18n/I18nContext.jsx'
import { isTrialPlanRestricted } from '../utils/planAccess.js'
import LoadingQuipRotator from '../components/LoadingQuipRotator.jsx'
import { resetAllOnboarding } from '../utils/onboardingStorage.js'
import { setupPathOrTrialPayments } from '../utils/trialScanNav.js'
import BillingSubscriptionPanel from '../components/BillingSubscriptionPanel.jsx'
import { isAppleIapApp, isIosApp, openLegalUrl } from '../utils/nativeApp.js'
import { captureBillingPageViewed } from '../utils/posthogBilling.js'
import { parseProfileTabFromSearchParams } from '../utils/profilePaymentsNav.js'

const RECALC_BANNER_MS = 8 * 60 * 1000

function trialDaysRemainingFromIso(iso) {
  if (!iso) return null
  const end = new Date(iso)
  if (Number.isNaN(end.getTime())) return null
  const ms = end.getTime() - Date.now()
  if (ms <= 0) return 0
  return Math.ceil(ms / 86400000)
}

const PROFILE_TABS = [
  { id: 'cuenta', labelKey: 'perfil.tabs.cuentaMarcas' },
  { id: 'pagos', labelKey: 'perfil.tabs.pagos' },
  { id: 'mcp', labelKey: 'perfil.tabs.mcp' },
  { id: 'historico', labelKey: 'perfil.tabs.historico' },
]

const PRIVACY_POLICY_URL = 'https://crecerank.com/politicas-de-privacidad/'

function BrandSettingsBlock({ children, className = '' }) {
  return (
    <section
      className={`rounded-xl border border-gray-200/90 bg-white px-4 py-3.5 shadow-sm dark:border-white/10 dark:bg-zinc-900/55 ${className}`.trim()}
    >
      {children}
    </section>
  )
}

function BrandVariationsEditor({ brand, onSaved, onBackgroundRecalcStarted, embedded = false }) {
  const { t } = useI18n()
  const initial = Array.isArray(brand.variations) ? [...brand.variations] : []
  const [items, setItems] = useState(initial)
  const [input, setInput] = useState('')
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState('')

  useEffect(() => {
    setItems(Array.isArray(brand.variations) ? [...brand.variations] : [])
    setMsg('')
  }, [brand.id, brand.variations])

  const add = () => {
    const v = input.trim()
    if (!v || items.includes(v)) return
    setItems((prev) => [...prev, v])
    setInput('')
  }

  const remove = (v) => setItems((prev) => prev.filter((x) => x !== v))

  /** Lista a persistir: tags actuales + texto del input si hay algo nuevo (sin obligar a «Agregar»). */
  const listToSave = () => {
    const pending = input.trim()
    if (pending && !items.includes(pending)) return [...items, pending]
    return items
  }

  const save = async () => {
    const list = listToSave()
    if (list.length === 0) {
      setMsg(t('perfil.variations.needOne'))
      return
    }
    setSaving(true)
    setMsg('')
    try {
      const r = await updateVariations(brand.id, list)
      const rec = r.mention_recalc
      if (rec?.error) {
        setMsg(t('perfil.variations.msgRecalcError'))
      } else if (rec?.status === 'started') {
        setMsg(t('perfil.variations.msgRecalcBackground'))
        onBackgroundRecalcStarted?.(brand.id)
      } else if (rec?.scans_reprocessed != null && rec.scans_reprocessed > 0) {
        setMsg(t('perfil.variations.msgRecalc', { count: rec.scans_reprocessed }))
      } else if (rec && rec.scans_reprocessed === 0) {
        setMsg(t('perfil.variations.msgNoScans'))
      } else {
        setMsg(t('perfil.variations.msgSaved'))
      }
      setItems(list)
      setInput('')
      try {
        window.dispatchEvent(new Event('crece-brand-config-changed'))
      } catch {
        /* ignore */
      }
      onSaved?.()
    } catch (e) {
      setMsg(e?.message || t('perfil.variations.saveError'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className={embedded ? '' : 'mt-3 pt-3 border-t border-gray-100 dark:border-white/10'}>
      <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted">{t('perfil.variations.label')}</p>
      <p className="text-xs text-crece-muted mt-1 mb-2">
        {t('perfil.variations.hint')}
      </p>
      {items.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5 mb-2">
          {items.map((v) => (
            <li
              key={v}
              className="inline-flex items-center gap-1 rounded-lg bg-gray-100 dark:bg-zinc-800 px-2 py-1 text-xs text-crece-ink"
            >
              <span className="max-w-[200px] truncate" title={v}>
                {v}
              </span>
              <button
                type="button"
                onClick={() => remove(v)}
                className="text-crece-muted hover:text-red-600 font-bold leading-none px-0.5"
                    aria-label={`${t('common.remove')} ${v}`}
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-amber-800 dark:text-amber-200/90 mb-2">{t('perfil.variations.needOne')}</p>
      )}
      <div className="flex flex-wrap items-center gap-2 mb-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), add())}
          placeholder={t('perfil.variations.placeholder')}
          className="min-w-0 flex-1 rounded-lg border border-gray-200 dark:border-white/15 bg-white dark:bg-zinc-900 px-2.5 py-1.5 text-sm text-crece-ink"
        />
        <button
          type="button"
          onClick={add}
          className="shrink-0 rounded-lg border border-gray-200 dark:border-white/15 px-3 py-1.5 text-xs font-semibold text-crece-ink hover:bg-gray-50 dark:hover:bg-zinc-800"
        >
          {t('perfil.variations.add')}
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={save}
          className="shrink-0 rounded-lg bg-crece-mint px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-crece-mint-hover disabled:opacity-50"
        >
          {saving ? t('perfil.variations.saving') : t('perfil.variations.save')}
        </button>
      </div>
      {msg ? <p className="text-xs text-crece-muted">{msg}</p> : null}
    </div>
  )
}

function BrandOfficialNameEditor({ brand, onSaved }) {
  const { t } = useI18n()
  const initial = (brand.official_name && String(brand.official_name).trim()) || ''
  const [value, setValue] = useState(initial)
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState('')

  useEffect(() => {
    setValue((brand.official_name && String(brand.official_name).trim()) || '')
    setMsg('')
  }, [brand.id, brand.official_name])

  const save = async () => {
    const trimmed = value.trim()
    if (trimmed.length > 200) {
      setMsg(t('perfil.brands.officialNameTooLong'))
      return
    }
    setSaving(true)
    setMsg('')
    try {
      await patchBrandOfficialName(brand.id, trimmed)
      setValue(trimmed)
      setMsg(t('perfil.brands.officialNameSaved'))
      try {
        window.dispatchEvent(new Event('crece-brand-config-changed'))
      } catch {
        /* ignore */
      }
      onSaved?.()
    } catch (e) {
      setMsg(e?.message || t('perfil.brands.officialNameError'))
    } finally {
      setSaving(false)
    }
  }

  const dirty = value.trim() !== ((brand.official_name && String(brand.official_name).trim()) || '')

  return (
    <div className="min-w-0 w-full">
      <label
        htmlFor={`official-name-${brand.id}`}
        className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted"
      >
        {t('perfil.brands.officialNameLabel')}
      </label>
      <p className="text-xs text-crece-muted mt-0.5 mb-1.5">{t('perfil.brands.officialNameHint')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <input
          id={`official-name-${brand.id}`}
          type="text"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          maxLength={200}
          placeholder={t('perfil.brands.officialNamePlaceholder')}
          className="min-w-0 flex-1 rounded-lg border border-gray-200 dark:border-white/15 bg-white dark:bg-zinc-900 px-2.5 py-1.5 text-sm text-crece-ink"
        />
        <button
          type="button"
          disabled={saving || !dirty}
          onClick={save}
          className="shrink-0 rounded-lg bg-crece-mint px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-crece-mint-hover disabled:cursor-not-allowed disabled:opacity-50"
        >
          {saving ? t('perfil.brands.officialNameSaving') : t('perfil.brands.officialNameSave')}
        </button>
      </div>
      {msg ? <p className="text-xs text-crece-muted mt-1">{msg}</p> : null}
    </div>
  )
}

function BrandShareAccessPanel({ brand, onChanged, t, embedded = false }) {
  const [open, setOpen] = useState(false)
  const [role, setRole] = useState('viewer')
  const [notifyEmail, setNotifyEmail] = useState('')
  const [inviteUrl, setInviteUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [membersPayload, setMembersPayload] = useState(null)
  const [membersLoading, setMembersLoading] = useState(false)

  const loadMembers = () => {
    setMembersLoading(true)
    listBrandMembers(brand.id)
      .then((d) => setMembersPayload(d))
      .catch(() => setMembersPayload(null))
      .finally(() => setMembersLoading(false))
  }

  const generate = async () => {
    setBusy(true)
    setMsg('')
    setInviteUrl('')
    try {
      const r = await createBrandShareInvite(brand.id, {
        role,
        notify_email: notifyEmail.trim() || undefined,
      })
      setInviteUrl(r.invite_url || '')
      setMsg(t('perfil.brandShare.inviteCreated'))
      onChanged?.()
    } catch (e) {
      setMsg(e?.message || t('perfil.brandShare.inviteError'))
    } finally {
      setBusy(false)
    }
  }

  const copyLink = async () => {
    if (!inviteUrl) return
    try {
      await navigator.clipboard.writeText(inviteUrl)
      setMsg(t('perfil.brandShare.copied'))
    } catch {
      setMsg(t('perfil.brandShare.copyManual'))
    }
  }

  const revoke = async (uid) => {
    if (!window.confirm(t('perfil.brandShare.revokeConfirm'))) return
    try {
      await revokeBrandMember(brand.id, uid)
      await loadMembers()
      onChanged?.()
    } catch (e) {
      window.alert(e?.message || t('perfil.brandShare.revokeError'))
    }
  }

  return (
    <div className={embedded ? '' : 'mt-3 pt-3 border-t border-gray-100 dark:border-white/10'}>
      <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted">
        {t('perfil.brandShare.title')}
      </p>
      <p className="text-xs text-crece-muted mt-1 mb-2">{t('perfil.brandShare.intro')}</p>
      <button
        type="button"
        onClick={() => {
          setOpen((v) => !v)
          if (!open) loadMembers()
        }}
        className="text-xs font-semibold text-crece-ink dark:text-zinc-100 hover:text-crece-mint-hover underline"
      >
        {open ? t('perfil.brandShare.close') : t('perfil.brandShare.open')}
      </button>
      {open ? (
        <div className="mt-3 space-y-3 rounded-lg border border-black/10 dark:border-white/10 p-3 bg-gray-50/80 dark:bg-zinc-900/50">
          <div>
            <label className="block text-[10px] font-semibold uppercase text-crece-muted mb-1">
              {t('perfil.brandShare.roleLabel')}
            </label>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value)}
              className="w-full max-w-xs rounded-lg border border-gray-200 dark:border-white/15 bg-white dark:bg-zinc-900 px-2 py-1.5 text-sm"
            >
              <option value="co_owner">{t('perfil.brandShare.roleCoOwner')}</option>
              <option value="viewer">{t('perfil.brandShare.roleViewer')}</option>
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-semibold uppercase text-crece-muted mb-1">
              {t('perfil.brandShare.emailOptional')}
            </label>
            <input
              type="email"
              value={notifyEmail}
              onChange={(e) => setNotifyEmail(e.target.value)}
              placeholder={t('perfil.brandShare.emailPlaceholder')}
              className="w-full max-w-md rounded-lg border border-gray-200 dark:border-white/15 bg-white dark:bg-zinc-900 px-2 py-1.5 text-sm"
            />
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={generate}
            className="rounded-lg bg-crece-mint px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-crece-mint-hover disabled:opacity-50"
          >
            {busy ? t('perfil.brandShare.generating') : t('perfil.brandShare.generate')}
          </button>
          {inviteUrl ? (
            <div className="space-y-1">
              <p className="text-xs font-medium text-crece-ink break-all">{inviteUrl}</p>
              <button
                type="button"
                onClick={copyLink}
                className="text-xs font-semibold text-crece-mint hover:underline"
              >
                {t('perfil.brandShare.copy')}
              </button>
            </div>
          ) : null}
          {msg ? <p className="text-xs text-crece-muted">{msg}</p> : null}
          <div className="pt-2 border-t border-black/5 dark:border-white/10">
            <p className="text-[10px] font-semibold uppercase text-crece-muted mb-2">
              {t('perfil.brandShare.membersTitle')}
            </p>
            {membersLoading ? (
              <p className="text-xs text-crece-muted">{t('perfil.brandShare.membersLoading')}</p>
            ) : membersPayload ? (
              <ul className="space-y-2 text-xs">
                <li className="flex justify-between gap-2">
                  <span className="text-crece-muted truncate">{membersPayload.owner?.email}</span>
                  <span className="shrink-0 font-semibold text-crece-ink">{t('perfil.brandShare.ownerLabel')}</span>
                </li>
                {(membersPayload.members || []).map((m) => (
                  <li key={m.user_id} className="flex justify-between gap-2 items-center">
                    <span className="text-crece-muted truncate">
                      {m.email}{' '}
                      <span className="text-[10px]">({m.role === 'co_owner' ? t('perfil.brandShare.roleCoOwner') : t('perfil.brandShare.roleViewer')})</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => revoke(m.user_id)}
                      className="shrink-0 text-rose-600 font-semibold hover:underline"
                    >
                      {t('perfil.brandShare.revoke')}
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-crece-muted">{t('perfil.brandShare.membersEmpty')}</p>
            )}
          </div>
        </div>
      ) : null}
    </div>
  )
}

function BrandProfileCard({
  brand,
  isActive,
  isExpanded,
  isSelected,
  canSelect,
  deleting,
  leaving,
  bulkDeleting,
  user,
  recalcBanner,
  onToggleExpand,
  onToggleSelect,
  onLeave,
  onSaved,
  onBackgroundRecalcStarted,
  t,
}) {
  const panelId = `brand-panel-${brand.id}`
  const displayUrl = (brand.url || '').replace(/^https?:\/\//, '') || brand.url
  const officialName = (brand.official_name && String(brand.official_name).trim()) || ''

  return (
    <li className="rounded-xl border border-gray-100 dark:border-white/10 overflow-hidden">
      <div className="flex items-stretch gap-0 bg-white/50 dark:bg-zinc-900/30">
        {canSelect ? (
          <div className="flex items-center pl-3 sm:pl-4">
            <input
              type="checkbox"
              checked={isSelected}
              disabled={bulkDeleting || deleting}
              onChange={() => onToggleSelect(brand.id)}
              aria-label={`${t('perfil.brands.selectBrand')}: ${displayUrl}`}
              className="h-4 w-4 rounded border-gray-300 text-crece-mint focus:ring-crece-mint/40 dark:border-white/20 dark:bg-zinc-900"
            />
          </div>
        ) : null}
        <button
          type="button"
          id={`brand-trigger-${brand.id}`}
          aria-expanded={isExpanded}
          aria-controls={panelId}
          onClick={() => onToggleExpand(brand.id)}
          className="flex min-w-0 flex-1 items-center gap-3 px-3 py-3.5 sm:px-4 text-left transition-colors hover:bg-gray-50/80 dark:hover:bg-zinc-800/40"
        >
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-semibold text-crece-ink dark:text-zinc-100 break-all">
              {displayUrl}
            </span>
            {officialName ? (
              <span className="mt-0.5 block text-xs text-crece-muted truncate" title={officialName}>
                {officialName}
              </span>
            ) : null}
            <span className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-crece-muted">
              <span aria-hidden>{countryFlagEmoji(brand.country_iso)}</span>
              <span>{brand.country_iso}</span>
              {isActive ? (
                <span className="rounded-full bg-crece-mint-soft px-2 py-0.5 text-[10px] font-semibold uppercase text-zinc-900 dark:text-emerald-100">
                  {t('perfil.brands.active')}
                </span>
              ) : null}
              {brand.is_shared ? (
                <span className="rounded-full bg-violet-100 dark:bg-violet-950/60 px-2 py-0.5 text-[10px] font-semibold uppercase text-violet-900 dark:text-violet-100">
                  {t('perfil.brands.sharedBadge')}
                </span>
              ) : null}
            </span>
          </span>
          <span
            aria-hidden
            className={`shrink-0 text-crece-muted transition-transform duration-200 ${isExpanded ? 'rotate-180' : ''}`}
          >
            ▾
          </span>
        </button>
        {brand.is_shared ? (
          <button
            type="button"
            disabled={leaving || bulkDeleting}
            onClick={() => onLeave?.(brand)}
            aria-label={t('perfil.brands.leaveAria', { label: displayUrl })}
            className="shrink-0 self-center px-3 text-xs font-semibold text-rose-700 hover:underline disabled:cursor-not-allowed disabled:opacity-40 dark:text-rose-400"
          >
            {leaving ? t('perfil.brands.leaving') : t('perfil.brands.leave')}
          </button>
        ) : null}
      </div>

      {isExpanded ? (
        <div
          id={panelId}
          role="region"
          aria-labelledby={`brand-trigger-${brand.id}`}
          className="border-t border-gray-100 dark:border-white/10 px-4 py-5 bg-gray-50/40 dark:bg-zinc-950/30"
        >
          {brand.access_role !== 'viewer' && recalcBanner ? (
            <div
              className="mb-4 rounded-lg border border-emerald-200/80 bg-emerald-50/90 px-3 py-2.5 text-xs leading-relaxed text-emerald-950 dark:border-emerald-500/35 dark:bg-emerald-950/40 dark:text-emerald-100/95"
              role="status"
            >
              {t('perfil.variations.bannerRecalcRunning')}
            </div>
          ) : null}

          <div className="flex flex-col gap-4">
            {brand.access_role !== 'viewer' ? (
              <BrandSettingsBlock>
                <BrandOfficialNameEditor brand={brand} onSaved={onSaved} />
              </BrandSettingsBlock>
            ) : null}

            {brand.access_role !== 'viewer' ? (
              <BrandSettingsBlock>
                <BrandVariationsEditor
                  brand={brand}
                  onSaved={onSaved}
                  onBackgroundRecalcStarted={onBackgroundRecalcStarted}
                  embedded
                />
              </BrandSettingsBlock>
            ) : null}

            {!brand.is_shared ? (
              <BrandSettingsBlock>
                <BrandShareAccessPanel brand={brand} onChanged={onSaved} t={t} embedded />
              </BrandSettingsBlock>
            ) : (
              <BrandSettingsBlock>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-crece-muted">
                  {t('perfil.brands.sharedBadge')}
                </p>
                <p className="text-xs text-crece-muted mt-1">{t('perfil.brands.leaveHint')}</p>
              </BrandSettingsBlock>
            )}

            {user?.plan === 'admin' ? (
              <BrandSettingsBlock className="border-violet-200/70 dark:border-violet-500/25">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-violet-900 dark:text-violet-200/90 mb-3">
                  {t('perfil.brands.adminSectionTitle')}
                </p>
                <div className="space-y-4">
                  {brand.access_role !== 'viewer' ? (
                    <AdminDashboardVisibilityOverride
                      brandId={brand.id}
                      overridePct={brand.dashboard_visibility_override_pct}
                      lastScanPct={brand.last_scan_visibility_pct}
                      onSaved={onSaved}
                      embedded
                    />
                  ) : null}
                  {brand.access_role !== 'viewer' ? (
                    <hr className="border-violet-200/50 dark:border-violet-500/20" />
                  ) : null}
                  <BrandAnalysisProviderEditor
                    brandId={brand.id}
                    analysisProvider={brand.analysis_provider}
                    analysisProviders={brand.analysis_providers}
                    availableProviders={brand.available_analysis_providers}
                    runsPerLlm={brand.runs_per_llm}
                    onSaved={onSaved}
                    embedded
                  />
                </div>
              </BrandSettingsBlock>
            ) : null}
          </div>
        </div>
      ) : null}
    </li>
  )
}

function McpProfilePanel() {
  const { t } = useI18n()
  const [discovery, setDiscovery] = useState(null)
  const [grants, setGrants] = useState([])
  const [calls, setCalls] = useState([])
  const [msg, setMsg] = useState('')

  const reload = useCallback(() => {
    Promise.all([mcpAccountDiscovery(), mcpListGrants(), mcpListCalls(30)])
      .then(([d, g, c]) => {
        setDiscovery(d)
        setGrants(g.grants || [])
        setCalls(c.calls || [])
      })
      .catch((e) => setMsg(e.message || t('perfil.mcp.loadError')))
  }, [t])

  useEffect(() => {
    reload()
  }, [reload])

  const revoke = async (id) => {
    if (!window.confirm(t('perfil.mcp.revokeConfirm'))) return
    await mcpRevokeGrant(id)
    reload()
  }

  return (
    <div
      id="perfil-mcp-panel"
      className="space-y-4"
    >
      <section className="crece-card p-6">
        <h2 className="mb-2 text-lg font-bold text-crece-ink">{t('perfil.mcp.title')}</h2>
        <p className="mb-4 text-sm text-crece-muted">{t('perfil.mcp.intro')}</p>
        <p className="mb-2 text-xs font-semibold uppercase text-crece-muted">{t('perfil.mcp.serverUrl')}</p>
        <p className="mb-4 break-all font-mono text-xs text-crece-ink">{discovery?.mcp_url || '—'}</p>
        <Link to="/integrations/mcp/agents" className="text-sm font-semibold text-crece-ink hover:underline">
          {t('perfil.mcp.setupLink')}
        </Link>
      </section>
      <section className="crece-card p-6">
        <h3 className="mb-3 font-semibold text-crece-ink">{t('perfil.mcp.clients')}</h3>
        {grants.length === 0 ? <p className="text-sm text-crece-muted">{t('perfil.mcp.noClients')}</p> : null}
        <ul className="space-y-3">
          {grants.map((g) => (
            <li key={g.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-black/5 pb-3 dark:border-white/10">
              <div>
                <p className="text-sm font-semibold">{g.client_name}</p>
                <p className="font-mono text-[11px] text-crece-muted">{(g.scope || []).join(' ')}</p>
              </div>
              <button type="button" onClick={() => revoke(g.id)} className="text-sm font-medium text-red-700">
                {t('perfil.mcp.revoke')}
              </button>
            </li>
          ))}
        </ul>
      </section>
      <section className="crece-card p-6">
        <h3 className="mb-3 font-semibold text-crece-ink">{t('perfil.mcp.calls')}</h3>
        <ul className="space-y-2 text-xs">
          {calls.map((c) => (
            <li key={c.id} className="flex justify-between gap-3 font-mono">
              <span>{c.tool_name}</span>
              <span>{c.ok ? 'ok' : c.error_code}</span>
              <span>{c.created_at ? new Date(c.created_at).toLocaleString() : ''}</span>
            </li>
          ))}
        </ul>
        {msg ? <p className="mt-2 text-sm text-red-600">{msg}</p> : null}
      </section>
    </div>
  )
}

export default function Perfil({ user, onLogout }) {
  const { t, locale, setLocale, localeTag } = useI18n()
  const posthog = usePostHog()
  const [searchParams, setSearchParams] = useSearchParams()

  const formatDate = (iso) => {
    if (!iso) return '—'
    const d = new Date(iso)
    return d.toLocaleDateString(localeTag, {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  }

  const [scans, setScans] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [darkMode, setDarkMode] = useState(() => getTheme() === 'dark')
  const [brandsPayload, setBrandsPayload] = useState(null)
  const [brandsLoading, setBrandsLoading] = useState(true)
  const [brandsError, setBrandsError] = useState('')
  const [deletingId, setDeletingId] = useState(null)
  const [leavingId, setLeavingId] = useState(null)
  const [bulkDeleting, setBulkDeleting] = useState(false)
  const [expandedBrandIds, setExpandedBrandIds] = useState(() => new Set())
  const [selectedBrandIds, setSelectedBrandIds] = useState(() => new Set())
  /** Marca(s) con recálculo de menciones en segundo plano (aviso bajo la tarjeta). */
  const [recalcBannerByBrand, setRecalcBannerByBrand] = useState(() => ({}))
  const recalcBannerTimersRef = useRef({})
  const canWhiteLabel = user?.plan === 'agencia' || user?.plan === 'admin'
  const [wlName, setWlName] = useState(() => user?.white_label_name || '')
  const [wlFile, setWlFile] = useState(null)
  const [wlPreview, setWlPreview] = useState('')
  const [wlHasLogo, setWlHasLogo] = useState(() => Boolean(user?.white_label_has_logo))
  const [wlRemove, setWlRemove] = useState(false)
  const [wlBusy, setWlBusy] = useState(false)
  const [wlMsg, setWlMsg] = useState('')
  const [wlErr, setWlErr] = useState('')
  const [onboardingResetMsg, setOnboardingResetMsg] = useState('')
  const onboardingMsgTimerRef = useRef(null)
  const [profileTab, setProfileTab] = useState(() => parseProfileTabFromSearchParams(searchParams) || 'cuenta')
  const profileTabBaseId = useId()
  const iosApp = isIosApp()
  const appleIap = isAppleIapApp()
  const visibleProfileTabs = useMemo(() => {
    const hidePagos =
      !appleIap && (iosApp || user?.native_client === 'ios-app' || user?.ios_companion || user?.native_app_free)
    return PROFILE_TABS.filter((tab) => {
      if (tab.id === 'pagos' && hidePagos) return false
      return true
    })
  }, [appleIap, iosApp, user?.native_app_free, user?.native_client, user?.ios_companion])

  useEffect(() => {
    const tabFromUrl = parseProfileTabFromSearchParams(searchParams)
    if (tabFromUrl && visibleProfileTabs.some((tab) => tab.id === tabFromUrl)) {
      setProfileTab(tabFromUrl)
    }
  }, [searchParams, visibleProfileTabs])

  const selectProfileTab = useCallback(
    (id) => {
      setProfileTab(id)
      const next = new URLSearchParams(searchParams)
      if (id === 'cuenta') next.delete('tab')
      else next.set('tab', id)
      setSearchParams(next, { replace: true })
    },
    [searchParams, setSearchParams],
  )

  useEffect(() => {
    setWlName(user?.white_label_name || '')
  }, [user?.white_label_name])

  useEffect(() => {
    setWlHasLogo(Boolean(user?.white_label_has_logo))
  }, [user?.white_label_has_logo])

  useEffect(() => {
    if (!canWhiteLabel || !wlHasLogo || wlRemove || wlFile) return undefined
    let cancelled = false
    let objectUrl = ''
    fetchWhiteLabelLogo()
      .then((blob) => {
        if (!blob || cancelled) return
        objectUrl = URL.createObjectURL(blob)
        setWlPreview(objectUrl)
      })
      .catch(() => {})
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [canWhiteLabel, wlHasLogo, wlRemove, wlFile])

  const billingReason = searchParams.get('reason') || undefined
  const trialSecondScanReason = billingReason === 'trial_second_scan'
  const showTrialDaysBanner =
    user?.plan_stored === 'prueba' &&
    user?.plan === 'prueba' &&
    !user?.subscription_blocked &&
    Boolean(user?.trial_ends_at)
  const trialDaysLeft = showTrialDaysBanner ? trialDaysRemainingFromIso(user.trial_ends_at) : null

  useEffect(() => {
    if (!visibleProfileTabs.some((tab) => tab.id === profileTab)) {
      setProfileTab('cuenta')
    }
  }, [profileTab, visibleProfileTabs])

  useEffect(() => {
    if (profileTab !== 'pagos') return
    if (!visibleProfileTabs.some((tab) => tab.id === 'pagos')) return
    captureBillingPageViewed(posthog, {
      surface: 'perfil',
      user,
      reason: billingReason,
      current_plan: user?.plan_stored || user?.plan,
    })
  }, [profileTab, posthog, user?.id, visibleProfileTabs, billingReason])
  const [shareLog, setShareLog] = useState([])
  const [shareLogLoading, setShareLogLoading] = useState(false)
  const [shareLogError, setShareLogError] = useState('')
  const [deletingScanId, setDeletingScanId] = useState(null)
  const [historyDeleteError, setHistoryDeleteError] = useState('')
  const [deletingAccount, setDeletingAccount] = useState(false)
  const [deleteAccountError, setDeleteAccountError] = useState('')

  const handleDeleteAccount = async () => {
    const confirmEmail = window.prompt(t('perfil.accountSection.deleteConfirmPrompt', { email: user?.email || '' }))
    if (confirmEmail == null) return
    if (confirmEmail.trim().toLowerCase() !== (user?.email || '').trim().toLowerCase()) {
      setDeleteAccountError(t('perfil.accountSection.deleteConfirmMismatch'))
      return
    }
    if (!window.confirm(t('perfil.accountSection.deleteConfirmFinal'))) return
    setDeleteAccountError('')
    setDeletingAccount(true)
    try {
      await deleteMyAccount()
    } catch (e) {
      setDeleteAccountError(e?.message || t('perfil.accountSection.deleteError'))
      setDeletingAccount(false)
    }
  }

  const markBackgroundRecalcForBrand = useCallback((brandId) => {
    setRecalcBannerByBrand((prev) => ({ ...prev, [brandId]: true }))
    const prevT = recalcBannerTimersRef.current[brandId]
    if (prevT) clearTimeout(prevT)
    recalcBannerTimersRef.current[brandId] = setTimeout(() => {
      setRecalcBannerByBrand((prev) => {
        const next = { ...prev }
        delete next[brandId]
        return next
      })
      delete recalcBannerTimersRef.current[brandId]
    }, RECALC_BANNER_MS)
  }, [])

  useEffect(() => {
    return () => {
      Object.values(recalcBannerTimersRef.current).forEach((id) => clearTimeout(id))
      recalcBannerTimersRef.current = {}
      if (onboardingMsgTimerRef.current) clearTimeout(onboardingMsgTimerRef.current)
    }
  }, [])

  useEffect(() => {
    setDarkMode(getTheme() === 'dark')
  }, [])

  const toggleDarkMode = () => {
    const next = !darkMode
    setDarkMode(next)
    setTheme(next ? 'dark' : 'light')
  }

  const handleResetOnboarding = () => {
    resetAllOnboarding()
    setOnboardingResetMsg(t('perfil.onboarding.resetDone'))
    if (onboardingMsgTimerRef.current) clearTimeout(onboardingMsgTimerRef.current)
    onboardingMsgTimerRef.current = window.setTimeout(() => {
      onboardingMsgTimerRef.current = null
      setOnboardingResetMsg('')
    }, 6000)
  }

  const reloadScans = useCallback(() => {
    return getScans()
      .then((d) => {
        setScans(d.scans || [])
        setError('')
      })
      .catch((e) => {
        setError(e.message || t('perfil.errors.scans'))
        setScans([])
      })
  }, [t])

  useEffect(() => {
    setLoading(true)
    reloadScans().finally(() => setLoading(false))
  }, [reloadScans])

  const handleDeleteHistoryScan = async (scanId) => {
    const sid = String(scanId ?? '').trim()
    if (!sid || deletingScanId) return
    if (!window.confirm(t('dashboard.deleteScanConfirm'))) return
    setHistoryDeleteError('')
    setDeletingScanId(sid)
    try {
      await deleteScan(sid)
      try {
        window.dispatchEvent(new Event('crece-brand-config-changed'))
      } catch {
        /* ignore */
      }
      await reloadScans()
    } catch (e) {
      setHistoryDeleteError(e?.message || t('dashboard.deleteScanError'))
    } finally {
      setDeletingScanId(null)
    }
  }

  useEffect(() => {
    if (profileTab !== 'historico') return undefined
    let cancelled = false
    setShareLogLoading(true)
    setShareLogError('')
    getProfileBrandShareLog(50)
      .then((d) => {
        if (!cancelled) setShareLog(Array.isArray(d?.events) ? d.events : [])
      })
      .catch((e) => {
        if (!cancelled) setShareLogError(e?.message || t('perfil.history.shareLogError'))
      })
      .finally(() => {
        if (!cancelled) setShareLogLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [profileTab, t])

  useEffect(() => {
    let cancelled = false
    setBrandsLoading(true)
    listBrands()
      .then((d) => {
        if (!cancelled) {
          setBrandsPayload(d)
          setBrandsError('')
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setBrandsError(e?.message || t('perfil.errors.brands'))
          setBrandsPayload(null)
        }
      })
      .finally(() => {
        if (!cancelled) setBrandsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const reloadBrands = () =>
    listBrands()
      .then((d) => {
        setBrandsPayload(d)
        setBrandsError('')
      })
      .catch((e) => setBrandsError(e?.message || t('perfil.errors.brandsUpdate')))

  const handleLeaveSharedBrand = async (b) => {
    const label = (b?.url || '').replace(/^https?:\/\//, '') || t('perfil.brands.sharedBadge')
    if (!window.confirm(t('perfil.brands.leaveConfirm', { label }))) return
    setLeavingId(b.id)
    setBrandsError('')
    try {
      await leaveSharedBrand(b.id)
      await reloadBrands()
    } catch (e) {
      setBrandsError(e?.message || t('perfil.errors.leaveBrand'))
    } finally {
      setLeavingId(null)
    }
  }

  const handleDeleteBrand = async (b) => {
    const label = (b?.url || '').replace(/^https?:\/\//, '') || 'esta marca'
    if (!window.confirm(t('perfil.brands.deleteConfirm', { label }))) {
      return
    }
    setDeletingId(b.id)
    setBrandsError('')
    try {
      await deleteBrand(b.id)
      await reloadBrands()
    } catch (e) {
      setBrandsError(e?.message || t('perfil.errors.deleteBrand'))
    } finally {
      setDeletingId(null)
    }
  }

  const brandsList = brandsPayload?.brands || []
  const activeBrandId = brandsPayload?.active_brand_id

  const trialBrandLock = isTrialPlanRestricted(user)

  const deletableBrands = useMemo(
    () => brandsList.filter((b) => !trialBrandLock && !b.is_shared),
    [brandsList, trialBrandLock],
  )

  useEffect(() => {
    const ids = new Set(brandsList.map((b) => b.id))
    setSelectedBrandIds((prev) => {
      const next = new Set([...prev].filter((id) => ids.has(id)))
      return next.size === prev.size ? prev : next
    })
    setExpandedBrandIds((prev) => {
      const next = new Set([...prev].filter((id) => ids.has(id)))
      return next.size === prev.size ? prev : next
    })
  }, [brandsList])

  const toggleBrandExpanded = useCallback((brandId) => {
    setExpandedBrandIds((prev) => {
      const next = new Set(prev)
      if (next.has(brandId)) next.delete(brandId)
      else next.add(brandId)
      return next
    })
  }, [])

  const toggleBrandSelected = useCallback((brandId) => {
    setSelectedBrandIds((prev) => {
      const next = new Set(prev)
      if (next.has(brandId)) next.delete(brandId)
      else next.add(brandId)
      return next
    })
  }, [])

  const allDeletableSelected =
    deletableBrands.length > 0 && deletableBrands.every((b) => selectedBrandIds.has(b.id))

  const toggleSelectAllBrands = () => {
    if (allDeletableSelected) {
      setSelectedBrandIds(new Set())
      return
    }
    setSelectedBrandIds(new Set(deletableBrands.map((b) => b.id)))
  }

  const handleDeleteSelectedBrands = async () => {
    const ids = [...selectedBrandIds]
    if (ids.length === 0 || bulkDeleting) return
    if (!window.confirm(t('perfil.brands.deleteSelectedConfirm', { n: ids.length }))) return
    setBulkDeleting(true)
    setBrandsError('')
    try {
      for (const id of ids) {
        await deleteBrand(id)
      }
      setSelectedBrandIds(new Set())
      setExpandedBrandIds(new Set())
      await reloadBrands()
    } catch (e) {
      setBrandsError(e?.message || t('perfil.errors.deleteBrand'))
    } finally {
      setBulkDeleting(false)
    }
  }

  return (
    <div className="w-full max-w-[1400px] mx-auto">
      <h1 className="text-xl sm:text-2xl font-bold text-crece-ink tracking-tight mb-1">{t('perfil.title')}</h1>
      <p className="text-crece-muted mb-4 sm:mb-5">{iosApp && !appleIap ? t('perfil.introIos') : t('perfil.intro')}</p>

      <div
        className="sticky top-0 z-20 -mx-4 mb-6 border-b border-gray-200/90 bg-crece-bg/95 px-4 pb-3 pt-1 backdrop-blur-md dark:border-white/10 sm:static sm:mx-0 sm:mb-8 sm:border-0 sm:bg-transparent sm:p-0 sm:backdrop-blur-none"
      >
        <div
          className="flex gap-1.5 overflow-x-auto pb-1 [-webkit-overflow-scrolling:touch] scroll-px-3 snap-x snap-mandatory sm:flex-wrap sm:overflow-visible sm:gap-2 sm:snap-none"
          role="tablist"
          aria-label={t('perfil.tabs.aria')}
        >
          {visibleProfileTabs.map(({ id, labelKey }) => {
            const selected = profileTab === id
            return (
              <button
                key={id}
                type="button"
                role="tab"
                id={`${profileTabBaseId}-tab-${id}`}
                aria-selected={selected}
                aria-controls={`${profileTabBaseId}-panel-${id}`}
                tabIndex={selected ? 0 : -1}
                onClick={() => selectProfileTab(id)}
                className={`shrink-0 snap-start whitespace-nowrap rounded-full px-3.5 py-2 text-sm font-semibold transition-colors sm:px-4 ${
                  selected
                    ? 'bg-crece-mint text-zinc-950 shadow-sm ring-1 ring-black/5 dark:ring-white/10'
                    : 'border border-transparent bg-white/70 text-crece-muted hover:bg-gray-100 hover:text-crece-ink dark:bg-zinc-900/70 dark:hover:bg-zinc-800 dark:hover:text-zinc-100'
                }`}
              >
                {t(labelKey)}
              </button>
            )
          })}
        </div>
      </div>

      <div
        id={`${profileTabBaseId}-panel-cuenta`}
        role="tabpanel"
        aria-labelledby={`${profileTabBaseId}-tab-cuenta`}
        hidden={profileTab !== 'cuenta'}
        className={profileTab !== 'cuenta' ? 'hidden' : undefined}
      >
      <div className="crece-card p-6 sm:p-8 mb-6">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-3">{t('perfil.account')}</h2>
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
          <div className="min-w-0">
            <p className="text-crece-ink font-semibold text-lg">{user?.name || t('common.user')}</p>
            <p className="text-sm text-crece-muted mt-1">{user?.email}</p>
            {(!iosApp || appleIap) && user?.plan_name ? (
              <p className="text-sm mt-2">
                <span className="text-crece-muted">{t('perfil.plan')} </span>
                <span className="font-semibold text-crece-ink">{user.plan_name}</span>
                {user.max_brands != null ? (
                  <span className="text-crece-muted"> {t('perfil.brandsUpTo', { count: user.max_brands })}</span>
                ) : null}
              </p>
            ) : null}
          </div>
          <div className="ml-auto flex shrink-0 flex-wrap items-center justify-end gap-2">
            {onLogout ? (
              <button
                type="button"
                onClick={() => onLogout()}
                className="inline-flex min-h-[44px] items-center justify-center rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold text-crece-ink hover:bg-gray-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800"
              >
                {t('layout.scan.logout')}
              </button>
            ) : null}
            <button
              type="button"
              disabled={deletingAccount}
              onClick={() => void handleDeleteAccount()}
              className="inline-flex min-h-[44px] items-center justify-center rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm font-semibold text-rose-800 hover:bg-rose-100 disabled:cursor-not-allowed disabled:opacity-50 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300 dark:hover:bg-rose-950/50"
            >
              {deletingAccount ? t('perfil.accountSection.deleting') : t('perfil.accountSection.delete')}
            </button>
          </div>
        </div>
        {!iosApp && user?.plan_name === 'Admin' && !user?.is_platform_admin ? (
          <p className="text-xs text-amber-800 dark:text-amber-200/90 mt-3 rounded-lg bg-amber-50 dark:bg-amber-950/40 px-3 py-2 border border-amber-200/80 dark:border-amber-800/50">
            {t('perfil.adminHint')}
          </p>
        ) : null}
        {deleteAccountError ? (
          <p className="mt-3 text-sm text-red-600 dark:text-red-400" role="alert">
            {deleteAccountError}
          </p>
        ) : null}
        <p className="mt-3 text-xs leading-relaxed text-crece-muted">
          {t('perfil.accountSection.deleteHint')}
        </p>
      </div>

      <div className="crece-card p-6 sm:p-8 mb-6">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">{t('perfil.brands.title')}</h2>
        <p className="text-sm text-crece-muted mb-4">
          {t('perfil.brands.intro')}
        </p>
        {brandsLoading ? (
          <LoadingQuipRotator className="text-sm text-crece-muted" intervalMs={3000} />
        ) : brandsError ? (
          <p className="text-sm text-red-600" role="alert">
            {brandsError}
          </p>
        ) : brandsList.length === 0 ? (
          trialBrandLock && !iosApp ? (
            <p className="text-sm text-crece-muted">
              {t('perfil.brands.trialEmpty')}{' '}
              <Link to={setupPathOrTrialPayments(user)} className="font-semibold text-crece-ink underline">
                {t('perfil.brands.trialEmptySetup')}
              </Link>
              . {t('perfil.brands.trialEmptyAfter')}
            </p>
          ) : (
            <p className="text-sm text-crece-muted">
              {t('perfil.brands.emptyBefore')}{' '}
              <strong className="text-crece-ink">{t('perfil.brands.emptyStrong')}</strong> {t('perfil.brands.emptyAfter')}{' '}
              <Link to="/marcas/nueva" className="font-semibold text-crece-ink underline">
                {t('perfil.brands.emptyLink')}
              </Link>
              .
            </p>
          )
        ) : (
          <>
            {deletableBrands.length > 0 ? (
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-gray-100 dark:border-white/10 bg-gray-50/60 dark:bg-zinc-900/40 px-3 py-2.5 sm:px-4">
                <label className="inline-flex items-center gap-2 text-sm text-crece-ink dark:text-zinc-100 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={allDeletableSelected}
                    disabled={bulkDeleting}
                    onChange={toggleSelectAllBrands}
                    className="h-4 w-4 rounded border-gray-300 text-crece-mint focus:ring-crece-mint/40 dark:border-white/20 dark:bg-zinc-900"
                  />
                  <span>{t('perfil.brands.selectAll')}</span>
                </label>
                {selectedBrandIds.size > 0 ? (
                  <button
                    type="button"
                    disabled={bulkDeleting}
                    onClick={() => void handleDeleteSelectedBrands()}
                    className="text-sm font-semibold text-rose-700 hover:underline disabled:cursor-not-allowed disabled:opacity-40 dark:text-rose-400"
                  >
                    {bulkDeleting
                      ? t('perfil.brands.deleting')
                      : t('perfil.brands.deleteSelected', { n: selectedBrandIds.size })}
                  </button>
                ) : null}
              </div>
            ) : null}
            <ul className="space-y-2">
              {brandsList.map((b) => {
                const isActive = b.is_active ?? b.id === activeBrandId
                const canSelect = !trialBrandLock && !b.is_shared
                return (
                  <BrandProfileCard
                    key={b.id}
                    brand={b}
                    isActive={isActive}
                    isExpanded={expandedBrandIds.has(b.id)}
                    isSelected={selectedBrandIds.has(b.id)}
                    canSelect={canSelect}
                    deleting={deletingId === b.id}
                    leaving={leavingId === b.id}
                    bulkDeleting={bulkDeleting}
                    user={user}
                    recalcBanner={Boolean(recalcBannerByBrand[b.id])}
                    onToggleExpand={toggleBrandExpanded}
                    onToggleSelect={toggleBrandSelected}
                    onLeave={handleLeaveSharedBrand}
                    onSaved={reloadBrands}
                    onBackgroundRecalcStarted={markBackgroundRecalcForBrand}
                    t={t}
                  />
                )
              })}
            </ul>
          </>
        )}
      </div>

      {user?.is_platform_admin ? (
        <div className="crece-card p-6 sm:p-8 mb-6 border border-amber-200/70 dark:border-amber-800/40 bg-amber-50/40 dark:bg-amber-950/20">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-amber-900 dark:text-amber-200/90 mb-2">
            {t('perfil.adminBox.title')}
          </h2>
          <p className="text-sm text-crece-muted mb-4">
            {t('perfil.adminBox.body')}
          </p>
          <div className="flex flex-col sm:flex-row flex-wrap gap-2">
            <Link
              to="/admin/usuarios"
              className="inline-flex items-center justify-center rounded-xl bg-amber-500 px-4 py-2.5 text-sm font-semibold text-amber-950 hover:bg-amber-400"
            >
              {t('perfil.adminBox.usersBrands')}
            </Link>
            <Link
              to="/admin/actividad"
              className="inline-flex items-center justify-center rounded-xl border border-black/10 dark:border-white/15 px-4 py-2.5 text-sm font-medium text-crece-ink dark:text-zinc-100 hover:bg-black/5 dark:hover:bg-white/10"
            >
              {t('layout.admin.activity')}
            </Link>
          </div>
        </div>
      ) : null}

        {canWhiteLabel ? (
          <div className="crece-card p-6 sm:p-8 mb-6">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">{t('perfil.whiteLabel.title')}</h2>
            <p className="text-sm text-crece-muted mb-4">{t('perfil.whiteLabel.hint')}</p>
            <label className="block text-sm font-medium text-crece-ink mb-1.5" htmlFor="white-label-name">
              {t('perfil.whiteLabel.nameLabel')}
            </label>
            <input
              id="white-label-name"
              value={wlName}
              onChange={(e) => setWlName(e.target.value)}
              maxLength={120}
              placeholder={t('perfil.whiteLabel.namePlaceholder')}
              className="mb-4 w-full max-w-md rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm text-crece-ink shadow-sm dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100"
            />
            <label className="block text-sm font-medium text-crece-ink mb-1.5" htmlFor="white-label-logo">
              {t('perfil.whiteLabel.logoLabel')}
            </label>
            <input
              id="white-label-logo"
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={(e) => {
                const file = e.target.files?.[0] || null
                setWlFile(file)
                setWlRemove(false)
                setWlErr('')
                if (file) setWlPreview(URL.createObjectURL(file))
              }}
              className="block w-full max-w-md text-sm text-crece-ink file:mr-3 file:rounded-lg file:border-0 file:bg-gray-100 file:px-3 file:py-2 file:text-sm file:font-semibold file:text-crece-ink dark:text-zinc-100 dark:file:bg-zinc-800 dark:file:text-zinc-100"
            />
            <p className="mt-1.5 text-xs text-crece-muted">{t('perfil.whiteLabel.logoHint')}</p>
            {wlPreview && !wlRemove ? (
              <img src={wlPreview} alt="" className="mt-3 h-12 w-auto max-w-[12rem] object-contain" />
            ) : null}
            {wlHasLogo || wlFile ? (
              <button
                type="button"
                onClick={() => {
                  setWlFile(null)
                  setWlPreview('')
                  setWlRemove(true)
                }}
                className="mt-3 block text-sm font-medium text-crece-muted underline-offset-2 hover:underline"
              >
                {t('perfil.whiteLabel.removeLogo')}
              </button>
            ) : null}
            <button
              type="button"
              disabled={wlBusy}
              onClick={() => {
                setWlBusy(true)
                setWlErr('')
                setWlMsg('')
                saveWhiteLabel({ name: wlName, logoFile: wlFile, removeLogo: wlRemove })
                  .then((data) => {
                    const hasLogo = Boolean(data?.white_label_has_logo)
                    setWlHasLogo(hasLogo)
                    setWlFile(null)
                    setWlRemove(false)
                    if (!hasLogo) setWlPreview('')
                    setWlMsg(t('perfil.whiteLabel.saved'))
                  })
                  .catch((e) => setWlErr(e?.message || t('perfil.whiteLabel.error')))
                  .finally(() => setWlBusy(false))
              }}
              className="mt-4 rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-900 hover:opacity-95 disabled:opacity-40"
            >
              {wlBusy ? t('perfil.whiteLabel.saving') : t('perfil.whiteLabel.save')}
            </button>
            {wlMsg ? <p className="mt-3 text-sm font-medium text-emerald-800 dark:text-emerald-200/90" role="status">{wlMsg}</p> : null}
            {wlErr ? <p className="mt-3 text-sm text-red-700 dark:text-red-300" role="alert">{wlErr}</p> : null}
          </div>
        ) : null}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 sm:gap-6">
        <div className="crece-card h-full p-6 sm:p-8">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">{t('perfil.appearance.title')}</h2>
          <p className="text-sm text-crece-muted mb-4">
            {t('perfil.appearance.hint')}
          </p>
          <div className="flex items-center justify-between gap-4">
            <span className="text-sm font-medium text-crece-ink">{t('perfil.appearance.dark')}</span>
            <button
              type="button"
              role="switch"
              aria-checked={darkMode}
              onClick={toggleDarkMode}
              className={`relative inline-flex h-8 w-14 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-crece-mint focus-visible:ring-offset-2 dark:focus-visible:ring-offset-zinc-900 ${
                darkMode ? 'bg-crece-mint' : 'bg-gray-200 dark:bg-zinc-600'
              }`}
            >
              <span
                className={`pointer-events-none inline-block h-7 w-7 transform rounded-full bg-white shadow ring-0 transition ${
                  darkMode ? 'translate-x-6' : 'translate-x-0.5'
                }`}
              />
            </button>
          </div>
        </div>

        <div className="crece-card h-full p-6 sm:p-8">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">{t('perfil.language.title')}</h2>
          <p className="text-sm text-crece-muted mb-4">{t('perfil.language.hint')}</p>
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="crecerank-locale" className="sr-only">
              {t('perfil.language.title')}
            </label>
            <select
              id="crecerank-locale"
              value={locale}
              onChange={(e) => setLocale(e.target.value)}
              className="rounded-xl border border-gray-200 dark:border-white/15 bg-white dark:bg-zinc-900 px-3 py-2 text-sm font-medium text-crece-ink shadow-sm focus:outline-none focus:ring-2 focus:ring-crece-mint/40"
            >
              <option value="es">{t('perfil.language.es')}</option>
              <option value="en">{t('perfil.language.en')}</option>
              <option value="pt">{t('perfil.language.pt')}</option>
            </select>
          </div>
        </div>

        <div className="crece-card h-full p-6 sm:p-8">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-1">
            {t('perfil.onboarding.title')}
          </h2>
          <p className="text-sm text-crece-muted mb-4">{t('perfil.onboarding.hint')}</p>
          <button
            type="button"
            onClick={handleResetOnboarding}
            className="rounded-xl border border-black/10 bg-white px-4 py-2.5 text-sm font-semibold text-crece-ink shadow-sm hover:bg-gray-50 dark:border-white/15 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800"
          >
            {t('perfil.onboarding.resetCta')}
          </button>
          {onboardingResetMsg ? (
            <p className="mt-3 text-sm font-medium text-emerald-800 dark:text-emerald-200/90" role="status">
              {onboardingResetMsg}
            </p>
          ) : null}
        </div>

        <div className="crece-card h-full p-6 sm:p-8">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-2">
            {t('perfil.accountSection.legalTitle')}
          </h2>
          <p className="text-xs leading-relaxed text-crece-muted mb-3">
            {t('perfil.accountSection.privacyPolicyHint')}
          </p>
          <a
            href={PRIVACY_POLICY_URL}
            target="_blank"
            rel="noopener noreferrer"
            onClick={(event) => {
              // En la shell nativa el enlace cargaría el sitio dentro del WebView, sin forma de volver.
              if (typeof window !== 'undefined' && window.ReactNativeWebView) {
                event.preventDefault()
                openLegalUrl(PRIVACY_POLICY_URL)
              }
            }}
            className="inline-flex min-h-[44px] items-center text-sm font-semibold text-crece-ink underline underline-offset-2 hover:text-crece-mint dark:text-zinc-100"
          >
            {t('perfil.accountSection.privacyPolicy')} ↗
          </a>
        </div>
        </div>
      </div>

      <div
        id={`${profileTabBaseId}-panel-pagos`}
        role="tabpanel"
        aria-labelledby={`${profileTabBaseId}-tab-pagos`}
        hidden={profileTab !== 'pagos'}
        className={profileTab !== 'pagos' ? 'hidden' : undefined}
      >
        {showTrialDaysBanner && trialDaysLeft != null ? (
          <div
            className="mb-6 rounded-xl border border-sky-300/90 bg-sky-50 px-4 py-3 text-sm font-semibold text-sky-950 shadow-sm dark:border-sky-500/45 dark:bg-sky-950/45 dark:text-sky-50"
            role="status"
          >
            {trialDaysLeft <= 0 ? t('pagos.trialLastDayBanner') : t('pagos.trialDaysBanner', { n: trialDaysLeft })}
          </div>
        ) : null}
        {trialSecondScanReason ? (
          <div
            className="mb-6 rounded-xl border border-amber-200/90 bg-amber-50/90 px-4 py-3 text-sm text-amber-950 dark:border-amber-700/50 dark:bg-amber-950/35 dark:text-amber-100"
            role="status"
          >
            {t('pagos.trialSecondScanBanner')}
          </div>
        ) : null}
        <BillingSubscriptionPanel user={user} analyticsSurface="perfil" />
      </div>

      <div
        id={`${profileTabBaseId}-panel-historico`}
        role="tabpanel"
        aria-labelledby={`${profileTabBaseId}-tab-historico`}
        hidden={profileTab !== 'historico'}
        className={profileTab !== 'historico' ? 'hidden' : undefined}
      >
      <div className="crece-card p-6 sm:p-8">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-crece-muted mb-4">{t('perfil.history.title')}</h2>
        <div className="mb-8 pb-8 border-b border-gray-100 dark:border-white/10">
          <h3 className="text-sm font-semibold text-crece-ink mb-2">{t('perfil.history.auditHeading')}</h3>
          {shareLogLoading ? (
            <LoadingQuipRotator className="text-crece-muted text-sm" intervalMs={3000} />
          ) : shareLogError ? (
            <p className="text-sm text-red-600" role="alert">
              {shareLogError}
            </p>
          ) : shareLog.length === 0 ? (
            <p className="text-sm text-crece-muted">{t('perfil.history.auditEmpty')}</p>
          ) : (
            <ul className="space-y-3">
              {shareLog.map((ev) => (
                <li key={ev.id} className="text-sm border-b border-gray-50 dark:border-white/5 pb-3 last:border-0">
                  <p className="text-xs text-crece-muted">{formatDate(ev.created_at)}</p>
                  <p className="font-medium text-crece-ink mt-0.5">{ev.action}</p>
                  {ev.detail && typeof ev.detail === 'object' ? (
                    <pre className="mt-1 text-[11px] text-crece-muted whitespace-pre-wrap break-all max-h-24 overflow-y-auto">
                      {JSON.stringify(ev.detail, null, 0)}
                    </pre>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </div>
        {loading && <LoadingQuipRotator className="text-crece-muted text-sm" intervalMs={3000} />}
        {error && (
          <p className="text-sm text-red-600 mb-4" role="alert">
            {error}
          </p>
        )}
        {historyDeleteError ? (
          <p className="text-sm text-red-600 mb-4" role="alert">
            {historyDeleteError}
          </p>
        ) : null}
        {!loading && !error && scans.length === 0 && (
          <p className="text-crece-muted text-sm">
            {t('perfil.history.empty')}
          </p>
        )}
        {!loading && scans.length > 0 && (
          <ul className="space-y-2">
            {scans
              .filter((s) => s.status !== 'running')
              .map((s) => (
              <li
                key={s.scan_id}
                className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 py-4 border-b border-gray-100 last:border-0"
              >
                <div className="min-w-0">
                  <p className="text-sm text-crece-muted">{formatDate(s.started_at)}</p>
                  <div className="mt-1 min-w-0">
                    {s.brand_url ? (
                      <p className="text-xs text-crece-muted break-all">
                        <span className="text-crece-muted">{t('perfil.history.url')} </span>
                        <span className="font-medium text-crece-ink">{s.brand_url}</span>
                      </p>
                    ) : (
                      <p className="text-xs text-crece-muted">
                        {t('perfil.history.urlMissing')}
                      </p>
                    )}
                  </div>
                  <p className="text-xs mt-1">
                    <span
                      className={`font-semibold ${
                        s.status === 'failed'
                          ? 'text-red-600'
                          : s.status === 'running'
                            ? 'text-amber-700'
                            : 'text-crece-ink'
                      }`}
                    >
                      {s.status === 'failed'
                        ? t('perfil.history.failed')
                        : s.status === 'running'
                          ? t('perfil.history.running')
                          : t('perfil.history.completed')}
                    </span>
                    {s.visibility_pct != null && s.status === 'completed' ? (
                      <span className="text-crece-muted"> {t('perfil.history.visibility', { pct: s.visibility_pct })}</span>
                    ) : null}
                    {s.status === 'running' ? (
                      <span className="text-crece-muted"> {t('perfil.history.runningHint')}</span>
                    ) : null}
                  </p>
                  {s.status === 'failed' && s.error ? (
                    <p className="text-xs text-red-600 mt-1 line-clamp-2" title={s.error}>
                      {s.error}
                    </p>
                  ) : null}
                </div>
                <div className="flex flex-wrap gap-3 shrink-0 items-center">
                  {s.finished_at && s.status === 'completed' ? (
                    <>
                      <Link
                        to={`/dashboard?scan_id=${encodeURIComponent(s.scan_id)}`}
                        className="text-sm font-semibold text-crece-ink hover:text-crece-mint-hover"
                      >
                        {t('perfil.history.dashboardLink')}
                      </Link>
                      <Link
                        to={`/prompts?scan_id=${encodeURIComponent(s.scan_id)}`}
                        className="text-sm font-medium text-crece-muted hover:text-crece-ink"
                      >
                        {t('perfil.history.promptsLink')}
                      </Link>
                      <Link
                        to={`/fuentes?scan_id=${encodeURIComponent(s.scan_id)}`}
                        className="text-sm font-medium text-crece-muted hover:text-crece-ink"
                      >
                        {t('perfil.history.fuentesLink')}
                      </Link>
                      <button
                        type="button"
                        onClick={() => void handleDeleteHistoryScan(s.scan_id)}
                        disabled={deletingScanId === s.scan_id}
                        className="text-sm font-medium text-red-700 hover:text-red-900 dark:text-red-400 dark:hover:text-red-300 disabled:opacity-50"
                      >
                        {deletingScanId === s.scan_id ? t('perfil.history.deleteScanBusy') : t('perfil.history.deleteScan')}
                      </button>
                    </>
                  ) : s.status === 'running' ? (
                    <Link to="/dashboard" className="text-sm font-semibold text-crece-ink">
                      {t('perfil.history.viewDashboard')}
                    </Link>
                  ) : (
                    <>
                      <Link
                        to={`/dashboard?scan_id=${encodeURIComponent(s.scan_id)}`}
                        className="text-sm font-semibold text-crece-ink"
                      >
                        {t('perfil.history.detail')}
                      </Link>
                      {s.finished_at ? (
                        <button
                          type="button"
                          onClick={() => void handleDeleteHistoryScan(s.scan_id)}
                          disabled={deletingScanId === s.scan_id}
                          className="text-sm font-medium text-red-700 hover:text-red-900 dark:text-red-400 dark:hover:text-red-300 disabled:opacity-50"
                        >
                          {deletingScanId === s.scan_id ? t('perfil.history.deleteScanBusy') : t('perfil.history.deleteScan')}
                        </button>
                      ) : null}
                    </>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
      </div>
      <div
        id={`${profileTabBaseId}-panel-mcp`}
        role="tabpanel"
        aria-labelledby={`${profileTabBaseId}-tab-mcp`}
        hidden={profileTab !== 'mcp'}
        className={profileTab !== 'mcp' ? 'hidden' : undefined}
      >
        {profileTab === 'mcp' ? <McpProfilePanel /> : null}
      </div>
    </div>
  )
}

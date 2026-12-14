import { useLayoutEffect, useMemo, useState } from 'react'
import { Outlet, NavLink, Link, useLocation } from 'react-router-dom'
import { scrollAppMainToTop } from './utils/scrollAppMain.js'
import { brandSwitcherAfterPickPath } from './utils/brandSwitcherPath.js'
import BrandLogo from './components/BrandLogo.jsx'
import BrandSwitcher from './components/BrandSwitcher.jsx'
import { setupPathOrTrialPayments } from './utils/trialScanNav.js'
import { profilePaymentsPath } from './utils/profilePaymentsNav.js'
import { isFirstTimeSetupPath } from './utils/firstTimeSetupPath.js'
import { useScanRunning } from './ScanRunningContext.jsx'
import { useI18n } from './i18n/I18nContext.jsx'
import { AnalysisProviderProvider, useAnalysisProvider } from './context/AnalysisProviderContext.jsx'
import { PromptSetProvider } from './context/PromptSetContext.jsx'
import { LlmProviderIcon } from './components/LlmProviderIcon.jsx'
import MacosBillingLink from './components/MacosBillingLink.jsx'
import { isMacosApp, isNativeApp } from './utils/macosApp.js'

const navClass = ({ isActive }) =>
  `flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[12.5px] font-medium transition-colors ${
    isActive
      ? 'bg-crece-mint-soft text-crece-ink dark:bg-zinc-800 dark:text-zinc-100 dark:ring-1 dark:ring-white/10'
      : 'text-crece-muted hover:bg-black/5 hover:text-crece-ink dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100'
  }`

function IconDashboard() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.75} d="M4 6a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2H6a2 2 0 01-2-2V6zM14 6a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2h-2a2 2 0 01-2-2V6zM4 16a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2H6a2 2 0 01-2-2v-2zM14 16a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2h-2a2 2 0 01-2-2v-2z" />
    </svg>
  )
}
function IconPrompts() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.75} d="M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
    </svg>
  )
}
function IconFuentes() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.75} d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1" />
    </svg>
  )
}
function IconCompetidores() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={1.75}
        d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z"
      />
    </svg>
  )
}

function IconGeoAccionables() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={1.75}
        d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4"
      />
    </svg>
  )
}
function IconPerfil() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.75} d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
    </svg>
  )
}
function IconGuia() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={1.75}
        d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253"
      />
    </svg>
  )
}
function IconPlus() {
  return (
    <svg className="h-5 w-5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
    </svg>
  )
}

function IconSpinner({ className = 'h-4 w-4' }) {
  return (
    <svg
      className={`shrink-0 animate-spin ${className}`}
      xmlns="http://www.w3.org/2000/svg"
      fill="none"
      viewBox="0 0 24 24"
      aria-hidden
    >
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path
        className="opacity-80"
        fill="currentColor"
        d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
      />
    </svg>
  )
}
function IconMenu() {
  return (
    <svg className="h-6 w-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
    </svg>
  )
}
function IconClose() {
  return (
    <svg className="h-6 w-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
    </svg>
  )
}

function IconChevronLeft() {
  return (
    <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
    </svg>
  )
}

function IconChevronRight() {
  return (
    <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
    </svg>
  )
}

const SIDEBAR_COLLAPSED_KEY = 'crece_sidebar_collapsed'

function readDesktopSidebarCollapsed() {
  try {
    return window.localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === '1'
  } catch {
    return false
  }
}

function writeDesktopSidebarCollapsed(collapsed) {
  try {
    window.localStorage.setItem(SIDEBAR_COLLAPSED_KEY, collapsed ? '1' : '0')
  } catch {
    /* ignore quota / private mode */
  }
}

const sidebarToggleBtnClass =
  'inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-crece-muted hover:bg-black/5 hover:text-crece-ink dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100'

function IconShield() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={1.75}
        d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"
      />
    </svg>
  )
}
function IconUsers() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={1.75}
        d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z"
      />
    </svg>
  )
}

function IconPilot() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
      <path strokeLinecap="round" strokeLinejoin="round" d="M5 12h11" />
      <path strokeLinecap="round" strokeLinejoin="round" d="M12 6l7 6-7 6" />
      <circle cx="4.5" cy="12" r="1.2" fill="currentColor" stroke="none" />
    </svg>
  )
}

function IconBeaker() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={1.75}
        d="M9 3h6m-1 0v5.5l4.8 8.4A2 2 0 0117.07 20H6.93a2 2 0 01-1.73-3.1L10 8.5V3m-4 11h12"
      />
    </svg>
  )
}

function SidebarLinks({ onNavigate, user }) {
  const { t } = useI18n()
  const close = onNavigate || (() => {})
  const admin = user?.is_platform_admin
  return (
    <nav className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-3 space-y-1.5">
      <NavLink to="/dashboard" className={navClass} onClick={close}>
        <IconDashboard />
        {t('layout.nav.dashboard')}
      </NavLink>
      <NavLink to="/prompts" className={navClass} onClick={close}>
        <IconPrompts />
        {t('layout.nav.prompts')}
      </NavLink>
      <NavLink to="/fuentes" className={navClass} onClick={close}>
        <IconFuentes />
        {t('layout.nav.fuentes')}
      </NavLink>
      <NavLink to="/competidores" className={navClass} onClick={close}>
        <IconCompetidores />
        {t('layout.nav.competidores')}
      </NavLink>
      <NavLink to="/accionables-geo" className={navClass} onClick={close}>
        <IconGeoAccionables />
        {t('layout.nav.geoAccionables')}
      </NavLink>
      <NavLink to="/guia" className={navClass} onClick={close}>
        <IconGuia />
        {t('layout.nav.guia')}
      </NavLink>
      <NavLink to="/perfil" className={navClass} onClick={close}>
        <IconPerfil />
        {t('layout.nav.perfil')}
      </NavLink>
      {user?.is_referrer ? (
        <NavLink to="/referidos" className={navClass} onClick={close}>
          <IconUsers />
          {t('layout.nav.referrals')}
        </NavLink>
      ) : null}
      <div className="pt-3">
        <p className="px-3 pb-1.5 text-[12px] font-medium text-crece-ink dark:text-zinc-100">
          {t('layout.nav.novedades')}
        </p>
        <a
          href="https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/"
          target="_blank"
          rel="noopener noreferrer"
          onClick={close}
          title={t('layout.nav.novedadesTitle')}
          className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[12.5px] font-medium text-crece-muted bg-crece-mint-soft/80 ring-1 ring-crece-mint/35 hover:bg-crece-mint-soft hover:text-crece-ink dark:bg-emerald-950/50 dark:text-zinc-400 dark:ring-emerald-400/25 dark:hover:bg-emerald-950/70 dark:hover:text-zinc-100"
        >
          <img src="/llm/chatgpt.png" alt="" className="h-[18px] w-[18px] shrink-0 opacity-80 object-contain dark:brightness-150" />
          <span>{t('layout.nav.novedadesTitle')}</span>
        </a>
      </div>
      {admin ? (
        <>
          <p className="px-3 pt-5 pb-2 text-[9px] font-bold uppercase tracking-[0.14em] text-crece-muted/85 dark:text-zinc-500">
            {t('layout.admin.section')}
          </p>
          <NavLink to="/admin/usuarios" className={navClass} onClick={close}>
            <IconUsers />
            {t('layout.admin.users')}
          </NavLink>
          <NavLink to="/admin/actividad" className={navClass} onClick={close}>
            <IconShield />
            {t('layout.admin.activity')}
          </NavLink>
          <NavLink to="/admin/piloto-automatico" className={navClass} onClick={close}>
            <IconPilot />
            {t('layout.admin.piloto')}
          </NavLink>
          <NavLink to="/admin/testing" className={navClass} onClick={close}>
            <IconBeaker />
            {t('layout.admin.testing')}
          </NavLink>
        </>
      ) : null}
    </nav>
  )
}

/** Barra + texto cuando hay scan en background (aunque cerraste el modal en Setup). */
function SidebarScanActivity({ active }) {
  const { t } = useI18n()
  if (!active) return null
  return (
    <div className="shrink-0 border-t border-black/5 bg-amber-50/90 px-3 py-2.5 dark:border-white/10 dark:bg-amber-950/35">
      <p className="flex items-center gap-2 text-[11px] font-semibold text-amber-950 dark:text-amber-100">
        <span
          className="inline-flex h-2 w-2 shrink-0 rounded-full bg-crece-mint shadow-[0_0_8px_#2AFEB7] animate-pulse"
          aria-hidden
        />
        {t('layout.scan.running')}
      </p>
      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-amber-200/80 dark:bg-amber-900/50 relative">
        <div
          className="absolute inset-y-0 left-0 w-[42%] rounded-full bg-gradient-to-r from-transparent via-crece-mint to-transparent opacity-95 crece-scan-shimmer"
          aria-hidden
        />
      </div>
    </div>
  )
}

/** Misma duración que el trial en backend (planes). */
const TRIAL_LENGTH_DAYS = 14

function trialDaysRemainingFromIso(iso) {
  if (!iso) return null
  const end = new Date(iso)
  if (Number.isNaN(end.getTime())) return null
  const ms = end.getTime() - Date.now()
  if (ms <= 0) return 0
  return Math.ceil(ms / 86400000)
}

/** Barra superior fija: solo plan Prueba vigente (misma regla que el recordatorio del sidebar). */
function StickyTrialBanner({ user }) {
  const { t } = useI18n()
  if (isNativeApp()) return null
  const macosApp = isMacosApp()
  if (!user?.trial_ends_at || (user.is_platform_admin && !user.impersonating)) return null
  if (user.plan_stored !== 'prueba' || user.plan !== 'prueba') return null
  if (user.subscription_blocked) return null
  const days = trialDaysRemainingFromIso(user.trial_ends_at)
  if (days == null) return null
  const line =
    days <= 0 ? t('layout.trial.stickyBarLastDay') : t('layout.trial.stickyBar', { n: days })
  return (
    <div
      role="region"
      aria-label={t('layout.trial.stickyBarAria')}
      className="sticky top-0 z-[55] shrink-0 border-b border-black/10 bg-gradient-to-r from-zinc-900 via-zinc-800 to-zinc-900 text-zinc-50 shadow-md dark:border-white/10 dark:from-zinc-950 dark:via-zinc-900 dark:to-zinc-950"
    >
      <div className="mx-auto flex max-w-[1400px] flex-col items-center justify-center gap-2 px-3 py-2 text-center sm:flex-row sm:gap-4 sm:px-6 sm:py-2.5">
        <div className="w-full min-w-0 max-sm:flex max-sm:justify-center max-sm:overflow-x-auto sm:block sm:overflow-visible">
          <p className="inline-block text-[11px] font-medium leading-tight tracking-tight text-zinc-100 whitespace-nowrap sm:block sm:max-w-2xl sm:text-sm sm:leading-snug sm:tracking-normal sm:whitespace-normal">
            {line}
          </p>
        </div>
        {macosApp ? (
          <MacosBillingLink className="inline-flex shrink-0 justify-center rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-white/10 transition hover:bg-crece-mint-hover">
            {t('layout.trial.stickyCta')}
          </MacosBillingLink>
        ) : (
          <NavLink
            to={profilePaymentsPath()}
            className="inline-flex shrink-0 justify-center rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-white/10 transition hover:bg-crece-mint-hover"
          >
            {t('layout.trial.stickyCta')}
          </NavLink>
        )}
      </div>
    </div>
  )
}

const CORTESIA_WA_E164 = '59898579157'

/** Quien entró por un referido con plan Inicial incluido: el análisis lo lanza a mano. */
function StickyCortesiaBanner({ user }) {
  const { t } = useI18n()
  if (isNativeApp()) return null
  if (user?.plan !== 'cortesia' && user?.plan_stored !== 'cortesia') return null
  const waHref = `https://wa.me/${CORTESIA_WA_E164}?text=${encodeURIComponent(t('layout.cortesia.whatsappMessage'))}`
  return (
    <div
      role="region"
      aria-label={t('layout.cortesia.stickyBarAria')}
      className="sticky top-0 z-[54] shrink-0 border-b border-black/10 bg-crece-mint/15 text-crece-ink dark:border-white/10 dark:bg-crece-mint/10 dark:text-zinc-100"
    >
      <div className="mx-auto flex max-w-[1400px] flex-col items-center justify-center gap-2 px-3 py-2 text-center sm:flex-row sm:gap-4 sm:px-6 sm:py-2.5">
        <p className="min-w-0 text-[11px] font-medium leading-snug sm:max-w-3xl sm:text-sm">
          {t('layout.cortesia.stickyBar')}
        </p>
        <a
          href={waHref}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex shrink-0 justify-center rounded-xl bg-crece-mint px-4 py-2 text-sm font-semibold text-zinc-950 shadow-sm ring-1 ring-black/10 transition hover:bg-crece-mint-hover"
        >
          {t('layout.cortesia.stickyCta')}
        </a>
      </div>
    </div>
  )
}

/** Encima de «Análisis nuevo»: solo cuentas en plan Prueba (BD y plan efectivo). */
function SidebarTrialReminder({ user, onNavigate }) {
  const { t } = useI18n()
  if (isNativeApp()) return null
  const macosApp = isMacosApp()
  const close = onNavigate || (() => {})
  if (!user?.trial_ends_at || (user.is_platform_admin && !user.impersonating)) return null
  if (user.plan_stored !== 'prueba' || user.plan !== 'prueba') return null
  if (user.subscription_blocked) return null
  const days = trialDaysRemainingFromIso(user.trial_ends_at)
  if (days == null) return null
  const pct = Math.min(100, Math.max(0, (days / TRIAL_LENGTH_DAYS) * 100))
  const label = days <= 0 ? t('layout.trial.lastDay') : t('layout.trial.daysLeft', { n: days })
  return (
    <div className="mb-4 rounded-xl border border-black/[0.08] bg-zinc-50/95 px-2.5 py-2 dark:border-white/10 dark:bg-zinc-800/55">
      <p className="text-[10px] font-medium leading-snug text-zinc-600 dark:text-zinc-300">{label}</p>
      <div
        className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-700"
        role="progressbar"
        aria-valuenow={days}
        aria-valuemin={0}
        aria-valuemax={TRIAL_LENGTH_DAYS}
        aria-label={label}
      >
        <div
          className="h-full rounded-full bg-crece-mint transition-[width] duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>
      {macosApp ? (
        <MacosBillingLink
          onNavigate={close}
          className="mt-2 block w-full text-center text-[11px] font-semibold tracking-tight text-zinc-500 underline-offset-2 hover:text-crece-ink hover:underline dark:text-zinc-400 dark:hover:text-zinc-100"
        >
          {t('layout.trial.ctaPlan')}
        </MacosBillingLink>
      ) : (
        <NavLink
          to={profilePaymentsPath()}
          onClick={close}
          className="mt-2 block w-full text-center text-[11px] font-semibold tracking-tight text-zinc-500 underline-offset-2 hover:text-crece-ink hover:underline dark:text-zinc-400 dark:hover:text-zinc-100"
        >
          {t('layout.trial.ctaPlan')}
        </NavLink>
      )}
    </div>
  )
}

/** Siempre visible abajo del sidebar: análisis nuevo, mail, cerrar sesión */
function SidebarDock({ onNavigate, user, onLogout, scanRunning, hideEmailMaxMd }) {
  const { t } = useI18n()
  const close = onNavigate || (() => {})
  return (
    <div className="shrink-0 border-t border-black/5 bg-white p-3 space-y-2 shadow-[0_-8px_24px_-8px_rgb(0_0_0/0.06)] dark:border-white/10 dark:bg-zinc-900">
      <SidebarTrialReminder user={user} onNavigate={onNavigate} />
      {scanRunning ? (
        <div
          role="status"
          aria-disabled="true"
          aria-label={t('layout.scan.processing')}
          className="flex w-full cursor-not-allowed select-none items-center justify-center gap-2 rounded-xl bg-amber-100 px-4 py-3 text-sm font-semibold text-amber-950 shadow-sm ring-1 ring-amber-300/80 dark:bg-amber-950/55 dark:text-amber-50 dark:ring-amber-500/40"
        >
          <IconSpinner className="h-4 w-4 text-amber-800 dark:text-amber-200" />
          {t('layout.scan.processing')}
        </div>
      ) : (
        <NavLink
          to={setupPathOrTrialPayments(user)}
          onClick={close}
          className={({ isActive }) =>
            `flex w-full items-center justify-center gap-2 rounded-xl px-4 py-3 text-sm font-semibold shadow-sm transition-colors text-zinc-900 dark:text-zinc-950 dark:ring-1 dark:ring-white/25 ${
              isActive
                ? 'bg-crece-mint-hover dark:bg-crece-mint dark:brightness-110'
                : 'bg-crece-mint hover:bg-crece-mint-hover dark:hover:brightness-110'
            }`
          }
        >
          <IconPlus />
          {t('layout.scan.newScan')}
        </NavLink>
      )}
      <p
        className={`px-2 text-xs text-crece-muted truncate ${hideEmailMaxMd ? 'max-md:hidden' : ''}`}
        title={user?.email}
      >
        {user?.email}
      </p>
      <button
        type="button"
        onClick={() => {
          close()
          onLogout()
        }}
        className="w-full rounded-xl px-3 py-2 text-left text-[13px] text-crece-muted hover:bg-black/5 hover:text-crece-ink dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
      >
        {t('layout.scan.logout')}
      </button>
    </div>
  )
}

function AnalysisProviderChip() {
  const { t } = useI18n()
  const { showSidebarChip, viewProviders, activeProvider, activeProviderLabel } = useAnalysisProvider()
  if (!showSidebarChip || viewProviders.length === 0) return null

  const chipIcons = viewProviders.length === 1 ? [activeProvider] : viewProviders.slice(0, 3)
  const extraIconCount =
    viewProviders.length > chipIcons.length ? viewProviders.length - chipIcons.length : 0
  const chipLabel =
    viewProviders.length === 1
      ? activeProviderLabel
      : t('adminAnalysisProvider.triggerCount', { count: viewProviders.length })

  return (
    <div className="flex min-w-0 items-center gap-1.5 rounded-lg border border-gray-200/80 bg-gray-50/90 px-2 py-1 text-[11px] font-medium text-crece-muted dark:border-white/10 dark:bg-zinc-800/60 dark:text-zinc-300">
      <span className="inline-flex shrink-0 items-center gap-0.5">
        {chipIcons.map((p) => (
          <LlmProviderIcon key={p} provider={p} size="sm" />
        ))}
        {extraIconCount > 0 ? <span className="text-[10px] leading-none">+{extraIconCount}</span> : null}
      </span>
      <span className="min-w-0 truncate">{t('adminAnalysisProvider.activeChip', { provider: chipLabel })}</span>
    </div>
  )
}

export default function Layout({
  user,
  onLogout,
  impersonation,
  onStopImpersonating,
  simulateFirstTimeUser = false,
  onSetSimulateFirstTimeUser = () => {},
}) {
  const { t } = useI18n()
  const { pathname } = useLocation()
  const brandAfterPickPath = useMemo(() => brandSwitcherAfterPickPath(pathname), [pathname])
  const simplifyMobileSetup = isFirstTimeSetupPath(pathname)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [desktopCollapsed, setDesktopCollapsed] = useState(readDesktopSidebarCollapsed)

  useLayoutEffect(() => {
    scrollAppMainToTop('auto')
  }, [pathname])
  const closeMobile = () => setMobileOpen(false)
  const collapseDesktop = () => {
    setDesktopCollapsed(true)
    writeDesktopSidebarCollapsed(true)
  }
  const expandDesktop = () => {
    setDesktopCollapsed(false)
    writeDesktopSidebarCollapsed(false)
  }
  const { scanRunning, promptRecalcBusy, showPeripheralScanUi } = useScanRunning()
  const sidebarScanOrRecalcBusy = scanRunning || promptRecalcBusy

  return (
    <AnalysisProviderProvider user={user}>
    <PromptSetProvider user={user}>
    <div className="min-h-screen flex flex-col bg-crece-bg text-crece-ink">
      {impersonation ? (
        <div className="shrink-0 z-[60] flex flex-wrap items-center justify-center gap-2 bg-amber-500 text-amber-950 px-2 py-1.5 text-xs font-semibold">
          <span>{t('layout.impersonation', { email: impersonation })}</span>
          {onStopImpersonating ? (
            <button
              type="button"
              onClick={onStopImpersonating}
              className="rounded-lg bg-amber-950/15 px-2 py-0.5 text-[11px] font-bold hover:bg-amber-950/25"
            >
              {t('layout.backToAccount')}
            </button>
          ) : null}
        </div>
      ) : null}
      <StickyTrialBanner user={user} />
      <StickyCortesiaBanner user={user} />
      <div className="flex flex-1 min-h-0 items-stretch">
      <aside
        data-onboarding="sidebar-desktop"
        className={`relative hidden md:flex sticky top-0 h-screen max-h-[100dvh] shrink-0 flex-col min-h-0 overflow-hidden bg-white dark:bg-zinc-950 border-r border-black/5 dark:border-white/10 shadow-[var(--shadow-crece-sidebar)] transition-[width] duration-300 ease-[cubic-bezier(0.4,0,0.2,1)] motion-reduce:transition-none ${
          desktopCollapsed ? 'w-11' : 'w-60'
        }`}
      >
        <div
          className={`flex h-full w-60 min-w-[15rem] shrink-0 flex-col min-h-0 transition-opacity duration-200 ease-out motion-reduce:transition-none ${
            desktopCollapsed ? 'pointer-events-none opacity-0' : 'opacity-100'
          }`}
        >
          <div className="p-4 border-b border-black/5 dark:border-white/10 dark:bg-zinc-900/85 shrink-0 flex flex-col gap-5">
            <div className="flex items-center justify-center gap-0.5">
              <Link to="/dashboard" className="inline-flex min-w-0 overflow-hidden">
                <BrandLogo compact />
              </Link>
              <button
                type="button"
                onClick={collapseDesktop}
                aria-label={t('layout.menu.collapseSidebar')}
                aria-expanded={true}
                title={t('layout.menu.collapseSidebar')}
                className={sidebarToggleBtnClass}
              >
                <IconChevronLeft />
              </button>
            </div>
            <BrandSwitcher afterPickPath={brandAfterPickPath} />
            <AnalysisProviderChip />
          </div>
          <SidebarLinks user={user} />
          <SidebarScanActivity active={showPeripheralScanUi} />
          <SidebarDock
            user={user}
            onLogout={onLogout}
            scanRunning={sidebarScanOrRecalcBusy}
            hideEmailMaxMd={simplifyMobileSetup}
          />
        </div>
        <button
          type="button"
          onClick={expandDesktop}
          aria-label={t('layout.menu.expandSidebar')}
          aria-expanded={false}
          title={t('layout.menu.expandSidebar')}
          tabIndex={desktopCollapsed ? 0 : -1}
          className={`${sidebarToggleBtnClass} absolute left-1/2 top-4 z-10 -translate-x-1/2 transition-opacity duration-200 ease-out motion-reduce:transition-none ${
            desktopCollapsed ? 'opacity-100' : 'pointer-events-none opacity-0'
          }`}
        >
          <IconChevronRight />
        </button>
      </aside>

      {mobileOpen && (
        <button
          type="button"
          className="fixed inset-0 z-40 bg-black/40 md:hidden"
          aria-label={t('layout.menu.closeOverlay')}
          onClick={closeMobile}
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-50 flex h-[100dvh] max-h-[100dvh] w-[min(17.5rem,90vw)] min-h-0 flex-col bg-white shadow-xl transition-transform duration-200 ease-out md:hidden dark:bg-zinc-950 dark:border-white/10 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full pointer-events-none'
        }`}
      >
        <div className="crece-ios-safe-top flex flex-col gap-5 border-b border-black/5 p-4 shrink-0 dark:border-white/10 dark:bg-zinc-900/85">
          <div className="relative flex min-h-10 items-center justify-center">
            <Link to="/dashboard" onClick={closeMobile} className="inline-flex shrink-0">
              <BrandLogo compact />
            </Link>
            <button
              type="button"
              className="absolute right-0 top-1/2 -translate-y-1/2 rounded-lg p-2 text-crece-muted hover:bg-black/5 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
              onClick={closeMobile}
              aria-label={t('layout.menu.close')}
            >
              <IconClose />
            </button>
          </div>
          <div className={simplifyMobileSetup ? 'hidden' : ''}>
            <BrandSwitcher afterPickPath={brandAfterPickPath} />
            <div className="mt-3">
              <AnalysisProviderChip />
            </div>
          </div>
        </div>
        <SidebarLinks onNavigate={closeMobile} user={user} />
        <SidebarScanActivity active={showPeripheralScanUi} />
        <SidebarDock
          onNavigate={closeMobile}
          user={user}
          onLogout={onLogout}
          scanRunning={sidebarScanOrRecalcBusy}
          hideEmailMaxMd={simplifyMobileSetup}
        />
      </aside>

      <div className="flex min-w-0 flex-1 flex-col min-h-screen">
        <header className="crece-ios-safe-top sticky top-0 z-30 flex min-h-[2.75rem] items-center gap-3 border-b border-black/5 bg-white/90 px-4 py-2 backdrop-blur-md md:hidden dark:border-white/10">
          <button
            type="button"
            data-onboarding="mobile-nav-trigger"
            className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-crece-ink hover:bg-black/5 dark:text-zinc-100 dark:hover:bg-zinc-800"
            onClick={() => setMobileOpen(true)}
            aria-label={t('layout.menu.open')}
          >
            <IconMenu />
          </button>
          <Link
            to="/dashboard"
            className="flex h-10 min-w-0 shrink-0 items-center [&_img]:max-h-7 [&_span]:items-center"
          >
            <BrandLogo compact />
          </Link>
        </header>
        <main
          id="crece-app-main"
          className="crece-ios-safe-bottom flex-1 min-w-0 overflow-auto px-4 py-6 sm:px-6 lg:px-8 lg:py-8"
        >
          <Outlet
            context={{
              user,
              simulateFirstTimeUser,
              onSetSimulateFirstTimeUser,
            }}
          />
        </main>
      </div>
      </div>
    </div>
    </PromptSetProvider>
    </AnalysisProviderProvider>
  )
}

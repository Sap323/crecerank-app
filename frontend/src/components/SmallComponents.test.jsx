// @vitest-environment jsdom
import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('../utils/macosApp.js', () => ({ openWebBilling: vi.fn() }))
vi.mock('../webmcp/index.js', () => ({
  ensureWebMcpInstalled: vi.fn(),
  installWebMcp: vi.fn(),
}))
vi.mock('../ScanRunningContext.jsx', () => ({
  useScanRunning: () => ({ scanRunning: false, showPeripheralScanUi: false }),
}))

import ArrowLink from './ArrowLink.jsx'
import BrandLogo from './BrandLogo.jsx'
import LogoutConfirmModal from './LogoutConfirmModal.jsx'
import MacosBillingLink from './MacosBillingLink.jsx'
import PlaybookLearnLink from './PlaybookLearnLink.jsx'
import WhatsAppFloatButton from './WhatsAppFloatButton.jsx'
import WebMcpBridge from './WebMcpBridge.jsx'
import PasswordInput from './PasswordInput.jsx'
import { I18nProvider } from '../i18n/I18nContext.jsx'
import { openWebBilling } from '../utils/macosApp.js'
import { installWebMcp } from '../webmcp/index.js'
import AdminChatgptAdLibraryPage from './adLibrary/AdminChatgptAdLibraryPage.jsx'

vi.mock('./adLibrary/CaptureView.jsx', () => ({ default: () => <div>capture-view</div> }))
vi.mock('./adLibrary/LibraryView.jsx', () => ({ default: () => <div>library-view</div> }))

afterEach(cleanup)

function wrap(ui) {
  return render(
    <I18nProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </I18nProvider>,
  )
}

describe('small components', () => {
  it('renders navigation, logos, password reveal and WhatsApp', () => {
    wrap(
      <>
        <ArrowLink to="/dashboard">Ver dashboard</ArrowLink>
        <BrandLogo />
        <BrandLogo variant="mark" />
        <PasswordInput id="pwd" value="secret" onChange={() => {}} placeholder="Password" />
        <WhatsAppFloatButton />
        <WebMcpBridge />
      </>,
    )
    expect(screen.getByRole('link', { name: /Ver dashboard/ }).getAttribute('href')).toBe('/dashboard')
    expect(screen.getAllByAltText('crecerank').length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: /mostrar|ocultar|show|hide|contraseña|password/i }))
    expect(screen.getByLabelText('WhatsApp: feedback o consultas sobre CreceRank').getAttribute('href')).toContain('wa.me')
    expect(installWebMcp).toHaveBeenCalled()
  })

  it('confirms logout, opens macOS billing and playbook learn links', () => {
    const onCancel = vi.fn()
    const onConfirm = vi.fn()
    wrap(
      <>
        <LogoutConfirmModal open onCancel={onCancel} onConfirm={onConfirm} />
        <MacosBillingLink>Pagar</MacosBillingLink>
        <PlaybookLearnLink learn={{ url: 'https://example.com/video', type: 'video', label: 'Ver video' }} t={(k) => k} />
        <PlaybookLearnLink learn={{ url: '/guia', label: 'Guía' }} t={(k) => k} />
      </>,
    )
    fireEvent.click(screen.getByRole('button', { name: /cancel|cancelar/i }))
    expect(onCancel).toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Pagar' }))
    expect(openWebBilling).toHaveBeenCalled()
    expect(screen.getByRole('link', { name: /Ver video/ }).getAttribute('href')).toBe('https://example.com/video')
    expect(screen.getByRole('link', { name: 'Guía' }).getAttribute('href')).toBe('/guia')
  })

  it('toggles the ChatGPT ad library between catalog and captures', () => {
    wrap(<AdminChatgptAdLibraryPage />)
    expect(screen.getByText('library-view')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Capturas' }))
    expect(screen.getByText('capture-view')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Captura v2' }))
    expect(screen.getByText('capture-view')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Chrome' }))
    expect(screen.getByText(/Captura Chrome/)).toBeTruthy()
  })
})

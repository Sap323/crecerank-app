import { expect } from '@playwright/test'
import path from 'node:path'
import fs from 'node:fs'
import { ensureRunId, getRunDir, recordScreenshot, screenshotFileName } from './gallery.js'
import { AUTH_PAGES } from './pages.js'

const TEST_EMAIL = process.env.E2E_EMAIL
const TEST_PASSWORD = process.env.E2E_PASSWORD

export function canRunAuthenticatedE2E() {
  if (process.env.CI || !TEST_EMAIL?.trim() || !TEST_PASSWORD) return false
  try {
    const target = new URL(process.env.E2E_BASE_URL)
    const host = target.hostname.toLowerCase().replace(/\.$/, '')
    return ['http:', 'https:'].includes(target.protocol)
      && !/(^|\.)crecerank\.com$/.test(host)
      && !['crecerank.onrender.com', 'crecerank-frontend.onrender.com'].includes(host)
  } catch {
    return false
  }
}

export { AUTH_PAGES }

export async function openLoginPage(page) {
  await page.goto('/')
  await expect(page.locator('#login-email')).toBeVisible()
  await expect(page.locator('#login-password')).toBeVisible()
}

export async function login(page) {
  if (!canRunAuthenticatedE2E()) {
    throw new Error('Authenticated E2E requires a local or staging URL and explicit test credentials outside CI.')
  }
  await page.addInitScript(() => {
    localStorage.setItem('crecerank_locale', 'es')
    localStorage.setItem('crece_onboarding_dashboard_v1', '1')
    localStorage.setItem('crece_onboarding_geo_playbook_v1', '1')
    localStorage.setItem('crece_zero_vis_dismissed_once_v1', '1')
  })

  await openLoginPage(page)
  await page.locator('#login-email').fill(TEST_EMAIL)
  await page.locator('#login-password').fill(TEST_PASSWORD)
  await page.getByRole('button', { name: 'Entrar', exact: true }).click()

  await Promise.race([
    page.waitForURL(
      (url) => ['/dashboard', '/setup'].includes(url.pathname),
      { timeout: 90_000 },
    ),
    page.getByRole('alert').waitFor({ state: 'visible', timeout: 90_000 }).then(async () => {
      const message = await page.getByRole('alert').textContent()
      throw new Error(`CreceRank login failed: ${message?.trim() || 'unknown error'}`)
    }),
  ])

  if (new URL(page.url()).pathname === '/setup') {
    throw new Error(
      'The Playwright account was sent to /setup. It needs a completed scan to test the dashboard.',
    )
  }

  await expect(page).toHaveURL(/\/dashboard(?:[/?#]|$)/)
}

export async function expectAppShell(page) {
  await expect
    .poll(async () => {
      const desktop = await page.locator('[data-onboarding="sidebar-desktop"]').isVisible()
      const mobile = await page.locator('[data-onboarding="mobile-nav-trigger"]').isVisible()
      return desktop || mobile
    })
    .toBe(true)
}

export async function awaitPageReady(page, heading) {
  const headingLocator = page.getByRole('heading', { name: heading })
  await expect(headingLocator.first()).toBeVisible({ timeout: 120_000 })
  const splash = page.locator('[aria-busy="true"]')
  if (await splash.count()) {
    await expect(splash).toHaveCount(0, { timeout: 120_000 })
  }
  await expectAppShell(page)
}

export async function attachPageScreenshot(page, testInfo, name, extra = {}) {
  const projectName = testInfo.project.name
  const fileName = screenshotFileName(projectName, name)
  const galleryPath = path.join(getRunDir(ensureRunId()), fileName)
  fs.mkdirSync(path.dirname(galleryPath), { recursive: true })
  try {
    await page.screenshot({
      path: galleryPath,
      fullPage: true,
      animations: 'disabled',
    })
    recordScreenshot(projectName, name, fileName, extra)
    await testInfo.attach(`${projectName}-${name}`, {
      path: galleryPath,
      contentType: 'image/png',
    })
  } catch (err) {
    recordScreenshot(projectName, name, fileName, {
      ok: false,
      error: extra.error || err.message,
    })
    throw err
  }
}

export async function captureAuthenticatedPages(page, testInfo) {
  const failures = []
  for (const appPage of AUTH_PAGES) {
    try {
      await page.goto(appPage.path, { waitUntil: 'domcontentloaded' })
      await awaitPageReady(page, appPage.heading)
      await attachPageScreenshot(page, testInfo, appPage.name, { ok: true })
    } catch (err) {
      failures.push(`${appPage.page}: ${err.message}`)
      await attachPageScreenshot(page, testInfo, appPage.name, {
        ok: false,
        error: err.message,
      }).catch(() => {})
    }
  }
  if (failures.length) {
    throw new Error(`Page capture failed:\n${failures.join('\n')}`)
  }
}

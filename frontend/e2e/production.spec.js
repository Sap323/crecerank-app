import { expect, test } from '@playwright/test'
import { attachPageScreenshot, captureAuthenticatedPages, login, openLoginPage } from './helpers.js'

test.describe('CreceRank production smoke tests', () => {
  test('login page renders the email sign-in form', async ({ page }, testInfo) => {
    try {
      await openLoginPage(page)

      await expect(
        page.getByRole('heading', { name: 'Aumenta la visibilidad IA de tu marca' }),
      ).toBeVisible()
      await expect(page.getByRole('heading', { name: 'Iniciar sesión' })).toBeVisible()
      await expect(page.getByRole('button', { name: 'Entrar', exact: true })).toBeEnabled()

      await attachPageScreenshot(page, testInfo, 'login-page', { ok: true })
    } catch (err) {
      await attachPageScreenshot(page, testInfo, 'login-page', {
        ok: false,
        error: err.message,
      }).catch(() => {})
      throw err
    }
  })

  test('authenticated pages load for the Playwright account', async ({ page }, testInfo) => {
    test.setTimeout(300_000)
    await login(page)
    await captureAuthenticatedPages(page, testInfo)
  })
})

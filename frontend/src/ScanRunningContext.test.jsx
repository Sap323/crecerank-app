// @vitest-environment jsdom
import React from 'react'
import { cleanup, render, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  getScanRunning: vi.fn(),
  getScanStatus: vi.fn(),
}))

vi.mock('./api.js', () => api)
vi.mock('posthog-js/react', () => ({ usePostHog: () => ({ capture: vi.fn() }) }))

import { ScanRunningProvider, useScanRunning } from './ScanRunningContext.jsx'

import { persistWatchingScanId } from './utils/scanCompleteCelebration.js'

function Probe() {
  const ctx = useScanRunning()
  return (
    <div>
      <span data-testid="running">{String(ctx.scanRunning)}</span>
      <span data-testid="recalc">{String(ctx.promptRecalcBusy)}</span>
      <span data-testid="peripheral">{String(ctx.showPeripheralScanUi)}</span>
      <button type="button" onClick={() => ctx.refreshScanRunning()}>
        refresh
      </button>
      <button type="button" onClick={() => ctx.notifyScanStarted('scan-9')}>
        start
      </button>
    </div>
  )
}

beforeEach(() => {
  api.getScanRunning.mockResolvedValue({
    scan_running: true,
    scan_running_id: 'scan-1',
    scan_running_brand_id: 'brand-1',
    scan_running_brand_url: 'https://crecerank.com',
    prompt_recalc_busy: false,
  })
  api.getScanStatus.mockResolvedValue({ status: 'running' })
})

afterEach(cleanup)

describe('ScanRunningProvider', () => {
  it('polls scan-running for an authenticated user', async () => {
    const view = render(
      <ScanRunningProvider user={{ id: 'user-1' }}>
        <Probe />
      </ScanRunningProvider>,
    )
    await waitFor(() => expect(view.getByTestId('running').textContent).toBe('true'))
    view.getByRole('button', { name: 'refresh' }).click()
    expect(api.getScanRunning).toHaveBeenCalled()
  })

  it('clears running state without a user', async () => {
    const view = render(
      <ScanRunningProvider user={null}>
        <Probe />
      </ScanRunningProvider>,
    )
    await waitFor(() => expect(view.getByTestId('running').textContent).toBe('false'))
  })

  it('watches a started scan until it completes and resumes from storage', async () => {
    api.getScanStatus.mockResolvedValueOnce({ status: 'running' }).mockResolvedValue({ status: 'completed' })
    persistWatchingScanId('scan-stored')
    const view = render(
      <ScanRunningProvider user={{ id: 'user-1', has_any_completed_scan: true }}>
        <Probe />
      </ScanRunningProvider>,
    )
    view.getByRole('button', { name: 'start' }).click()
    await waitFor(() => expect(api.getScanStatus).toHaveBeenCalled())
    document.dispatchEvent(new Event('visibilitychange'))
  })
})

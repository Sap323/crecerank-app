import { describe, expect, it } from 'vitest'
import { getWebMcpDeps, setWebMcpDeps } from './depsStore.js'

describe('webmcp deps store', () => {
  it('exposes default deps and merges updates', () => {
    const initial = getWebMcpDeps()
    expect(initial.getUser()).toBeNull()
    expect(initial.getLocation()).toEqual({ pathname: '/', search: '' })
    expect(initial.navigate()).toBeUndefined()
    expect(initial.hasCompletedScan()).toBe(false)
    setWebMcpDeps({ getUser: () => ({ id: 'u1' }), hasCompletedScan: () => true })
    expect(getWebMcpDeps().getUser()).toEqual({ id: 'u1' })
    expect(getWebMcpDeps().hasCompletedScan()).toBe(true)
  })
})

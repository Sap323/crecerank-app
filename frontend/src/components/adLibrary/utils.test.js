import { describe, expect, it } from 'vitest'
import {
  dateFilterEnd,
  dateFilterStart,
  fieldClass,
  formatDate,
  secondaryButtonClass,
  sortLibraryAds,
} from './utils.js'

describe('adLibrary utilities', () => {
  it('formats optional dates and times', () => {
    const value = '2026-08-19T14:30:00Z'
    expect(formatDate()).toBe('—')
    expect(formatDate(value)).toBe(new Date(value).toLocaleString(undefined, { dateStyle: 'medium' }))
    expect(formatDate(value, true)).toBe(new Date(value).toLocaleString(undefined, {
      dateStyle: 'medium',
      timeStyle: 'short',
    }))
  })

  it('builds inclusive UTC date boundaries', () => {
    expect(dateFilterStart('2026-08-19')).toBe('2026-08-19T00:00:00.000Z')
    expect(dateFilterEnd('2026-08-19')).toBe('2026-08-19T23:59:59.999Z')
    expect(dateFilterStart('')).toBe('')
    expect(dateFilterEnd(null)).toBe('')
  })

  it('exports reusable form control classes', () => {
    expect(fieldClass).toContain('rounded-lg')
    expect(fieldClass).toContain('dark:bg-zinc-900')
    expect(secondaryButtonClass).toContain('disabled:opacity-40')
  })

  it('sorts library ads from newest to oldest', () => {
    const ordered = sortLibraryAds([
      { id: 'old', title: 'Old', first_seen_at: '2026-01-01T00:00:00Z', last_seen_at: '2026-01-01T00:00:00Z' },
      { id: 'new', title: 'New', first_seen_at: '2026-08-31T18:00:00Z', last_seen_at: '2026-08-31T18:00:00Z' },
      { id: 'mid', title: 'Mid', first_seen_at: '2026-04-01T00:00:00Z', last_seen_at: '2026-04-01T00:00:00Z' },
    ])
    expect(ordered.map((ad) => ad.id)).toEqual(['new', 'mid', 'old'])
  })

  it('breaks last-seen ties with first_seen so the newest entry stays first', () => {
    const tied = '2026-08-31T18:04:00Z'
    const ordered = sortLibraryAds([
      { id: 'check24', first_seen_at: '2026-08-31T10:00:00Z', last_seen_at: tied },
      { id: 'octopods', first_seen_at: '2026-08-31T18:00:00Z', last_seen_at: tied },
    ])
    expect(ordered.map((ad) => ad.id)).toEqual(['octopods', 'check24'])
  })
})

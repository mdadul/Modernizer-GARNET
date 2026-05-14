import { describe, expect, it } from 'vitest'

import { normalizeDashboardTab } from './dashboard-url'

describe('normalizeDashboardTab', () => {
  it('returns overview for null, empty, or unknown values', () => {
    expect(normalizeDashboardTab(null)).toBe('overview')
    expect(normalizeDashboardTab('')).toBe('overview')
    expect(normalizeDashboardTab('settings')).toBe('overview')
  })

  it('preserves allowlisted tabs', () => {
    expect(normalizeDashboardTab('overview')).toBe('overview')
    expect(normalizeDashboardTab('patterns')).toBe('patterns')
    expect(normalizeDashboardTab('agent')).toBe('agent')
    expect(normalizeDashboardTab('analysis')).toBe('analysis')
    expect(normalizeDashboardTab('board')).toBe('board')
  })
})

import { act, renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { clampSlideIndex, useSlideIndex } from './useSlideIndex'

describe('clampSlideIndex', () => {
  it('clamps below zero to zero', () => {
    expect(clampSlideIndex(-5, 7)).toBe(0)
  })

  it('clamps at or above total to last index', () => {
    expect(clampSlideIndex(99, 7)).toBe(6)
  })

  it('returns zero when total is zero', () => {
    expect(clampSlideIndex(3, 0)).toBe(0)
  })

  it('preserves in-range values', () => {
    expect(clampSlideIndex(3, 7)).toBe(3)
  })
})

describe('useSlideIndex', () => {
  it('starts at initial index when in range', () => {
    const { result } = renderHook(() => useSlideIndex(5, 2))
    expect(result.current.index).toBe(2)
  })

  it('clamps initial index', () => {
    const { result } = renderHook(() => useSlideIndex(3, 99))
    expect(result.current.index).toBe(2)
  })

  it('advances and goes back', () => {
    const { result } = renderHook(() => useSlideIndex(4, 0))
    act(() => {
      result.current.next()
    })
    expect(result.current.index).toBe(1)
    act(() => {
      result.current.prev()
    })
    expect(result.current.index).toBe(0)
  })

  it('first and last', () => {
    const { result } = renderHook(() => useSlideIndex(5, 2))
    act(() => {
      result.current.first()
    })
    expect(result.current.index).toBe(0)
    act(() => {
      result.current.last()
    })
    expect(result.current.index).toBe(4)
  })
})

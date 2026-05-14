import { useCallback, useState } from 'react'

export function clampSlideIndex(index: number, total: number): number {
  if (total <= 0) return 0
  return Math.max(0, Math.min(total - 1, index))
}

export function useSlideIndex(total: number, initialIndex = 0) {
  const [index, setIndexState] = useState(() => clampSlideIndex(initialIndex, total))
  const clamped = clampSlideIndex(index, total)
  if (index !== clamped) {
    setIndexState(clamped)
  }

  const setIndex = useCallback(
    (next: number) => {
      setIndexState(clampSlideIndex(next, total))
    },
    [total],
  )

  const next = useCallback(() => {
    setIndexState((i) => clampSlideIndex(i + 1, total))
  }, [total])

  const prev = useCallback(() => {
    setIndexState((i) => clampSlideIndex(i - 1, total))
  }, [total])

  const first = useCallback(() => {
    setIndexState(0)
  }, [])

  const last = useCallback(() => {
    setIndexState(clampSlideIndex(total - 1, total))
  }, [total])

  return {
    index,
    setIndex,
    next,
    prev,
    first,
    last,
    total,
    isFirst: index <= 0,
    isLast: index >= total - 1,
  }
}

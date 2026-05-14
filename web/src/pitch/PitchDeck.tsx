import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useCallback, useEffect, useRef } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { pitchSlideTitle } from '@/pitch/pitchSlideTitles'
import { PitchSlideView } from '@/pitch/pitchSlides'
import { PITCH_SLIDE_COUNT, PITCH_SLIDE_IDS } from '@/pitch/pitch-tokens'
import { usePrefersReducedMotion } from '@/pitch/usePrefersReducedMotion'
import { clampSlideIndex } from '@/pitch/useSlideIndex'

import './pitch-theme.css'

function readSlideIndex(params: URLSearchParams): number {
  const v = params.get('slide')
  if (v == null || v === '') return 0
  const n = Number.parseInt(v, 10)
  return clampSlideIndex(Number.isNaN(n) ? 0 : n, PITCH_SLIDE_COUNT)
}

export function PitchDeck() {
  const [searchParams, setSearchParams] = useSearchParams()
  const index = readSlideIndex(searchParams)
  const reducedMotion = usePrefersReducedMotion()
  const slideRefs = useRef<(HTMLElement | null)[]>([])
  const liveRef = useRef<HTMLDivElement | null>(null)
  const skipAnnounceRef = useRef(true)

  const setIndex = useCallback(
    (n: number) => {
      const clamped = clampSlideIndex(n, PITCH_SLIDE_COUNT)
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          next.set('slide', String(clamped))
          return next
        },
        { replace: true },
      )
    },
    [setSearchParams],
  )

  const next = useCallback(() => setIndex(index + 1), [index, setIndex])
  const prev = useCallback(() => setIndex(index - 1), [index, setIndex])
  const first = useCallback(() => setIndex(0), [setIndex])
  const last = useCallback(() => setIndex(PITCH_SLIDE_COUNT - 1), [setIndex])

  useEffect(() => {
    const el = slideRefs.current[index]
    if (!el) return
    el.scrollIntoView({
      behavior: reducedMotion ? 'auto' : 'smooth',
      block: 'start',
    })
  }, [index, reducedMotion])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown' || e.key === 'PageDown' || e.key === ' ') {
        e.preventDefault()
        next()
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp' || e.key === 'PageUp') {
        e.preventDefault()
        prev()
      } else if (e.key === 'Home') {
        e.preventDefault()
        first()
      } else if (e.key === 'End') {
        e.preventDefault()
        last()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [next, prev, first, last])

  useEffect(() => {
    if (skipAnnounceRef.current) {
      skipAnnounceRef.current = false
      return
    }
    const el = liveRef.current
    if (!el) return
    const title = pitchSlideTitle(index)
    el.textContent = `Slide ${index + 1} of ${PITCH_SLIDE_COUNT}: ${title}`
  }, [index])

  useEffect(() => {
    const section = slideRefs.current[index]
    if (!section) return
    section.focus({ preventScroll: true })
  }, [index])

  return (
    <div data-pitch-root className="flex min-h-dvh flex-col">
      <a
        data-testid="pitch-skip-link"
        href="#pitch-main"
        className="sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:block focus:rounded-md focus:bg-white focus:px-3 focus:py-2 focus:shadow-lg focus:outline-none focus:ring-2 focus:ring-[var(--pitch-primary-light)]"
        style={{ color: 'var(--pitch-primary-main)' }}
      >
        Skip to slides
      </a>

      <header
        className="flex shrink-0 items-center justify-between gap-3 border-b px-4 py-3 sm:px-6"
        style={{ borderColor: 'var(--pitch-grey-300)', backgroundColor: '#fff' }}
      >
        <Link to="/dashboard" className="pitch-btn-ghost min-h-0 px-3 py-2 text-sm">
          Dashboard →
        </Link>
        <p className="hidden text-sm font-medium sm:block" style={{ color: 'var(--pitch-text-secondary)' }}>
          Use arrows, Space, Home, End — or scroll
        </p>
        <span className="text-xs font-semibold tabular-nums" style={{ color: 'var(--pitch-icon)' }}>
          {index + 1} / {PITCH_SLIDE_COUNT}
        </span>
      </header>

      <div
        ref={liveRef}
        className="sr-only"
        aria-live="polite"
        aria-atomic="true"
      />

      <div
        id="pitch-main"
        tabIndex={-1}
        className="relative flex min-h-0 flex-1 flex-col overflow-y-auto scroll-smooth motion-reduce:scroll-auto"
        style={{
          scrollSnapType: reducedMotion ? 'none' : 'y mandatory',
          WebkitOverflowScrolling: 'touch',
        }}
      >
        {PITCH_SLIDE_IDS.map((slideId, i) => (
          <section
            key={slideId}
            id={`pitch-slide-${slideId}`}
            ref={(el) => {
              slideRefs.current[i] = el
            }}
            tabIndex={-1}
            className="flex min-h-dvh snap-start snap-always flex-col justify-center px-4 py-10 sm:px-10"
            style={{
              scrollSnapStop: 'always',
              borderBottom: i < PITCH_SLIDE_COUNT - 1 ? `1px solid var(--pitch-grey-200)` : undefined,
            }}
            aria-roledescription="slide"
            aria-label={`${i + 1} of ${PITCH_SLIDE_COUNT}: ${pitchSlideTitle(i)}`}
          >
            <PitchSlideView index={i} />
          </section>
        ))}
      </div>

      <nav
        className="flex shrink-0 items-center justify-center gap-3 border-t px-4 py-4 sm:gap-6"
        style={{ borderColor: 'var(--pitch-grey-300)', backgroundColor: '#fff' }}
        aria-label="Slide navigation"
      >
        <button type="button" className="pitch-btn-ghost min-w-[44px] px-3" onClick={prev} disabled={index <= 0} aria-label="Previous slide">
          <ChevronLeft className="h-5 w-5" aria-hidden />
        </button>
        <div className="flex max-w-[50vw] flex-wrap justify-center gap-2 sm:max-w-none">
          {PITCH_SLIDE_IDS.map((id, i) => (
            <button
              key={id}
              type="button"
              className="flex h-11 w-11 items-center justify-center rounded-full border-0 bg-transparent focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--pitch-primary-light)] focus-visible:ring-offset-2"
              aria-label={`Go to slide ${i + 1}`}
              aria-current={i === index}
              onClick={() => setIndex(i)}
            >
              <span
                className="block h-2.5 w-2.5 rounded-full transition-transform motion-reduce:transition-none"
                style={{
                  backgroundColor:
                    i === index ? 'var(--pitch-primary-main)' : 'var(--pitch-grey-300)',
                  transform: i === index ? 'scale(1.2)' : 'scale(1)',
                }}
              />
            </button>
          ))}
        </div>
        <button
          type="button"
          className="pitch-btn-ghost min-w-[44px] px-3"
          onClick={next}
          disabled={index >= PITCH_SLIDE_COUNT - 1}
          aria-label="Next slide"
        >
          <ChevronRight className="h-5 w-5" aria-hidden />
        </button>
      </nav>
    </div>
  )
}

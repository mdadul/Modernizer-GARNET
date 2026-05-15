/**
 * Pitch deck constants and token documentation.
 *
 * Visual colors are defined in CSS on `[data-pitch-root]` — see `pitch-theme.css`.
 * Named CSS variables (all under the pitch root):
 * - Primary: --pitch-primary-{lighter,light,main,dark,darker}
 * - Secondary: --pitch-secondary-{lighter,light,main,dark,darker}
 * - Semantic: --pitch-{error,warning,info,success}-{lighter,light,main,dark,darker}
 * - Text: --pitch-text-{primary,secondary,disabled}
 * - Chrome: --pitch-canvas, --pitch-icon
 * - Grey: --pitch-grey-{50,100,...,900}
 */

/** Stable slide ids for URL sync and tests */
export const PITCH_SLIDE_IDS = [
  'intro',
  'team',
  'how_it_works',
  'problem',
  'solution',
  'architecture',
  'roi',
  'cta',
] as const

export type PitchSlideId = (typeof PITCH_SLIDE_IDS)[number]

export const PITCH_SLIDE_COUNT = PITCH_SLIDE_IDS.length

/** First slide visible title (for smoke tests) */
export const PITCH_FIRST_SLIDE_TITLE = 'Legacy Modernizer'

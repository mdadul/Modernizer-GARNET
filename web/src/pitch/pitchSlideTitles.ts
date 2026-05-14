import { PITCH_FIRST_SLIDE_TITLE, PITCH_SLIDE_IDS } from '@/pitch/pitch-tokens'
import { clampSlideIndex } from '@/pitch/useSlideIndex'

export function pitchSlideTitle(index: number): string {
  const id = PITCH_SLIDE_IDS[clampSlideIndex(index, PITCH_SLIDE_IDS.length)] ?? 'intro'
  const titles: Record<(typeof PITCH_SLIDE_IDS)[number], string> = {
    intro: PITCH_FIRST_SLIDE_TITLE,
    team: 'Team',
    problem: 'Problem',
    solution: 'Solution',
    architecture: 'Architecture',
    roi: 'Why this / ROI',
    cta: 'Try the dashboard',
  }
  return titles[id] ?? 'Legacy Modernizer'
}

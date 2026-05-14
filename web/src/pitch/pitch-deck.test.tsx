import { cleanup, render, screen, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, describe, expect, it } from 'vitest'

import { PitchDeck } from './PitchDeck'
import { PITCH_FIRST_SLIDE_TITLE } from './pitch-tokens'

afterEach(() => {
  cleanup()
})

function renderPitch(path = '/pitch') {
  const router = createMemoryRouter([{ path: '/pitch', element: <PitchDeck /> }], {
    initialEntries: [path],
  })
  return render(<RouterProvider router={router} />)
}

describe('PitchDeck route', () => {
  it('renders the first slide title', () => {
    renderPitch('/pitch')
    expect(screen.getByRole('heading', { name: PITCH_FIRST_SLIDE_TITLE })).toBeInTheDocument()
  })

  it('exposes skip link and slide sections', () => {
    renderPitch('/pitch')
    expect(screen.getByTestId('pitch-skip-link')).toHaveAttribute('href', '#pitch-main')
    expect(screen.getAllByRole('region').length).toBeGreaterThanOrEqual(1)
  })

  it('respects slide query param', () => {
    renderPitch('/pitch?slide=2')
    const problem = document.getElementById('pitch-slide-problem')
    expect(problem).toBeTruthy()
    expect(within(problem as HTMLElement).getByRole('heading', { name: 'Problem' })).toBeInTheDocument()
    expect(screen.getByText(/3\s*\/\s*7/)).toBeInTheDocument()
  })
})

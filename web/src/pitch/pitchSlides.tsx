import { Link } from 'react-router-dom'

import { ArchDiagram } from '@/pitch/arch/ArchDiagram'
import { PITCH_FIRST_SLIDE_TITLE, PITCH_SLIDE_IDS } from '@/pitch/pitch-tokens'

export function PitchSlideView({ index }: { index: number }) {
  const id = PITCH_SLIDE_IDS[index] ?? PITCH_SLIDE_IDS[0]

  switch (id) {
    case 'intro':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-6">
          <p
            className="text-sm font-semibold uppercase tracking-widest"
            style={{ color: 'var(--pitch-secondary-main)' }}
          >
            Hackathon deck
          </p>
          <h1 className="text-4xl font-extrabold tracking-tight sm:text-5xl" style={{ color: 'var(--pitch-primary-darker)' }}>
            {PITCH_FIRST_SLIDE_TITLE}
          </h1>
          <p className="max-w-2xl text-lg leading-relaxed sm:text-xl" style={{ color: 'var(--pitch-text-secondary)' }}>
            Profile-driven modernization for <strong style={{ color: 'var(--pitch-text-primary)' }}>many repositories</strong>
            : YAML profiles, backlog, discovery, and a LangGraph worker that opens human-reviewed PRs—plus a web dashboard
            for operators.
          </p>
          <ul className="pitch-surface-card max-w-2xl list-disc space-y-2 px-6 py-4 text-base" style={{ color: 'var(--pitch-text-primary)' }}>
            <li>Multi-repo registry and per-repo pattern docs</li>
            <li>Monthly discovery with caps; one task per worker run by default</li>
            <li>Optional Bedrock for governance and discovery refinement</li>
          </ul>
        </div>
      )
    case 'team':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-6">
          <h2 className="text-3xl font-bold sm:text-4xl" style={{ color: 'var(--pitch-primary-darker)' }}>
            Team
          </h2>
          <p className="text-lg" style={{ color: 'var(--pitch-text-secondary)' }}>
            Who ships the pilot—and who reviews agent PRs on the monolith.
          </p>
          <div className="grid gap-4 sm:grid-cols-2">
            {['Engineering lead', 'Platform / SRE', 'Monolith owner', 'Security (LLM policy)'].map((role) => (
              <div key={role} className="pitch-surface-card flex flex-col gap-2 p-5">
                <div
                  className="flex h-14 w-14 items-center justify-center rounded-full text-lg font-bold text-white"
                  style={{ backgroundColor: 'var(--pitch-primary-main)' }}
                >
                  ?
                </div>
                <p className="font-semibold" style={{ color: 'var(--pitch-text-primary)' }}>
                  Name TBD
                </p>
                <p className="text-sm" style={{ color: 'var(--pitch-text-secondary)' }}>
                  {role}
                </p>
              </div>
            ))}
          </div>
        </div>
      )
    case 'problem':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-6">
          <h2 className="text-3xl font-bold sm:text-4xl" style={{ color: 'var(--pitch-primary-darker)' }}>
            Problem
          </h2>
          <div
            className="rounded-xl border-l-4 p-5 sm:p-6"
            style={{
              backgroundColor: 'var(--pitch-warning-lighter)',
              borderLeftColor: 'var(--pitch-warning-main)',
              color: 'var(--pitch-text-primary)',
            }}
          >
            <p className="text-lg leading-relaxed">
              Large legacy stacks accumulate unsafe patterns, inconsistent layering, and review debt. Manual refactors do
              not scale; <strong>big-bang rewrites</strong> are risky and expensive to validate.
            </p>
          </div>
          <ul className="grid gap-3 sm:grid-cols-2">
            {[
              'Findings scattered across services; no shared backlog of modernization work',
              'Blast radius and critical-path hotspots hard to gate before code changes',
              'Operators need a steady intake model—not “fix everything this sprint”',
            ].map((t) => (
              <li key={t} className="pitch-surface-card p-4 text-sm leading-relaxed" style={{ color: 'var(--pitch-text-primary)' }}>
                {t}
              </li>
            ))}
          </ul>
        </div>
      )
    case 'solution':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-6">
          <h2 className="text-3xl font-bold sm:text-4xl" style={{ color: 'var(--pitch-primary-darker)' }}>
            Solution
          </h2>
          <p className="text-lg leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
            <strong style={{ color: 'var(--pitch-primary-main)' }}>Legacy Modernizer</strong> turns profiles + regex discovery
            into a <strong>prioritized backlog</strong>, then runs a <strong>worker pipeline</strong> (Analyst → Architect →
            Engineer) with impact gates, validation recipes, and GitHub PRs—defaulting to one task per invocation for
            predictable review load.
          </p>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="pitch-surface-card p-5">
              <h3 className="mb-2 font-semibold" style={{ color: 'var(--pitch-primary-dark)' }}>
                Operator surface
              </h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
                Web dashboard: add repo (GitHub URL or manual paths), edit guidance, run live analysis SSE, Kanban backlog
                board with task detail + worker run history.
              </p>
            </div>
            <div className="pitch-surface-card p-5">
              <h3 className="mb-2 font-semibold" style={{ color: 'var(--pitch-secondary-dark)' }}>
                Automation core
              </h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
                CLI for discover, worker, governance, registry; JSON backlog + <code className="text-xs">worker_runs.jsonl</code>{' '}
                audit trail; optional Bedrock for LLM-assisted steps.
              </p>
            </div>
          </div>
        </div>
      )
    case 'architecture':
      return (
        <div className="pitch-slide-inner flex w-full max-w-5xl flex-col gap-6">
          <h2 className="text-3xl font-bold sm:text-4xl" style={{ color: 'var(--pitch-primary-darker)' }}>
            Architecture
          </h2>
          <p className="max-w-3xl text-lg" style={{ color: 'var(--pitch-text-secondary)' }}>
            FastAPI serves the dashboard API; LangGraph runs discovery and the worker; artifacts stay on disk under
            operator-controlled paths (<code className="text-sm">MODERNIZER_WEB_ROOT</code> when enforced).
          </p>
          <ArchDiagram />
          <ul className="grid gap-2 text-sm sm:grid-cols-2" style={{ color: 'var(--pitch-text-secondary)' }}>
            <li className="pitch-surface-card px-3 py-2">F1 Discover → backlog merge with stable task ids</li>
            <li className="pitch-surface-card px-3 py-2">F2 Worker → PR + validation + run log append</li>
            <li className="pitch-surface-card px-3 py-2">F3–F8 Impact, failure modes, refactor JSON, GitHub, policies</li>
            <li className="pitch-surface-card px-3 py-2">Web: repos, analyze jobs SSE, backlog board + task detail</li>
          </ul>
        </div>
      )
    case 'roi':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-6">
          <h2 className="text-3xl font-bold sm:text-4xl" style={{ color: 'var(--pitch-primary-darker)' }}>
            Why this / ROI
          </h2>
          <p className="text-lg" style={{ color: 'var(--pitch-text-secondary)' }}>
            Placeholder metrics—replace with pilot measurements (time-to-first-mergeable PR, % tasks blocked at gate,
            operator hours per task).
          </p>
          <div className="grid gap-4 sm:grid-cols-3">
            <div
              className="rounded-xl p-5 text-center"
              style={{ backgroundColor: 'var(--pitch-success-lighter)', color: 'var(--pitch-success-darker)' }}
            >
              <p className="text-3xl font-black">—</p>
              <p className="mt-2 text-xs font-semibold uppercase tracking-wide">Time to first PR</p>
            </div>
            <div
              className="rounded-xl p-5 text-center"
              style={{ backgroundColor: 'var(--pitch-info-lighter)', color: 'var(--pitch-info-darker)' }}
            >
              <p className="text-3xl font-black">—</p>
              <p className="mt-2 text-xs font-semibold uppercase tracking-wide">Tasks gated / validated</p>
            </div>
            <div
              className="rounded-xl p-5 text-center"
              style={{ backgroundColor: 'var(--pitch-secondary-lighter)', color: 'var(--pitch-secondary-darker)' }}
            >
              <p className="text-3xl font-black">—</p>
              <p className="mt-2 text-xs font-semibold uppercase tracking-wide">Review cycle reduction</p>
            </div>
          </div>
          <p className="text-sm italic" style={{ color: 'var(--pitch-icon)' }}>
            Instrument real backlog + CI timestamps; avoid fictional hard numbers in judging decks.
          </p>
        </div>
      )
    case 'cta':
      return (
        <div className="pitch-slide-inner flex max-w-3xl flex-col items-start gap-8">
          <h2 className="text-3xl font-bold sm:text-4xl" style={{ color: 'var(--pitch-primary-darker)' }}>
            Try the dashboard
          </h2>
          <p className="text-lg leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
            Run <code className="rounded bg-white px-1.5 py-0.5 text-sm shadow-sm">modernize-web</code>, then{' '}
            <code className="rounded bg-white px-1.5 py-0.5 text-sm shadow-sm">npm run dev</code> in{' '}
            <code className="rounded bg-white px-1.5 py-0.5 text-sm shadow-sm">web/</code>. OpenAPI lives at{' '}
            <span className="font-mono text-sm">/docs</span> on the API host.
          </p>
          <div className="flex flex-wrap gap-3">
            <Link to="/" className="pitch-btn-primary">
              Open dashboard
            </Link>
          </div>
        </div>
      )
    default:
      return null
  }
}

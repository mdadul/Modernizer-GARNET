import { Link } from 'react-router-dom'

import { ArchDiagram } from '@/pitch/arch/ArchDiagram'
import { PITCH_FIRST_SLIDE_TITLE, PITCH_SLIDE_IDS } from '@/pitch/pitch-tokens'

// ── Shared atoms ─────────────────────────────────────────────────────────────

function Chip({ children }: { children: React.ReactNode }) {
  return (
    <span
      className="inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold"
      style={{ backgroundColor: 'var(--pitch-primary-lighter)', color: 'var(--pitch-primary-darker)' }}
    >
      {children}
    </span>
  )
}

function StatBox({
  value,
  label,
  sub,
  colorVar,
  bgVar,
}: {
  value: string
  label: string
  sub?: string
  colorVar: string
  bgVar: string
}) {
  return (
    <div
      className="flex flex-col items-center gap-1 rounded-xl p-5 text-center"
      style={{ backgroundColor: `var(${bgVar})`, color: `var(${colorVar})` }}
    >
      <p className="text-4xl font-black leading-none">{value}</p>
      <p className="mt-1 text-[11px] font-bold uppercase tracking-widest opacity-80">{label}</p>
      {sub && <p className="text-[10px] opacity-60">{sub}</p>}
    </div>
  )
}

function PipelineRow() {
  const stages = [
    { label: 'Discover', sub: 'ripgrep scan' },
    { label: 'Plan', sub: 'scope map' },
    { label: 'Analyze', sub: 'risk gate' },
    { label: 'Architect', sub: 'file plan' },
    { label: 'Engineer', sub: 'code write' },
    { label: 'PR', sub: 'human review' },
  ]
  return (
    <div className="flex flex-wrap items-center gap-1 sm:flex-nowrap">
      {stages.map((s, i) => (
        <div key={s.label} className="flex items-center gap-1">
          <div
            className="flex flex-col items-center rounded-lg px-2.5 py-2 text-center"
            style={{ backgroundColor: 'var(--pitch-primary-lighter)' }}
          >
            <span className="text-[11px] font-bold" style={{ color: 'var(--pitch-primary-darker)' }}>
              {s.label}
            </span>
            <span className="text-[9px]" style={{ color: 'var(--pitch-primary-dark)' }}>
              {s.sub}
            </span>
          </div>
          {i < stages.length - 1 && (
            <span className="text-xs" style={{ color: 'var(--pitch-grey-400)' }}>
              →
            </span>
          )}
        </div>
      ))}
    </div>
  )
}

// ── Slides ────────────────────────────────────────────────────────────────────

export function PitchSlideView({ index }: { index: number }) {
  const id = PITCH_SLIDE_IDS[index] ?? PITCH_SLIDE_IDS[0]

  switch (id) {
    // ── 1. INTRO ──────────────────────────────────────────────────────────────
    case 'intro':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-7">
          <div className="flex flex-wrap items-center gap-2">
            <Chip>Hackathon 2025</Chip>
            <Chip>Field Nation AI</Chip>
          </div>

          <h1
            className="text-4xl font-extrabold leading-tight tracking-tight sm:text-5xl"
            style={{ color: 'var(--pitch-primary-darker)' }}
          >
            {PITCH_FIRST_SLIDE_TITLE}
          </h1>

          <p
            className="max-w-2xl text-xl leading-relaxed"
            style={{ color: 'var(--pitch-text-secondary)' }}
          >
            AI agents that turn a legacy codebase into a{' '}
            <strong style={{ color: 'var(--pitch-text-primary)' }}>
              steady stream of human-reviewed PRs
            </strong>
            — profile-driven, multi-language, and never auto-merging.
          </p>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              { v: 'Claude 3.7', l: 'LLM backbone' },
              { v: '5-stage', l: 'AI pipeline' },
              { v: 'Multi-lang', l: 'PHP·Py·JS·TS' },
              { v: '0 auto-merge', l: 'human gate' },
            ].map((s) => (
              <div
                key={s.v}
                className="pitch-surface-card flex flex-col items-center gap-1 py-4 text-center"
              >
                <span
                  className="text-xl font-black"
                  style={{ color: 'var(--pitch-primary-main)' }}
                >
                  {s.v}
                </span>
                <span
                  className="text-[10px] font-semibold uppercase tracking-wider"
                  style={{ color: 'var(--pitch-text-secondary)' }}
                >
                  {s.l}
                </span>
              </div>
            ))}
          </div>

          <div className="pitch-surface-card px-5 py-4">
            <p className="text-sm font-semibold" style={{ color: 'var(--pitch-text-primary)' }}>
              The pipeline
            </p>
            <div className="mt-2.5">
              <PipelineRow />
            </div>
          </div>
        </div>
      )

    // ── 2. HOW IT WORKS (repurposed "team" slot) ──────────────────────────────
    case 'team':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-6">
          <h2
            className="text-3xl font-bold sm:text-4xl"
            style={{ color: 'var(--pitch-primary-darker)' }}
          >
            How it works
          </h2>
          <p className="text-lg" style={{ color: 'var(--pitch-text-secondary)' }}>
            Four components work together — each keeping humans in control.
          </p>

          <div className="grid gap-4 sm:grid-cols-2">
            {[
              {
                step: '1',
                title: 'Profile + Discovery',
                body: 'A YAML profile describes legacy patterns (regex rules + AI guidance) and targets per repo. A ripgrep scan + LLM refinement turn every match into a deduped, prioritized backlog task.',
                color: 'var(--pitch-primary-main)',
                bg: 'var(--pitch-primary-lighter)',
              },
              {
                step: '2',
                title: 'AI Worker Pipeline',
                body: 'The LangGraph worker picks the highest-priority task and runs it through Planner → Analyst (impact gate) → Architect (file plan) → Engineer (code, linter feedback loop). Each stage uses real tool calls: read_file, search_code, find_imports.',
                color: 'var(--pitch-secondary-main)',
                bg: 'var(--pitch-secondary-lighter)',
              },
              {
                step: '3',
                title: 'Pull Request',
                body: 'The Engineer\'s changes are committed to a feature branch and a PR is opened against the configured base branch. The title, body, and review checklist are generated by the Architect stage.',
                color: 'var(--pitch-success-dark)',
                bg: 'var(--pitch-success-lighter)',
              },
              {
                step: '4',
                title: 'Operator Dashboard',
                body: 'A React web dashboard shows a Kanban board (Todo → In Progress → Review → Done), live analysis SSE stream, per-repo pattern editor, and full worker run history — so operators track throughput without reading logs.',
                color: 'var(--pitch-info-dark)',
                bg: 'var(--pitch-info-lighter)',
              },
            ].map((c) => (
              <div key={c.step} className="pitch-surface-card flex flex-col gap-3 p-5">
                <div className="flex items-center gap-2.5">
                  <span
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-bold text-white"
                    style={{ backgroundColor: c.color }}
                  >
                    {c.step}
                  </span>
                  <p className="font-bold" style={{ color: 'var(--pitch-text-primary)' }}>
                    {c.title}
                  </p>
                </div>
                <p className="text-sm leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
                  {c.body}
                </p>
              </div>
            ))}
          </div>
        </div>
      )

    // ── 3. PROBLEM ────────────────────────────────────────────────────────────
    case 'problem':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-6">
          <h2
            className="text-3xl font-bold sm:text-4xl"
            style={{ color: 'var(--pitch-primary-darker)' }}
          >
            Problem
          </h2>

          <div
            className="rounded-xl border-l-4 p-5"
            style={{
              backgroundColor: 'var(--pitch-warning-lighter)',
              borderLeftColor: 'var(--pitch-warning-dark)',
              color: 'var(--pitch-text-primary)',
            }}
          >
            <p className="text-lg font-semibold leading-relaxed">
              A large monolith can have{' '}
              <strong style={{ color: 'var(--pitch-warning-darker)' }}>
                hundreds of unsafe patterns
              </strong>{' '}
              — SQL injection risks, deprecated APIs, bare exception handlers, blocking calls in hot
              paths. Nobody has time to fix them systematically while shipping features.
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            {[
              {
                icon: '🔍',
                title: 'Discovery is manual',
                body: 'Grep, code review notes, and tribal knowledge. No single backlog. Engineers re-discover the same issues across sprints.',
              },
              {
                icon: '💥',
                title: 'Blast radius is unknown',
                body: 'Touching legacy code without understanding call chains causes regressions. Teams build fear of the codebase instead of confidence.',
              },
              {
                icon: '🐢',
                title: 'Big-bang rewrites fail',
                body: 'Rewrite projects stall at 60-70% complete. Features keep arriving; the rewrite branch diverges until it\'s abandoned.',
              },
            ].map((p) => (
              <div
                key={p.title}
                className="pitch-surface-card flex flex-col gap-2 p-4"
              >
                <span className="text-2xl">{p.icon}</span>
                <p
                  className="font-semibold"
                  style={{ color: 'var(--pitch-text-primary)' }}
                >
                  {p.title}
                </p>
                <p
                  className="text-sm leading-relaxed"
                  style={{ color: 'var(--pitch-text-secondary)' }}
                >
                  {p.body}
                </p>
              </div>
            ))}
          </div>

          <div
            className="rounded-xl p-4 text-sm"
            style={{
              backgroundColor: 'var(--pitch-grey-100)',
              color: 'var(--pitch-text-secondary)',
            }}
          >
            <strong style={{ color: 'var(--pitch-text-primary)' }}>The gap:</strong> there's no
            tool that continuously discovers, prioritizes, and safely implements legacy fixes at the
            speed of code review — without blocking feature work.
          </div>
        </div>
      )

    // ── 4. SOLUTION ───────────────────────────────────────────────────────────
    case 'solution':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-6">
          <h2
            className="text-3xl font-bold sm:text-4xl"
            style={{ color: 'var(--pitch-primary-darker)' }}
          >
            The solution
          </h2>

          <p className="text-lg leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
            <strong style={{ color: 'var(--pitch-primary-main)' }}>Legacy Modernizer</strong> is a
            profile-driven AI system that converts codebases into a managed, self-updating backlog
            of ready-to-merge PRs — one task per run, always human-reviewed.
          </p>

          <div className="grid gap-4 md:grid-cols-2">
            <div className="pitch-surface-card flex flex-col gap-3 p-5">
              <p
                className="text-xs font-bold uppercase tracking-widest"
                style={{ color: 'var(--pitch-primary-main)' }}
              >
                AI capabilities
              </p>
              <ul className="space-y-2 text-sm" style={{ color: 'var(--pitch-text-secondary)' }}>
                {[
                  'Claude 3.7 Sonnet on AWS Bedrock with extended thinking',
                  'Real agent tool use — read_file, search_code, find_imports, run_linter',
                  'Planner surveys full scope before Analyst decides go/no-go',
                  'Engineer gets linter feedback between multi-round iterations',
                  'Impact gate blocks low-value or high-risk tasks before code write',
                ].map((li) => (
                  <li key={li} className="flex gap-2">
                    <span style={{ color: 'var(--pitch-primary-main)' }}>✓</span>
                    {li}
                  </li>
                ))}
              </ul>
            </div>

            <div className="pitch-surface-card flex flex-col gap-3 p-5">
              <p
                className="text-xs font-bold uppercase tracking-widest"
                style={{ color: 'var(--pitch-secondary-main)' }}
              >
                Operator control
              </p>
              <ul className="space-y-2 text-sm" style={{ color: 'var(--pitch-text-secondary)' }}>
                {[
                  'YAML profile: regex rules + free-form AI guidance per repo',
                  'Auto-detects language: PHP, Python, JS/TS, Java, or manual override',
                  'Kanban dashboard: Todo → In Progress → Review → Done',
                  'Per-task findings, metadata, and full worker run history',
                  'Configurable caps: max tool calls, engineer rounds, monthly discovery limit',
                ].map((li) => (
                  <li key={li} className="flex gap-2">
                    <span style={{ color: 'var(--pitch-secondary-main)' }}>✓</span>
                    {li}
                  </li>
                ))}
              </ul>
            </div>

            <div className="pitch-surface-card col-span-full flex flex-col gap-2 p-5">
              <p
                className="text-xs font-bold uppercase tracking-widest"
                style={{ color: 'var(--pitch-text-secondary)' }}
              >
                AI pipeline — one task per invocation
              </p>
              <div className="mt-1">
                <PipelineRow />
              </div>
              <p className="mt-1 text-xs" style={{ color: 'var(--pitch-icon)' }}>
                Each stage uses extended thinking + tool use. The Analyst can veto (no-go) before
                any code is written. Engineer changes are validated by the Architect's test strategy.
              </p>
            </div>
          </div>
        </div>
      )

    // ── 5. ARCHITECTURE ───────────────────────────────────────────────────────
    case 'architecture':
      return (
        <div className="pitch-slide-inner flex w-full max-w-5xl flex-col gap-5">
          <h2
            className="text-3xl font-bold sm:text-4xl"
            style={{ color: 'var(--pitch-primary-darker)' }}
          >
            Architecture
          </h2>
          <p className="max-w-3xl text-lg" style={{ color: 'var(--pitch-text-secondary)' }}>
            FastAPI serves the dashboard API; LangGraph orchestrates discovery and the worker;
            all artifacts — backlog, run logs, profiles — stay on disk under operator-controlled
            paths. Bedrock is the only external dependency.
          </p>

          <ArchDiagram />

          <div className="grid gap-2 text-sm sm:grid-cols-2" style={{ color: 'var(--pitch-text-secondary)' }}>
            {[
              {
                label: 'Discovery',
                desc: 'ripgrep scan → LLM refine → backlog merge with stable task IDs (content-hash dedup)',
                color: 'var(--pitch-primary-main)',
              },
              {
                label: 'Worker',
                desc: 'LangGraph state machine: PickTask → ImpactGate → Planner → Analyst → Architect → Engineer → PR → Validate → Finalize',
                color: 'var(--pitch-secondary-main)',
              },
              {
                label: 'Guardrails',
                desc: 'Path allowlist, per-agent tool call cap, max engineer rounds, monthly discovery limit, no auto-merge',
                color: 'var(--pitch-error-main)',
              },
              {
                label: 'Audit trail',
                desc: 'Every worker run appends to worker_runs.jsonl with outcome, PR URL, failure stage, and timing',
                color: 'var(--pitch-success-main)',
              },
            ].map((r) => (
              <div key={r.label} className="pitch-surface-card flex gap-2.5 px-3 py-2.5">
                <span
                  className="mt-0.5 text-xs font-bold shrink-0"
                  style={{ color: r.color }}
                >
                  {r.label}
                </span>
                <span>{r.desc}</span>
              </div>
            ))}
          </div>
        </div>
      )

    // ── 6. ROI ────────────────────────────────────────────────────────────────
    case 'roi':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-6">
          <h2
            className="text-3xl font-bold sm:text-4xl"
            style={{ color: 'var(--pitch-primary-darker)' }}
          >
            Why this — ROI
          </h2>

          <p className="text-lg" style={{ color: 'var(--pitch-text-secondary)' }}>
            Estimated impact on a 200-task modernization backlog (typical mid-size monolith).
            Assumes 2–4 h per task manually vs. 20–30 min review-only with the tool.
          </p>

          <div className="grid gap-4 sm:grid-cols-3">
            <StatBox
              value="~80%"
              label="Time saved per task"
              sub="2-4 h → 20-30 min review"
              colorVar="--pitch-success-darker"
              bgVar="--pitch-success-lighter"
            />
            <StatBox
              value="~300 h"
              label="Engineering hours reclaimed"
              sub="on a 200-task backlog"
              colorVar="--pitch-info-darker"
              bgVar="--pitch-info-lighter"
            />
            <StatBox
              value="Zero"
              label="Auto-merges"
              sub="every PR needs human approval"
              colorVar="--pitch-primary-darker"
              bgVar="--pitch-primary-lighter"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="pitch-surface-card flex flex-col gap-3 p-5">
              <p
                className="text-xs font-bold uppercase tracking-widest"
                style={{ color: 'var(--pitch-text-secondary)' }}
              >
                Before
              </p>
              <ul className="space-y-2 text-sm" style={{ color: 'var(--pitch-text-secondary)' }}>
                <li className="flex gap-2"><span>✗</span> Discovery: 1–2 sprints of manual grep + review</li>
                <li className="flex gap-2"><span>✗</span> Each fix: 2–4 h context-switching (understand → fix → test → PR)</li>
                <li className="flex gap-2"><span>✗</span> Backlog: implicit, scattered, forgotten</li>
                <li className="flex gap-2"><span>✗</span> Risk: blast radius unknown until code review</li>
              </ul>
            </div>

            <div className="pitch-surface-card flex flex-col gap-3 p-5">
              <p
                className="text-xs font-bold uppercase tracking-widest"
                style={{ color: 'var(--pitch-primary-main)' }}
              >
                After
              </p>
              <ul className="space-y-2 text-sm" style={{ color: 'var(--pitch-text-secondary)' }}>
                <li className="flex gap-2">
                  <span style={{ color: 'var(--pitch-success-main)' }}>✓</span>
                  Discovery: minutes — ripgrep + Claude analysis
                </li>
                <li className="flex gap-2">
                  <span style={{ color: 'var(--pitch-success-main)' }}>✓</span>
                  Each fix: 20–30 min operator review of a ready PR
                </li>
                <li className="flex gap-2">
                  <span style={{ color: 'var(--pitch-success-main)' }}>✓</span>
                  Backlog: explicit, prioritized, Kanban-tracked
                </li>
                <li className="flex gap-2">
                  <span style={{ color: 'var(--pitch-success-main)' }}>✓</span>
                  Risk: Analyst impact gate stops risky tasks before code write
                </li>
              </ul>
            </div>
          </div>

          <div
            className="rounded-xl p-4 text-sm"
            style={{ backgroundColor: 'var(--pitch-grey-100)', color: 'var(--pitch-icon)' }}
          >
            <strong style={{ color: 'var(--pitch-text-primary)' }}>Instrument to verify:</strong>{' '}
            capture <code className="rounded bg-white px-1 text-xs">claimed_at</code> →{' '}
            <code className="rounded bg-white px-1 text-xs">pr_merged_at</code> timestamps from
            worker_runs.jsonl and GitHub webhooks. Real numbers compound as the backlog shrinks.
          </div>
        </div>
      )

    // ── 7. CTA ────────────────────────────────────────────────────────────────
    case 'cta':
      return (
        <div className="pitch-slide-inner flex max-w-3xl flex-col items-start gap-8">
          <h2
            className="text-3xl font-bold sm:text-4xl"
            style={{ color: 'var(--pitch-primary-darker)' }}
          >
            Try it now
          </h2>

          <p className="text-lg leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
            The full stack is running. Add a repo, write a one-paragraph guidance note, hit{' '}
            <strong style={{ color: 'var(--pitch-text-primary)' }}>Run analysis stream</strong>,
            and watch the pipeline discover findings and queue tasks in real time.
          </p>

          <div className="pitch-surface-card w-full space-y-3 p-5">
            <p
              className="text-xs font-bold uppercase tracking-widest"
              style={{ color: 'var(--pitch-text-secondary)' }}
            >
              Quick start
            </p>
            {[
              { step: '1', cmd: 'modernize-web', note: 'starts the FastAPI server' },
              { step: '2', cmd: 'cd web && npm run dev', note: 'starts the React dashboard' },
              { step: '3', cmd: 'Open http://localhost:5173', note: 'add a repo via GitHub URL' },
              { step: '4', cmd: 'Patterns & targets tab', note: 'describe what to modernize' },
              { step: '5', cmd: 'Live analysis → Run', note: 'watch the stream, then check Board' },
            ].map((r) => (
              <div key={r.step} className="flex items-start gap-3">
                <span
                  className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white"
                  style={{ backgroundColor: 'var(--pitch-primary-main)' }}
                >
                  {r.step}
                </span>
                <div>
                  <code
                    className="rounded px-1.5 py-0.5 text-sm font-semibold"
                    style={{ backgroundColor: 'var(--pitch-grey-100)', color: 'var(--pitch-primary-darker)' }}
                  >
                    {r.cmd}
                  </code>
                  <span className="ml-2 text-xs" style={{ color: 'var(--pitch-icon)' }}>
                    — {r.note}
                  </span>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap gap-3">
            <Link to="/dashboard" className="pitch-btn-primary">
              Open dashboard →
            </Link>
            <a
              href="/docs"
              target="_blank"
              rel="noreferrer"
              className="pitch-btn-ghost"
            >
              OpenAPI /docs
            </a>
          </div>

          <div
            className="w-full rounded-xl border-l-4 p-4 text-sm"
            style={{
              backgroundColor: 'var(--pitch-secondary-lighter)',
              borderLeftColor: 'var(--pitch-secondary-main)',
              color: 'var(--pitch-text-primary)',
            }}
          >
            <strong>Config needed:</strong> set{' '}
            <code className="text-xs">AWS_PROFILE</code> or{' '}
            <code className="text-xs">AWS_ACCESS_KEY_ID</code> with Bedrock access in{' '}
            <code className="text-xs">us-east-1</code>. Private GitHub repos need a{' '}
            <code className="text-xs">GITHUB_TOKEN</code> env var.
          </div>
        </div>
      )

    default:
      return null
  }
}

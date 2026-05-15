import { Link } from 'react-router-dom'

import { ArchDiagram } from '@/pitch/arch/ArchDiagram'
import { RoiSlide } from '@/pitch/RoiSlide'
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


function PipelineRow() {
  const stages = [
    { label: 'Discover', sub: 'ripgrep + LLM' },
    { label: 'Plan', sub: 'scope map' },
    { label: 'Analyze', sub: 'risk gate' },
    { label: 'Architect', sub: 'file plan' },
    { label: 'Engineer', sub: 'code + lint' },
    { label: 'Review', sub: 'code review' },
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
            <Chip>AI Hackathon 2026</Chip>
            <Chip>Field Nation</Chip>
            <Chip>Team Garnet</Chip>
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
            AI agents that scan{' '}
            <strong style={{ color: 'var(--pitch-text-primary)' }}>any git repo</strong>
            , modernize legacy code, write tests, and open a{' '}
            <strong style={{ color: 'var(--pitch-text-primary)' }}>
              steady stream of human-reviewed PRs
            </strong>
            — profile-driven, multi-language, never auto-merging.
          </p>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              { v: 'Any repo', l: 'PHP · Py · JS · TS' },
              { v: 'Claude 4', l: 'LLM backbone' },
              { v: 'Tests + fixes', l: 'writes & validates' },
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

    // ── 2. TEAM ───────────────────────────────────────────────────────────────
    case 'team':
      return (
        <div className="pitch-slide-inner flex max-w-3xl flex-col gap-8">
          <div className="flex flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <Chip>AI Hackathon 2026</Chip>
              <Chip>Field Nation</Chip>
            </div>
            <h2
              className="mt-3 text-3xl font-bold sm:text-4xl"
              style={{ color: 'var(--pitch-primary-darker)' }}
            >
              Team Garnet
            </h2>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {[
              { name: 'Bilas Sarkar', role: 'Staff Software Engineer' },
              { name: 'Ahtasham Billah Himel', role: 'Sr. Software Engineer' },
              { name: 'Azizul Hakim', role: 'Sr. Software Engineer' },
              { name: 'Habib Rahman', role: 'Sr. Software Engineer' },
              { name: 'Emdadul Islam', role: 'Software Engineer' },
            ].map((m) => (
              <div
                key={m.name}
                className="pitch-surface-card flex items-center gap-4 px-5 py-4"
              >
                <div
                  className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-base font-black text-white"
                  style={{ backgroundColor: 'var(--pitch-primary-main)' }}
                >
                  {m.name.charAt(0)}
                </div>
                <div>
                  <p className="font-semibold" style={{ color: 'var(--pitch-text-primary)' }}>
                    {m.name}
                  </p>
                  <p className="text-sm" style={{ color: 'var(--pitch-text-secondary)' }}>
                    {m.role}
                  </p>
                </div>
              </div>
            ))}
          </div>

          <div
            className="rounded-xl p-4 text-sm"
            style={{ backgroundColor: 'var(--pitch-grey-100)', color: 'var(--pitch-text-secondary)' }}
          >
            Built during the <strong style={{ color: 'var(--pitch-text-primary)' }}>Field Nation AI Hackathon 2026</strong> — from zero to a working multi-agent code modernization platform in one sprint.
          </div>
        </div>
      )

    // ── 3. HOW IT WORKS ───────────────────────────────────────────────────────
    case 'how_it_works':
      return (
        <div className="pitch-slide-inner flex max-w-5xl flex-col gap-5">
          <h2
            className="text-3xl font-bold sm:text-4xl"
            style={{ color: 'var(--pitch-primary-darker)' }}
          >
            How it works
          </h2>

          {/* ── Pipeline flow strip ── */}
          <div className="pitch-surface-card px-4 py-3">
            <PipelineRow />
          </div>

          {/* ── Step cards ── */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {[
              {
                step: '1',
                title: 'Profile — any repo',
                bullets: [
                  'YAML profile: regex patterns + plain-English AI guidance',
                  'Auto-detects language from lock files (PHP, Python, JS/TS, Java)',
                  'Reads target repo\'s CLAUDE.md / AGENTS.md / Cursor rules',
                  'Safe defaults — start discovering in minutes',
                ],
                color: 'var(--pitch-primary-main)',
                bg: 'var(--pitch-primary-lighter)',
              },
              {
                step: '2',
                title: 'Discover',
                bullets: [
                  'Regex scan via ripgrep across profile pattern specs',
                  'Intent Discovery Agent: LLM freely explores the repo with read_file, search_code, list_directory_tree',
                  'LLM refinement pass reranks and deduplicates findings',
                  'Merged into backlog.json with content-hash dedup and priority scoring',
                ],
                color: 'var(--pitch-success-dark)',
                bg: 'var(--pitch-success-lighter)',
              },
              {
                step: '3',
                title: 'Plan — Supervisor',
                bullets: [
                  'Planner uses find_imports, find_symbol, list_directory_tree to map scope',
                  'Analyst scores risk, counts callers via ripgrep, issues go/no-go',
                  'Architect outputs files_to_touch, subtasks, and test_strategy',
                  'Supervisor coordinates all three as sequential tool calls via InMemoryStore',
                ],
                color: 'var(--pitch-warning-darker)',
                bg: 'var(--pitch-warning-lighter)',
              },
              {
                step: '4',
                title: 'Engineer — fix + test',
                bullets: [
                  'Writes full file changes; runs run_linter between iterations',
                  'Self-review pass (engineer_self_review) re-reads its own output',
                  'Test-generation pass (engineer_generate_tests) writes test files and calls run_tests to validate',
                  'CodeReviewer gates scope, security, and blast radius before any branch is created',
                ],
                color: 'var(--pitch-secondary-main)',
                bg: 'var(--pitch-secondary-lighter)',
              },
              {
                step: '5',
                title: 'PR + validate',
                bullets: [
                  'git checkout branch → write files → git commit → git push → open PR via gh CLI or GitHub REST',
                  'Profile validation_steps run post-write (php -l, pytest, ruff, tsc…)',
                  'On failure: comment_pr, draft_pr, or noop — controlled by on_validation_failure',
                  'Slack notification with PR URL and validation status',
                ],
                color: 'var(--pitch-info-dark)',
                bg: 'var(--pitch-info-lighter)',
              },
              {
                step: '6',
                title: 'Dashboard + scheduler',
                bullets: [
                  'React Kanban board: Todo → In Progress → Review → Done with live SSE job stream',
                  'Autonomous scheduler (45s tick) prefers worker when backlog has queued tasks, else discover',
                  'Daily/weekly quotas enforced per repo; recover-stale re-queues stuck tasks',
                  'GitHub webhook receives PR review events and enqueues pr_review sweep jobs',
                ],
                color: 'var(--pitch-error-main)',
                bg: 'var(--pitch-error-lighter)',
              },
            ].map((c) => (
              <div key={c.step} className="pitch-surface-card flex flex-col gap-3 p-4">
                <div className="flex items-center gap-2.5">
                  <span
                    className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white"
                    style={{ backgroundColor: c.color }}
                  >
                    {c.step}
                  </span>
                  <p className="text-sm font-bold" style={{ color: 'var(--pitch-text-primary)' }}>
                    {c.title}
                  </p>
                </div>
                <ul className="space-y-1.5">
                  {c.bullets.map((b) => (
                    <li key={b} className="flex gap-1.5 text-xs leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
                      <span className="mt-0.5 shrink-0 font-bold" style={{ color: c.color }}>·</span>
                      {b}
                    </li>
                  ))}
                </ul>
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
            The problem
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
              Every codebase accumulates{' '}
              <strong style={{ color: 'var(--pitch-warning-darker)' }}>
                technical debt faster than teams can pay it down
              </strong>
              {' '}— unsafe patterns, missing tests, deprecated APIs, untyped code. The backlog grows silently while features ship.
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {[
              {
                icon: '🔍',
                title: 'Discovery is manual',
                body: 'Grep, review notes, tribal knowledge. No single backlog. The same issues are re-discovered sprint after sprint.',
              },
              {
                icon: '🧪',
                title: 'Tests are missing',
                body: 'Legacy code ships without tests. Refactoring without coverage is risky. Writing tests retroactively is tedious and nobody has time.',
              },
              {
                icon: '💥',
                title: 'Blast radius is unknown',
                body: 'Touching legacy code without tracing call chains causes regressions. Fear of the codebase blocks improvements.',
              },
              {
                icon: '🐢',
                title: 'Big-bang rewrites fail',
                body: 'Rewrite branches stall at 60–70%. Features keep arriving; the branch diverges until it\'s abandoned.',
              },
            ].map((p) => (
              <div
                key={p.title}
                className="pitch-surface-card flex flex-col gap-2 p-4"
              >
                <span className="text-2xl">{p.icon}</span>
                <p className="font-semibold" style={{ color: 'var(--pitch-text-primary)' }}>
                  {p.title}
                </p>
                <p className="text-sm leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
                  {p.body}
                </p>
              </div>
            ))}
          </div>

          <div
            className="rounded-xl p-4 text-sm"
            style={{ backgroundColor: 'var(--pitch-grey-100)', color: 'var(--pitch-text-secondary)' }}
          >
            <strong style={{ color: 'var(--pitch-text-primary)' }}>True for any stack.</strong>{' '}
            PHP monolith, Python service, TypeScript app, Java microservice — the pattern is the same.
            No tool continuously discovers, fixes, <em>and</em> tests at the speed of code review
            without blocking feature work.
          </div>
        </div>
      )

    // ── 4. SOLUTION ───────────────────────────────────────────────────────────
    case 'solution':
      return (
        <div className="pitch-slide-inner flex max-w-4xl flex-col gap-5">
          <div>
            <h2 className="text-3xl font-bold sm:text-4xl" style={{ color: 'var(--pitch-primary-darker)' }}>
              The solution
            </h2>
            <p className="mt-2 text-lg leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
              <strong style={{ color: 'var(--pitch-primary-main)' }}>Legacy Modernizer</strong> —
              a multi-agent LangGraph system that runs on any git repo, continuously discovers
              technical debt, writes fixes <em>and</em> tests, and opens human-reviewed PRs.
              One task at a time. Never auto-merging.
            </p>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            {/* ── What it actually does ── */}
            <div className="pitch-surface-card flex flex-col gap-3 p-5">
              <p className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--pitch-primary-main)' }}>
                What the AI pipeline produces
              </p>
              <ul className="space-y-2.5 text-sm" style={{ color: 'var(--pitch-text-secondary)' }}>
                {[
                  { label: 'Code modernization', detail: 'Deprecated APIs, unsafe exception handling, SQL injection risks, blocked hot-path calls' },
                  { label: 'Type coverage', detail: 'Untyped functions, bare Any annotations, type: ignore and noqa suppressions replaced with real fixes' },
                  { label: 'Test generation', detail: 'Engineer writes test files per the Architect\'s test_strategy, then calls run_tests to validate before finalizing' },
                  { label: 'Linter-clean output', detail: 'run_linter called between Engineer iterations; CodeReviewer rejects if lint errors remain' },
                  { label: 'Validated PRs only', detail: 'Profile validation_steps (php -l, pytest, ruff, tsc…) run post-write; failure triggers draft_pr or comment_pr' },
                ].map((li) => (
                  <li key={li.label} className="flex gap-2">
                    <span className="mt-0.5 shrink-0" style={{ color: 'var(--pitch-primary-main)' }}>✓</span>
                    <span>
                      <strong style={{ color: 'var(--pitch-text-primary)' }}>{li.label}</strong>
                      {' — '}{li.detail}
                    </span>
                  </li>
                ))}
              </ul>
            </div>

            {/* ── How it stays safe ── */}
            <div className="pitch-surface-card flex flex-col gap-3 p-5">
              <p className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--pitch-secondary-main)' }}>
                Built-in safety at every layer
              </p>
              <ul className="space-y-2.5 text-sm" style={{ color: 'var(--pitch-text-secondary)' }}>
                {[
                  { label: 'Impact gate', detail: 'Ripgrep counts callers; Analyst scores blast radius. Task is blocked before any code is written if thresholds exceeded' },
                  { label: 'CodeReviewer node', detail: 'Separate LLM pass validates scope compliance, no credential leaks, no out-of-scope file changes' },
                  { label: 'Path guardrails', detail: 'assert_write_path_allowed() blocks .env, *.pem, credentials.*, and any blocked_path_substrings before writes' },
                  { label: 'No auto-merge, ever', detail: 'PRs open as draft or ready — a human must approve. The system has no merge access' },
                  { label: 'Daily/weekly quotas', detail: 'Per-repo caps on discover runs, worker tasks, and PR reviews; autonomous scheduler respects all limits' },
                ].map((li) => (
                  <li key={li.label} className="flex gap-2">
                    <span className="mt-0.5 shrink-0" style={{ color: 'var(--pitch-secondary-main)' }}>✓</span>
                    <span>
                      <strong style={{ color: 'var(--pitch-text-primary)' }}>{li.label}</strong>
                      {' — '}{li.detail}
                    </span>
                  </li>
                ))}
              </ul>
            </div>

            {/* ── Pipeline strip ── */}
            <div className="pitch-surface-card col-span-full flex flex-col gap-2 px-5 py-4">
              <p className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--pitch-text-secondary)' }}>
                Worker pipeline — one task per run
              </p>
              <div className="mt-1">
                <PipelineRow />
              </div>
              <div className="mt-1 grid gap-x-4 gap-y-0.5 text-[11px] sm:grid-cols-4" style={{ color: 'var(--pitch-icon)' }}>
                <span><strong style={{ color: 'var(--pitch-text-primary)' }}>Discover</strong> — ripgrep + intent agent + LLM refine</span>
                <span><strong style={{ color: 'var(--pitch-text-primary)' }}>Plan</strong> — Supervisor coordinates Planner → Analyst → Architect</span>
                <span><strong style={{ color: 'var(--pitch-text-primary)' }}>Analyze</strong> — Analyst go/no-go; impact gate on blast radius</span>
                <span><strong style={{ color: 'var(--pitch-text-primary)' }}>Engineer</strong> — writes code + tests, linter loops, self-review</span>
                <span><strong style={{ color: 'var(--pitch-text-primary)' }}>Architect</strong> — files_to_touch, subtasks, test_strategy</span>
                <span><strong style={{ color: 'var(--pitch-text-primary)' }}>Review</strong> — CodeReviewer: scope + security + coherence gate</span>
                <span><strong style={{ color: 'var(--pitch-text-primary)' }}>PR</strong> — branch, commit, push, open PR via gh CLI or REST</span>
              </div>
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
            Five layers: clients → FastAPI + autonomous scheduler → discovery pipeline → worker pipeline → persistence and integrations.
            Works on any repo. Bedrock and GitHub are the only external dependencies.
          </p>

          <ArchDiagram />

          <div className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-4" style={{ color: 'var(--pitch-text-secondary)' }}>
            {[
              {
                label: 'Discovery',
                desc: 'Regex scan + Intent Agent (LLM free-exploration) → LLM refine → backlog merge with content-hash dedup',
                color: 'var(--pitch-success-dark)',
              },
              {
                label: 'Supervisor',
                desc: 'Coordinator pattern: dispatches Planner → Analyst → Architect → Engineer as tool calls via InMemoryStore',
                color: 'var(--pitch-warning-darker)',
              },
              {
                label: 'Guardrails',
                desc: 'Path allowlist, blast-radius gate, max tool calls, engineer rounds, daily/weekly quotas, no auto-merge',
                color: 'var(--pitch-error-main)',
              },
              {
                label: 'Audit',
                desc: 'Every run appends to worker_runs.jsonl — outcome, PR URL, failure stage, timing, gate reasons',
                color: 'var(--pitch-primary-main)',
              },
            ].map((r) => (
              <div key={r.label} className="pitch-surface-card flex gap-2.5 px-3 py-2.5">
                <span className="mt-0.5 text-xs font-bold shrink-0" style={{ color: r.color }}>
                  {r.label}
                </span>
                <span>{r.desc}</span>
              </div>
            ))}
          </div>

          <div>
            <p
              className="mb-3 text-xs font-bold uppercase tracking-widest"
              style={{ color: 'var(--pitch-text-secondary)' }}
            >
              Agentic design patterns used
            </p>
            <div className="grid gap-2 text-sm sm:grid-cols-3">
              {[
                {
                  pattern: 'Coordinator',
                  desc: 'Supervisor dispatches to Planner → Analyst → Architect → Engineer as tool calls',
                  color: 'var(--pitch-primary-main)',
                  bg: 'var(--pitch-primary-lighter)',
                },
                {
                  pattern: 'Multi-Agent Sequential',
                  desc: 'Worker pipeline: each node runs in order, passing state forward through LangGraph',
                  color: 'var(--pitch-secondary-main)',
                  bg: 'var(--pitch-secondary-lighter)',
                },
                {
                  pattern: 'Review & Critique',
                  desc: 'CodeReviewer validates scope, security, and blast radius before any PR is opened',
                  color: 'var(--pitch-success-dark)',
                  bg: 'var(--pitch-success-lighter)',
                },
                {
                  pattern: 'ReAct',
                  desc: 'Planner, Analyst, Engineer use thought → tool call → observe loops with real repo tools',
                  color: 'var(--pitch-info-dark)',
                  bg: 'var(--pitch-info-lighter)',
                },
                {
                  pattern: 'Iterative Refinement',
                  desc: 'Engineer runs linter feedback rounds and optional self-review pass before finalizing',
                  color: 'var(--pitch-warning-dark)',
                  bg: 'var(--pitch-warning-lighter)',
                },
                {
                  pattern: 'Multi-Agent Parallel',
                  desc: 'Autonomous scheduler submits all eligible repos per 45s tick; concurrency capped by env var',
                  color: 'var(--pitch-error-main)',
                  bg: 'var(--pitch-error-lighter)',
                },
              ].map((p) => (
                <div
                  key={p.pattern}
                  className="flex flex-col gap-1 rounded-xl px-3 py-2.5"
                  style={{ backgroundColor: p.bg }}
                >
                  <span className="text-[11px] font-bold" style={{ color: p.color }}>
                    {p.pattern}
                  </span>
                  <span className="text-[11px] leading-relaxed" style={{ color: 'var(--pitch-text-secondary)' }}>
                    {p.desc}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )

    // ── 6. ROI ────────────────────────────────────────────────────────────────
    case 'roi':
      return <RoiSlide />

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

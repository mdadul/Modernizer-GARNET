/**
 * System architecture diagram — reflects the actual codebase layers:
 *   Row 1: Clients (Dashboard, CLI/cron, GitHub Webhook)
 *   Row 2: FastAPI + Autonomous Scheduler
 *   Row 3: LangGraph Discovery pipeline
 *   Row 4: LangGraph Worker pipeline + Supervisor coordinator
 *   Row 5: Persistence (Backlog) + Integrations (GitHub, Bedrock, Slack)
 *
 * Scoped CSS vars from pitch-theme.css ([data-pitch-root]).
 */
export function ArchDiagram() {
  // ── layout constants ───────────────────────────────────────────────────────
  const W = 760
  const H = 420

  // row Y centres
  const R1 = 36   // clients
  const R2 = 112  // API + scheduler
  const R3 = 188  // discovery pipeline
  const R4 = 272  // worker pipeline
  const R5 = 370  // persistence + integrations

  const boxH = 44
  const half = boxH / 2

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="mx-auto w-full max-w-4xl"
      role="img"
      aria-label={
        'Legacy Modernizer architecture: Dashboard, CLI, and GitHub Webhook feed into FastAPI and an Autonomous Scheduler. ' +
        'FastAPI triggers the LangGraph Discovery pipeline (scan → LLM refine → backlog) and the LangGraph Worker pipeline ' +
        '(pick → impact gate → Supervisor coordinator → CodeReview → PR → validate → finalize). ' +
        'The Supervisor runs Planner → Analyst → Architect → Engineer as tool calls. ' +
        'Outputs write to Backlog on disk, open GitHub PRs, and notify Slack. AWS Bedrock backs all LLM calls.'
      }
    >
      <title>Legacy Modernizer — system architecture</title>
      <defs>
        <linearGradient id="archBoxGrad" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="var(--pitch-grey-100, #f2f4f8)" />
          <stop offset="100%" stopColor="#fff" />
        </linearGradient>
        <marker id="aHead" markerWidth="7" markerHeight="7" refX="3.5" refY="3.5" orient="auto">
          <path d="M0,1 L6,3.5 L0,6 Z" fill="var(--pitch-grey-400, #c4cad4)" />
        </marker>
        <marker id="aBlue" markerWidth="7" markerHeight="7" refX="3.5" refY="3.5" orient="auto">
          <path d="M0,1 L6,3.5 L0,6 Z" fill="var(--pitch-primary-main, #4051bf)" />
        </marker>
        <marker id="aGreen" markerWidth="7" markerHeight="7" refX="3.5" refY="3.5" orient="auto">
          <path d="M0,1 L6,3.5 L0,6 Z" fill="var(--pitch-success-main, #1d924a)" />
        </marker>
        <marker id="aPurple" markerWidth="7" markerHeight="7" refX="3.5" refY="3.5" orient="auto">
          <path d="M0,1 L6,3.5 L0,6 Z" fill="var(--pitch-secondary-main, #7c3aed)" />
        </marker>
      </defs>

      {/* ── background ── */}
      <rect width={W} height={H} rx="12" fill="var(--pitch-canvas, #f8f9fc)" />

      {/* ══════════════════════════════════════════════════════════
          ROW 1 — Clients
      ══════════════════════════════════════════════════════════ */}

      {/* Dashboard */}
      <rect x="16" y={R1 - half} width="120" height={boxH} rx="7"
        fill="url(#archBoxGrad)" stroke="var(--pitch-grey-300)" strokeWidth="1.5" />
      <text x="76" y={R1 - 5} textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11" fontWeight="700">Dashboard</text>
      <text x="76" y={R1 + 10} textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">React · Vite · SSE</text>

      {/* CLI / cron */}
      <rect x="152" y={R1 - half} width="120" height={boxH} rx="7"
        fill="url(#archBoxGrad)" stroke="var(--pitch-grey-300)" strokeWidth="1.5" />
      <text x="212" y={R1 - 5} textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11" fontWeight="700">CLI / cron</text>
      <text x="212" y={R1 + 10} textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">modernize-web · curl</text>

      {/* GitHub Webhook */}
      <rect x="288" y={R1 - half} width="140" height={boxH} rx="7"
        fill="url(#archBoxGrad)" stroke="var(--pitch-secondary-light)" strokeWidth="1.5" />
      <text x="358" y={R1 - 5} textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11" fontWeight="700">GitHub Webhook</text>
      <text x="358" y={R1 + 10} textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">PR review events</text>

      {/* Any repo badge */}
      <rect x="448" y={R1 - half} width="292" height={boxH} rx="7"
        fill="var(--pitch-primary-lighter)" stroke="var(--pitch-primary-light)" strokeWidth="1.5" />
      <text x="594" y={R1 - 5} textAnchor="middle" fill="var(--pitch-primary-darker)" fontSize="11" fontWeight="700">Any git repository</text>
      <text x="594" y={R1 + 10} textAnchor="middle" fill="var(--pitch-primary-dark)" fontSize="9">PHP · Python · JS/TS · Java — auto-detected from lock files</text>

      {/* ══════════════════════════════════════════════════════════
          ROW 2 — FastAPI + Autonomous Scheduler
      ══════════════════════════════════════════════════════════ */}

      {/* FastAPI box */}
      <rect x="16" y={R2 - half} width="220" height={boxH} rx="8"
        fill="var(--pitch-primary-lighter)" stroke="var(--pitch-primary-main)" strokeWidth="2" />
      <text x="126" y={R2 - 5} textAnchor="middle" fill="var(--pitch-primary-darker)" fontSize="12" fontWeight="800">FastAPI  ·  port 8765</text>
      <text x="126" y={R2 + 10} textAnchor="middle" fill="var(--pitch-primary-dark)" fontSize="9">/api/dashboard/*  ·  /api/github/webhook</text>

      {/* Autonomous Scheduler */}
      <rect x="252" y={R2 - half} width="200" height={boxH} rx="8"
        fill="var(--pitch-warning-lighter)" stroke="var(--pitch-warning-dark)" strokeWidth="1.5" />
      <text x="352" y={R2 - 5} textAnchor="middle" fill="var(--pitch-warning-darker)" fontSize="11" fontWeight="700">Autonomous Scheduler</text>
      <text x="352" y={R2 + 10} textAnchor="middle" fill="var(--pitch-warning-dark)" fontSize="9">45s tick · quota-aware · semaphore</text>

      {/* Profile YAML */}
      <rect x="468" y={R2 - half} width="272" height={boxH} rx="8"
        fill="url(#archBoxGrad)" stroke="var(--pitch-grey-400)" strokeWidth="1.5" />
      <text x="604" y={R2 - 5} textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11" fontWeight="700">Profile YAML</text>
      <text x="604" y={R2 + 10} textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">patterns · guardrails · model IDs · test strategy · language</text>

      {/* ══════════════════════════════════════════════════════════
          ROW 3 — Discovery Pipeline
      ══════════════════════════════════════════════════════════ */}

      {/* Discovery outer box */}
      <rect x="16" y={R3 - half - 4} width="470" height={boxH + 8} rx="8"
        fill="url(#archBoxGrad)" stroke="var(--pitch-success-main)" strokeWidth="1.5" />
      <text x="30" y={R3 - 8} fill="var(--pitch-success-dark)" fontSize="9" fontWeight="700">Discovery Pipeline</text>

      {[
        { label: 'Regex Scan', sub: 'ripgrep', x: 22 },
        { label: 'Intent Agent', sub: 'LLM explore', x: 120 },
        { label: 'LLM Refine', sub: 'rerank', x: 220 },
        { label: 'Merge', sub: 'dedup + priority', x: 320 },
        { label: 'Backlog', sub: 'backlog.json', x: 416 },
      ].map((s, i, arr) => (
        <g key={s.label}>
          <rect x={s.x} y={R3 - 16} width="90" height="32" rx="5"
            fill="var(--pitch-success-lighter)" stroke="var(--pitch-success-main)" strokeWidth="1" />
          <text x={s.x + 45} y={R3 - 3} textAnchor="middle" fill="var(--pitch-success-darker)" fontSize="9" fontWeight="700">{s.label}</text>
          <text x={s.x + 45} y={R3 + 10} textAnchor="middle" fill="var(--pitch-success-dark)" fontSize="8">{s.sub}</text>
          {i < arr.length - 1 && (
            <path d={`M ${s.x + 90} ${R3} L ${s.x + 120} ${R3}`}
              fill="none" stroke="var(--pitch-success-main)" strokeWidth="1.2" markerEnd="url(#aGreen)" />
          )}
        </g>
      ))}

      {/* Slack */}
      <rect x="502" y={R3 - half - 4} width="116" height={boxH + 8} rx="8"
        fill="url(#archBoxGrad)" stroke="var(--pitch-grey-300)" strokeWidth="1.5" />
      <text x="560" y={R3 - 4} textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11" fontWeight="700">Slack</text>
      <text x="560" y={R3 + 10} textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">PR notifications</text>

      {/* Bedrock */}
      <rect x="634" y={R3 - half - 4} width="110" height={boxH + 8} rx="8"
        fill="var(--pitch-secondary-lighter)" stroke="var(--pitch-secondary-main)" strokeWidth="1.5" />
      <text x="689" y={R3 - 4} textAnchor="middle" fill="var(--pitch-secondary-darker)" fontSize="11" fontWeight="700">Bedrock</text>
      <text x="689" y={R3 + 10} textAnchor="middle" fill="var(--pitch-secondary-dark)" fontSize="9">Claude via AWS</text>

      {/* ══════════════════════════════════════════════════════════
          ROW 4 — Worker Pipeline + Supervisor
      ══════════════════════════════════════════════════════════ */}

      {/* Worker outer box */}
      <rect x="16" y={R4 - half - 4} width="728" height={boxH + 8} rx="8"
        fill="url(#archBoxGrad)" stroke="var(--pitch-primary-light)" strokeWidth="1.5" />
      <text x="30" y={R4 - 8} fill="var(--pitch-primary-darker)" fontSize="9" fontWeight="700">Worker Pipeline  ·  LangGraph StateGraph</text>

      {/* Worker linear nodes */}
      {[
        { label: 'Pick',      sub: 'queued task',   x: 22,  plain: true },
        { label: 'Impact',    sub: 'blast radius',  x: 100, plain: true },
        { label: 'Supervisor', sub: 'coordinator',  x: 178, plain: false },
        { label: 'Code\nReview', sub: 'pre-PR gate', x: 284, plain: true },
        { label: 'Apply+PR', sub: 'git + GitHub',   x: 362, plain: true },
        { label: 'Validate', sub: 'profile steps',  x: 452, plain: true },
        { label: 'Policy',   sub: 'draft / comment', x: 534, plain: true },
        { label: 'Notify',   sub: 'Slack',          x: 616, plain: true },
        { label: 'Finalize', sub: 'backlog update', x: 668, plain: true },
      ].map((s, i, arr) => (
        <g key={s.label + i}>
          <rect x={s.x} y={R4 - 16} width={s.label === 'Supervisor' ? 96 : 74} height="32" rx="5"
            fill={s.plain ? 'var(--pitch-primary-lighter)' : 'var(--pitch-warning-lighter)'}
            stroke={s.plain ? 'var(--pitch-primary-light)' : 'var(--pitch-warning-dark)'}
            strokeWidth="1.2" />
          {s.label === 'Code\nReview' ? (
            <>
              <text x={s.x + 37} y={R4 - 6} textAnchor="middle" fill="var(--pitch-primary-darker)" fontSize="8" fontWeight="700">Code</text>
              <text x={s.x + 37} y={R4 + 4} textAnchor="middle" fill="var(--pitch-primary-darker)" fontSize="8" fontWeight="700">Review</text>
            </>
          ) : (
            <text x={s.x + (s.label === 'Supervisor' ? 48 : 37)} y={R4 - 3}
              textAnchor="middle"
              fill={s.plain ? 'var(--pitch-primary-darker)' : 'var(--pitch-warning-darker)'}
              fontSize="8" fontWeight="700">{s.label}</text>
          )}
          <text x={s.x + (s.label === 'Supervisor' ? 48 : 37)} y={R4 + 10}
            textAnchor="middle"
            fill={s.plain ? 'var(--pitch-primary-dark)' : 'var(--pitch-warning-dark)'}
            fontSize="7">{s.sub}</text>
          {i < arr.length - 1 && i !== 7 && (
            <path
              d={`M ${s.x + (s.label === 'Supervisor' ? 96 : 74)} ${R4} L ${arr[i + 1].x} ${R4}`}
              fill="none" stroke="var(--pitch-primary-main)" strokeWidth="1.2" markerEnd="url(#aBlue)" />
          )}
        </g>
      ))}

      {/* Supervisor sub-label: "Planner→Analyst→Architect→Engineer" */}
      <text x="226" y={R4 + 26} textAnchor="middle" fill="var(--pitch-warning-darker)" fontSize="7">
        Planner → Analyst → Architect → Engineer
      </text>

      {/* ══════════════════════════════════════════════════════════
          ROW 5 — Persistence + Integrations
      ══════════════════════════════════════════════════════════ */}

      {/* Backlog */}
      <rect x="16" y={R5 - half} width="180" height={boxH} rx="7"
        fill="url(#archBoxGrad)" stroke="var(--pitch-grey-400)" strokeWidth="1.5" />
      <text x="106" y={R5 - 5} textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11" fontWeight="700">Backlog  ·  disk</text>
      <text x="106" y={R5 + 10} textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">backlog.json · worker_runs.jsonl</text>

      {/* GitHub */}
      <rect x="212" y={R5 - half} width="200" height={boxH} rx="7"
        fill="url(#archBoxGrad)" stroke="var(--pitch-secondary-light)" strokeWidth="1.5" />
      <text x="312" y={R5 - 5} textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11" fontWeight="700">GitHub</text>
      <text x="312" y={R5 + 10} textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">branch · PR · review comments</text>

      {/* AWS Bedrock models */}
      <rect x="428" y={R5 - half} width="316" height={boxH} rx="7"
        fill="var(--pitch-secondary-lighter)" stroke="var(--pitch-secondary-main)" strokeWidth="1.5" />
      <text x="586" y={R5 - 5} textAnchor="middle" fill="var(--pitch-secondary-darker)" fontSize="11" fontWeight="700">AWS Bedrock — Claude</text>
      <text x="586" y={R5 + 10} textAnchor="middle" fill="var(--pitch-secondary-dark)" fontSize="9">Sonnet 4 (eng · arch) · Sonnet 4.5 (plan · analyst) · Haiku 4.5 (discovery)</text>

      {/* ══════════════════════════════════════════════════════════
          CONNECTORS
      ══════════════════════════════════════════════════════════ */}

      {/* Dashboard → FastAPI */}
      <path d={`M 76 ${R1 + half} L 76 ${R2 - half}`}
        fill="none" stroke="var(--pitch-grey-400)" strokeWidth="1.2" markerEnd="url(#aHead)" />
      {/* CLI → FastAPI */}
      <path d={`M 212 ${R1 + half} L 160 ${R2 - half}`}
        fill="none" stroke="var(--pitch-grey-400)" strokeWidth="1.2" markerEnd="url(#aHead)" />
      {/* Webhook → FastAPI */}
      <path d={`M 330 ${R1 + half} L 200 ${R2 - half}`}
        fill="none" stroke="var(--pitch-grey-400)" strokeWidth="1.2" strokeDasharray="4 2" markerEnd="url(#aHead)" />

      {/* FastAPI → Discovery */}
      <path d={`M 126 ${R2 + half} L 126 ${R3 - half - 4}`}
        fill="none" stroke="var(--pitch-primary-main)" strokeWidth="1.5" markerEnd="url(#aBlue)" />
      {/* FastAPI → Worker */}
      <path d={`M 60 ${R3 + half + 4} L 60 ${R4 - half - 4}`}
        fill="none" stroke="var(--pitch-primary-main)" strokeWidth="1.5" markerEnd="url(#aBlue)" />

      {/* Scheduler → Worker (dashed) */}
      <path d={`M 352 ${R2 + half} L 226 ${R4 - half - 4}`}
        fill="none" stroke="var(--pitch-warning-dark)" strokeWidth="1.2" strokeDasharray="4 2" markerEnd="url(#aHead)" />

      {/* Profile YAML → Discovery (dashed) */}
      <path d={`M 604 ${R2 + half} L 500 ${R3 - half - 4}`}
        fill="none" stroke="var(--pitch-grey-300)" strokeWidth="1" strokeDasharray="3 2" markerEnd="url(#aHead)" />
      {/* Profile YAML → Worker (dashed) */}
      <path d={`M 604 ${R2 + half} L 604 ${R4 - half - 4}`}
        fill="none" stroke="var(--pitch-grey-300)" strokeWidth="1" strokeDasharray="3 2" markerEnd="url(#aHead)" />

      {/* Discovery → Backlog */}
      <path d={`M 106 ${R3 + half + 4} L 106 ${R5 - half}`}
        fill="none" stroke="var(--pitch-success-main)" strokeWidth="1.2" markerEnd="url(#aGreen)" />

      {/* Worker → Backlog */}
      <path d={`M 60 ${R4 + half + 4} L 60 ${R5 - half}`}
        fill="none" stroke="var(--pitch-grey-400)" strokeWidth="1.2" markerEnd="url(#aHead)" />

      {/* Worker → GitHub */}
      <path d={`M 390 ${R4 + half + 4} L 312 ${R5 - half}`}
        fill="none" stroke="var(--pitch-secondary-main)" strokeWidth="1.2" markerEnd="url(#aPurple)" />

      {/* Worker → Bedrock */}
      <path d={`M 586 ${R4 + half + 4} L 586 ${R5 - half}`}
        fill="none" stroke="var(--pitch-secondary-main)" strokeWidth="1.2" markerEnd="url(#aPurple)" />

      {/* Discovery note → Bedrock */}
      <path d={`M 689 ${R3 + half + 4} L 689 ${R5 - half}`}
        fill="none" stroke="var(--pitch-secondary-light)" strokeWidth="1" strokeDasharray="3 2" markerEnd="url(#aHead)" />

      {/* Notify → Slack */}
      <path d={`M 652 ${R4 + half + 4} L 560 ${R3 - half - 4}`}
        fill="none" stroke="var(--pitch-grey-300)" strokeWidth="1" strokeDasharray="3 2" markerEnd="url(#aHead)" />
    </svg>
  )
}

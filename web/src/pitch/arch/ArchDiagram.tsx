/**
 * System + pipeline architecture diagram for the pitch deck.
 * Uses CSS vars from pitch-theme.css (scoped to [data-pitch-root]).
 */
export function ArchDiagram() {
  return (
    <svg
      viewBox="0 0 760 320"
      className="mx-auto w-full max-w-4xl"
      role="img"
      aria-label="Legacy Modernizer architecture: browser dashboard and CLI feed into FastAPI, which triggers a LangGraph worker running Planner → Analyst → Architect → Engineer, producing GitHub PRs, with AWS Bedrock as the LLM backend and a JSON/JSONL backlog on disk"
    >
      <title>Legacy Modernizer — system architecture</title>
      <defs>
        <linearGradient id="pitchBoxGrad" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="var(--pitch-grey-100, #f2f4f8)" />
          <stop offset="100%" stopColor="#fff" />
        </linearGradient>
        <marker id="arrowHead" markerWidth="8" markerHeight="8" refX="4" refY="4" orient="auto">
          <path d="M0,1 L7,4 L0,7 Z" fill="var(--pitch-grey-400, #c4cad4)" />
        </marker>
        <marker id="arrowBlue" markerWidth="8" markerHeight="8" refX="4" refY="4" orient="auto">
          <path d="M0,1 L7,4 L0,7 Z" fill="var(--pitch-primary-main, #4051bf)" />
        </marker>
      </defs>

      {/* Background */}
      <rect width="760" height="320" rx="12" fill="var(--pitch-canvas, #f8f9fc)" />

      {/* ── LEFT COLUMN: Clients ── */}
      {/* Dashboard */}
      <rect x="16" y="28" width="128" height="52" rx="8"
        fill="url(#pitchBoxGrad)" stroke="var(--pitch-grey-300)" strokeWidth="1.5" />
      <text x="80" y="52" textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="12" fontWeight="700">Dashboard</text>
      <text x="80" y="68" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="10">React · Vite</text>

      {/* CLI / cron */}
      <rect x="16" y="100" width="128" height="52" rx="8"
        fill="url(#pitchBoxGrad)" stroke="var(--pitch-grey-300)" strokeWidth="1.5" />
      <text x="80" y="124" textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="12" fontWeight="700">CLI / cron</text>
      <text x="80" y="140" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="10">modernize-web</text>

      {/* ── CENTER: FastAPI ── */}
      <rect x="192" y="52" width="144" height="76" rx="10"
        fill="var(--pitch-primary-lighter)" stroke="var(--pitch-primary-main)" strokeWidth="2" />
      <text x="264" y="82" textAnchor="middle" fill="var(--pitch-primary-darker)" fontSize="13" fontWeight="800">FastAPI</text>
      <text x="264" y="100" textAnchor="middle" fill="var(--pitch-primary-dark)" fontSize="10">web_server.py</text>
      <text x="264" y="116" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">/api/dashboard/*</text>

      {/* ── RIGHT: LangGraph pipeline box ── */}
      <rect x="384" y="12" width="352" height="158" rx="10"
        fill="url(#pitchBoxGrad)" stroke="var(--pitch-primary-light)" strokeWidth="2" />
      <text x="560" y="38" textAnchor="middle" fill="var(--pitch-primary-darker)" fontSize="13" fontWeight="800">LangGraph Worker Pipeline</text>

      {/* Pipeline stages */}
      {[
        { label: 'Planner',   sub: 'scope map',   x: 400 },
        { label: 'Analyst',   sub: 'impact gate',  x: 463 },
        { label: 'Architect', sub: 'file plan',    x: 526 },
        { label: 'Engineer',  sub: 'code + lint',  x: 600 },
        { label: 'PR',        sub: 'branch + PR',  x: 666 },
      ].map((s, i, arr) => (
        <g key={s.label}>
          <rect x={s.x} y="54" width="52" height="44" rx="6"
            fill="var(--pitch-primary-lighter)" stroke="var(--pitch-primary-light)" strokeWidth="1.5" />
          <text x={s.x + 26} y="75" textAnchor="middle" fill="var(--pitch-primary-darker)" fontSize="9" fontWeight="700">
            {s.label}
          </text>
          <text x={s.x + 26} y="88" textAnchor="middle" fill="var(--pitch-primary-dark)" fontSize="8">
            {s.sub}
          </text>
          {i < arr.length - 1 && (
            <path
              d={`M ${s.x + 52} 76 L ${s.x + 60} 76`}
              fill="none" stroke="var(--pitch-primary-main)" strokeWidth="1.5"
              markerEnd="url(#arrowBlue)"
            />
          )}
        </g>
      ))}

      {/* Discovery note */}
      <text x="560" y="118" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">
        Also runs: Discovery (ripgrep scan → LLM refine → backlog merge)
      </text>
      {/* Bedrock note */}
      <rect x="398" y="132" width="324" height="28" rx="6"
        fill="var(--pitch-secondary-lighter)" stroke="var(--pitch-secondary-light)" strokeWidth="1" />
      <text x="560" y="151" textAnchor="middle" fill="var(--pitch-secondary-darker)" fontSize="10" fontWeight="600">
        AWS Bedrock — Claude 3.7 Sonnet (extended thinking + tool use)
      </text>

      {/* ── BOTTOM ROW: Backlog + GitHub ── */}
      <rect x="384" y="192" width="148" height="104" rx="8"
        fill="url(#pitchBoxGrad)" stroke="var(--pitch-grey-400)" strokeWidth="1.5" />
      <text x="458" y="220" textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11" fontWeight="700">Backlog (disk)</text>
      <text x="458" y="238" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">backlog.json</text>
      <text x="458" y="254" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">worker_runs.jsonl</text>
      <text x="458" y="270" textAnchor="middle" fill="var(--pitch-icon)" fontSize="8">content-hash dedup</text>
      <text x="458" y="284" textAnchor="middle" fill="var(--pitch-icon)" fontSize="8">per-task run history</text>

      <rect x="548" y="192" width="188" height="104" rx="8"
        fill="url(#pitchBoxGrad)" stroke="var(--pitch-secondary-light)" strokeWidth="1.5" />
      <text x="642" y="220" textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11" fontWeight="700">GitHub</text>
      <text x="642" y="238" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">Feature branch per task</text>
      <text x="642" y="254" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="9">PR with diff + checklist</text>
      <text x="642" y="270" textAnchor="middle" fill="var(--pitch-secondary-darker)" fontSize="9" fontWeight="600">Human review required</text>
      <text x="642" y="286" textAnchor="middle" fill="var(--pitch-icon)" fontSize="8">never auto-merged</text>

      {/* ── Connectors ── */}
      {/* Dashboard → FastAPI */}
      <path d="M 144 54 L 192 90" fill="none" stroke="var(--pitch-grey-400)" strokeWidth="1.5" markerEnd="url(#arrowHead)" />
      {/* CLI → FastAPI */}
      <path d="M 144 126 L 192 106" fill="none" stroke="var(--pitch-grey-400)" strokeWidth="1.5" markerEnd="url(#arrowHead)" />
      {/* FastAPI → LangGraph */}
      <path d="M 336 90 L 384 90" fill="none" stroke="var(--pitch-primary-main)" strokeWidth="2" markerEnd="url(#arrowBlue)" />
      {/* LangGraph → Backlog */}
      <path d="M 458 170 L 458 192" fill="none" stroke="var(--pitch-grey-400)" strokeWidth="1.5" markerEnd="url(#arrowHead)" />
      {/* LangGraph → GitHub */}
      <path d="M 692 170 L 692 192" fill="none" stroke="var(--pitch-secondary-main)" strokeWidth="1.5" markerEnd="url(#arrowHead)" />
      {/* FastAPI → Backlog (read) */}
      <path d="M 264 128 L 264 240 L 384 240" fill="none" stroke="var(--pitch-grey-300)" strokeWidth="1.2" strokeDasharray="4 3" markerEnd="url(#arrowHead)" />
    </svg>
  )
}

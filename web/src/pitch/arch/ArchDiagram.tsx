/**
 * Static architecture diagram for the pitch deck (brand colors via CSS vars on parent).
 */
export function ArchDiagram() {
  return (
    <svg
      viewBox="0 0 720 280"
      className="mx-auto w-full max-w-3xl"
      role="img"
      aria-label="System diagram: browser dashboard and CLI to FastAPI, LangGraph worker and discovery, backlog files, GitHub and Bedrock"
    >
      <title>Legacy Modernizer architecture</title>
      <defs>
        <linearGradient id="pitchBoxGrad" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="var(--pitch-grey-100, #f2f4f8)" />
          <stop offset="100%" stopColor="#fff" />
        </linearGradient>
      </defs>
      <rect x="0" y="0" width="720" height="280" fill="var(--pitch-canvas, #f8f9fc)" rx="8" />

      {/* Clients */}
      <rect x="24" y="32" width="140" height="56" rx="6" fill="url(#pitchBoxGrad)" stroke="var(--pitch-grey-300)" strokeWidth="2" />
      <text x="94" y="58" textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="13" fontWeight="600">
        Dashboard
      </text>
      <text x="94" y="76" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="11">
        Vite / React
      </text>

      <rect x="24" y="108" width="140" height="56" rx="6" fill="url(#pitchBoxGrad)" stroke="var(--pitch-grey-300)" strokeWidth="2" />
      <text x="94" y="134" textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="13" fontWeight="600">
        CLI / cron
      </text>
      <text x="94" y="152" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="11">
        modernize *
      </text>

      {/* API */}
      <rect x="220" y="60" width="160" height="88" rx="8" fill="var(--pitch-primary-lighter)" stroke="var(--pitch-primary-main)" strokeWidth="2" />
      <text x="300" y="92" textAnchor="middle" fill="var(--pitch-primary-darker)" fontSize="14" fontWeight="700">
        FastAPI
      </text>
      <text x="300" y="112" textAnchor="middle" fill="var(--pitch-primary-dark)" fontSize="11">
        web_server.py
      </text>
      <text x="300" y="130" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="10">
        /api/dashboard
      </text>

      {/* LangGraph */}
      <rect x="436" y="24" width="260" height="100" rx="8" fill="url(#pitchBoxGrad)" stroke="var(--pitch-primary-light)" strokeWidth="2" />
      <text x="566" y="52" textAnchor="middle" fill="var(--pitch-primary-darker)" fontSize="14" fontWeight="700">
        LangGraph
      </text>
      <text x="566" y="72" textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="11">
        Discovery · Worker
      </text>
      <text x="566" y="92" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="10">
        Analyst → Architect → Engineer
      </text>
      <text x="566" y="110" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="10">
        Bedrock (optional LLM steps)
      </text>

      {/* Stores */}
      <rect x="436" y="148" width="120" height="100" rx="8" fill="url(#pitchBoxGrad)" stroke="var(--pitch-grey-400)" strokeWidth="2" />
      <text x="496" y="182" textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="12" fontWeight="600">
        Backlog
      </text>
      <text x="496" y="202" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="10">
        backlog.json
      </text>
      <text x="496" y="222" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="10">
        worker_runs.jsonl
      </text>

      <rect x="576" y="148" width="120" height="100" rx="8" fill="url(#pitchBoxGrad)" stroke="var(--pitch-secondary-light)" strokeWidth="2" />
      <text x="636" y="182" textAnchor="middle" fill="var(--pitch-text-primary)" fontSize="12" fontWeight="600">
        GitHub
      </text>
      <text x="636" y="202" textAnchor="middle" fill="var(--pitch-text-secondary)" fontSize="10">
        Branch / PR
      </text>

      {/* Connectors */}
      <path d="M 164 60 L 210 60 L 210 104 L 220 104" fill="none" stroke="var(--pitch-primary-light)" strokeWidth="2" />
      <path d="M 164 136 L 200 136 L 200 120 L 220 120" fill="none" stroke="var(--pitch-primary-light)" strokeWidth="2" />
      <path d="M 380 104 L 408 104 L 408 74 L 436 74" fill="none" stroke="var(--pitch-primary-main)" strokeWidth="2" />
      <path d="M 380 120 L 420 120 L 420 198 L 436 198" fill="none" stroke="var(--pitch-grey-500)" strokeWidth="2" />
      <path d="M 556 124 L 576 124" fill="none" stroke="var(--pitch-grey-400)" strokeWidth="2" />
    </svg>
  )
}

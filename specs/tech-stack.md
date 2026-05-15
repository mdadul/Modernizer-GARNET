# Tech Stack — Legacy Modernizer (GARNET)

## Backend

| Layer | Choice | Reason |
|-------|--------|--------|
| Language | Python 3.11+ | Ecosystem fit for LLM tooling; type hints enforced via ruff |
| Package layout | src-layout (`src/legacy_modernizer/`) | Clean import separation between source and tests |
| HTTP framework | FastAPI + uvicorn | Async-capable; SSE streaming for job progress; OpenAPI docs free |
| Config | pydantic-settings + `.env` | Single source of truth for all env vars; validated at startup |
| Linter | ruff (line 100, E/F/I/UP, py311) | Fast; replaces flake8 + isort |
| Tests | pytest | No special env required; LLM calls are mocked |

## Orchestration

| Layer | Choice | Reason |
|-------|--------|--------|
| Graph engine | LangGraph (`StateGraph(dict)`) | Clear node/edge model; checkpointing optional later |
| State convention | `dict` (untyped) | Passed through every node; nodes return partial updates, never mutate in place |
| Agent framework | LangChain `create_agent` with middleware stacks | Composable middleware per role (retry, summarization, context editing, tool retry) |

### LangGraph pipelines

- **Discovery** (`graphs/discovery.py`): `pattern_scan → intent_discover → refine → merge_write`
- **Worker** (`graphs/worker.py`): `pick → impact_gate → supervisor → code_review → pr → validate → notify → finalize`
- **Supervisor** (`graphs/supervisor.py`): coordinates Planner / Analyst / Architect / Engineer as tools

### Middleware stack (per `docs/middleware.md`)

All agents: `ModelRetryMiddleware` + `ModelCallLimitMiddleware`

| Role | Extra middleware |
|------|-----------------|
| Planner, Engineer | `SummarizationMiddleware` (60k tokens / 50 messages) |
| Engineer | `ContextEditingMiddleware` + `ToolRetryMiddleware` |
| Architect | `TodoListMiddleware` |

## LLM / AI

| Layer | Choice | Reason |
|-------|--------|--------|
| Provider | AWS Bedrock (`ChatBedrockConverse` via `langchain-aws`) | Org preference; no data leaves AWS boundary |
| Models (default) | Engineer/Architect → `claude-sonnet-4-6`; Planner/Analyst → `claude-sonnet-4-5`; Discovery → `claude-haiku-4-5` | Cost/capability tradeoff per role |
| Model override | `BEDROCK_MODEL_ID` env var → profile role fields → profile default | Three-level resolution; global override wins |
| Tracing | LangSmith (opt-in via `LANGSMITH_TRACING=true`) | Full agent trace visibility without coupling to runtime |

## Frontend

| Layer | Choice |
|-------|--------|
| Framework | React 18 + TypeScript |
| Build tool | Vite (dev proxies `/api` to backend on 8765) |
| Styling | Tailwind CSS + shadcn/ui |
| Notifications | Sonner toasts |
| State | React component state + fetch/SSE |

Features: `agent`, `analysis`, `board`, `overview`, `patterns`, `repos`, `terminal` (under `web/src/features/`)

## Persistence

| Artifact | Default | Optional |
|----------|---------|----------|
| Backlog / tasks | `backlog.json` on a dedicated state branch | SQLite (`backlog.sqlite`, WAL mode) |
| Run audit | `worker_runs.jsonl` | `worker_runs` table in SQLite |
| Dashboard repo catalog | `web_repos.json` under `MODERNIZER_WEB_DATA` (default `.modernizer/`) | — |
| Per-repo config | YAML profile (`data/profiles/*.yaml`) | — |

No network database required for MVP. PostgreSQL only when multi-host concurrency or central analytics demand it.

## Integrations

| Integration | Status | Notes |
|-------------|--------|-------|
| GitHub REST / `gh` CLI | Required | Branch creation, PR opening, review comment replies |
| Linear GraphQL | Optional | Issue creation/linking from worker |
| Slack | Disabled by default | Integration code exists; `slack.enabled: true` in profile to activate |
| GitHub Webhooks | Optional | `POST /api/github/webhook` (HMAC-signed) to enqueue `pr_review` jobs |

## Code scanning

- Primary: **ripgrep** (`rg`) — fast regex over files
- Fallback: Python `re` scan when `rg` is unavailable
- Pattern configuration: `scanner.patterns` in profile YAML

## Deployment

- **Default**: `modernize-web` (FastAPI) + Vite SPA on the same host that has filesystem access to the target repo checkout
- **Optional CI**: GitHub Actions calling `modernizer-run-web-job` or `curl` against the running server
- **No Docker required** for the agent itself; Docker optional for running validation commands (e.g., PHPUnit) inside profile recipes

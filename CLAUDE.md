# Legacy Modernizer — Claude Code Instructions

## Project Overview

Legacy Modernizer (codename GARNET) is a self-hosted AI platform that discovers and modernizes legacy code across multiple git repositories. It runs a four-phase pipeline: **Discover → Govern → Worker → PR validation**, coordinated through LangGraph state machines and LangChain agents backed by Amazon Bedrock (Claude).

## Tech Stack

- **Python 3.11+**, src-layout (`src/legacy_modernizer/`)
- **LangGraph** — `StateGraph(dict)` for Discover and Worker pipelines
- **LangChain** — `create_agent` with middleware stacks for all subagents
- **Amazon Bedrock** — `ChatBedrockConverse` via `langchain-aws`; Claude models
- **FastAPI + uvicorn** — HTTP API on port 8765
- **React + Vite + TypeScript + Tailwind + shadcn/ui** — frontend in `web/`
- **pydantic-settings** — config from `.env` / environment variables
- **ruff** — linter (line length 100, rules E/F/I/UP, target py311)
- **pytest** — test runner, no special env required

## Development Commands

```bash
make setup        # create venv + pip install -e ".[dev]" + npm install
make dev          # start backend on http://127.0.0.1:8765
make dev-web      # start Vite frontend on http://localhost:5173
make test         # run all tests (Python + web)
make test-python  # pytest tests/ -v
make lint         # ruff + ESLint
make verify       # lint + test
```

Frontend proxies `/api` to the backend. Both must run simultaneously for full UI.

## Directory Layout

```
src/legacy_modernizer/
  api/            FastAPI routers (routes/agent, discovery, repos, jobs, worker, webhooks, health)
  backlog/        Persistence (Finding, BacklogTask, BacklogEnvelope, JsonBacklogStore)
  core/           Settings, exceptions, path helpers
  graphs/         LangGraph pipelines (worker.py, discovery.py, supervisor.py)
    agents/       discovery_agent, intent_discovery_agent
    subagents/    planner, analyst, architect, engineer, code_reviewer
  integrations/   bedrock_client, anthropic_client, github_client, gh_cli, slack_client, linear
  services/       agent_jobs, orchestration, prioritizer, guardrails, impact, preflight, ...
  tools/          agent_tools (make_analysis_tools, make_engineer_tools), tool_executor
  schemas/        Request/response Pydantic schemas (agent.py, repo.py)
  registry/       Multi-repo manifest (RegistryRepoEntry, RegistryFile)
  profile.py      RepoProfile — top-level per-repo YAML config
  scanner.py      scan_repo (ripgrep + Python fallback), default_patterns
  main.py         FastAPI app factory + uvicorn entrypoint
web/src/
  features/       agent, analysis, board, overview, patterns, repos, terminal
  api/            client.ts, schemas.ts
tests/            pytest suite (18 files)
docs/             platform-overview, developer-guide, middleware, design-patterns
specs/            dated feature specs (plan.md, requirements.md, validation.md)
data/profiles/    example profile YAMLs
```

## Architecture Rules

### LangGraph State

- State type is `dict` — untyped, passed through every node
- Node functions spread state and return partial updates: `{**state, key: value}`
- Never mutate state in place; always return a new dict

### Subagent Pattern

Every subagent (`subagents/*.py`) must:
1. Define a module-level `SYSTEM` string constant
2. Expose a single public `run_<name>(task, context, profile, ...)` function
3. Return a plain `dict`
4. Call `invoke_llm_json_with_middleware` (preferred) or `invoke_llm_json_with_tools` (fallback)
5. Pass results through `maybe_repair_llm_json` before parsing
6. Validate output via the matching Pydantic schema in `subagent_schemas.py`

### LLM Invocation Hierarchy (`graphs/llm_utils.py`)

| Helper | Use case |
|---|---|
| `invoke_llm_json` | Single-turn, no tools, returns parsed JSON |
| `invoke_llm_json_with_middleware` | Primary path — `create_agent` with full middleware stack |
| `invoke_llm_json_with_tools` | Legacy fallback with `ToolExecutor` loop |
| `invoke_llm_json_with_builtin_tools` | Native bash + text_editor via `AnthropicBedrockClient` |

### Middleware Stack (per `docs/middleware.md`)

All agents get: `ModelRetryMiddleware` + `ModelCallLimitMiddleware`

Additional per role:
- **Planner, Engineer**: `SummarizationMiddleware` (trigger at 60k tokens or 50 messages)
- **Engineer**: `ContextEditingMiddleware` + `ToolRetryMiddleware`
- **Architect**: `TodoListMiddleware`

Never add middleware to a role without updating `docs/middleware.md`.

### Tools

- Built with `make_analysis_tools(repo_root, profile)` and `make_engineer_tools(repo_root, profile)` in `tools/agent_tools.py`
- Tool inputs are typed Pydantic `BaseModel` subclasses
- Tools close over `repo_root` and `profile`; do not accept them as parameters

### Guardrails

- All file writes call `assert_write_path_allowed(rel_path, profile.guardrails)` first
- All user-facing LLM prompts go through `_guardrail_user_prompt()` (clamp + redact)
- `dry_run=True` with `run_llm_in_dry_run=False` short-circuits all Bedrock calls

### Model Selection

`get_role_model_id(profile, role)` resolution order:
1. `BEDROCK_MODEL_ID` env var (global override)
2. `profile.bedrock.<role>_model_id`
3. `profile.bedrock.model_id`

Default models: engineer/architect → `claude-sonnet-4-6`, planner/analyst → `claude-sonnet-4-5`, discovery → `claude-haiku-4-5`.

## Key Files to Know

| File | What it does |
|---|---|
| `profile.py` | All per-repo configuration — patterns, guardrails, model IDs, GitHub, Slack, orchestration |
| `backlog/models.py` | Core data types: `Finding`, `BacklogTask`, `WorkerRunRecord` |
| `graphs/worker.py` | 10-node Worker pipeline: pick → impact_gate → supervisor → code_review → pr → validate → notify → finalize |
| `graphs/discovery.py` | 4-node Discovery pipeline: pattern_scan → intent_discover → refine → merge_write |
| `graphs/supervisor.py` | Coordinator agent wrapping planner/analyst/architect/engineer as tools |
| `graphs/llm_utils.py` | All LLM invocation helpers; single source of truth for agent execution |
| `services/agent_jobs.py` | SSE job streaming, concurrency semaphore, in-memory job registry |
| `services/guardrails.py` | Path safety, secret redaction, text clamping |
| `core/config.py` | `Settings` — all env vars via pydantic-settings |

## Naming Conventions

- LangGraph node functions: `_node_name` (private, descriptive)
- Conditional edge routers: `_route_after_<node>`
- Services: noun-based (`prioritizer.py`, `guardrails.py`, `preflight.py`)
- Subagents: agent-description-based (`analyst.py`, `planner.py`)

## Configuration

Copy `.env.example` to `.env`. Required:
```
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
```

Optional:
```
BEDROCK_MODEL_ID=...              # overrides all per-role model IDs
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=...
LANGSMITH_PROJECT=legacy-modernizer
MODERNIZER_MAX_CONCURRENT_JOBS=2  # default 2
```

Per-repo config lives in a YAML file loaded as `RepoProfile`. See `data/profiles/example-php.yaml`.

## Testing

```bash
make test-python   # all pytest tests; LLM calls are stubbed
make lint-python   # ruff check src tests
```

Tests live in `tests/`. No live AWS credentials needed — Bedrock calls are mocked. Add tests alongside any new graph node, service function, or tool.

## Documentation

- `docs/platform-overview.md` — end-to-end architecture
- `docs/DEVELOPER_GUIDE.md` — setup, adding new patterns, extending the pipeline
- `docs/middleware.md` — middleware decisions and rationale per role
- `docs/design-patterns.md` — agentic design pattern decisions (Google Cloud taxonomy)
- `specs/` — dated feature specs: `plan.md`, `requirements.md`, `validation.md`

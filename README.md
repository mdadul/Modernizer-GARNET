# Legacy Modernizer

A profile-driven AI agent that **discovers, plans, and modernizes code** across many repositories — running a full Governance → Discover → Worker → Pull Request pipeline, with a web dashboard for control and monitoring.

Each repo has its own YAML profile, optional pattern docs, backlog, and optional autonomous scheduling. All LLM steps use **AWS Bedrock** (Claude via `langchain-aws`). Slack integration exists but is off by default.

<img width="1666" height="1001" alt="dashboard screenshot" src="https://github.com/user-attachments/assets/883c1e33-8e24-4c03-a6b0-ca9672b193a1" />

Read **[docs/platform-overview.md](docs/platform-overview.md)** for the full multi-repo flow, monthly discovery, governance checklist, queue/cron, and PR-comment loop details.

---

## Quick start

### 1. Install

```bash
git clone <repo>
cd legacy-moderizer
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Configure AWS Bedrock

Create a `.env` file (copy from `.env.example`):

```bash
cp .env.example .env
```

Minimum required:

```bash
# .env
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=your-access-key-id
AWS_SECRET_ACCESS_KEY=your-secret-access-key
```

> **Note:** You must also enable model access in the [AWS Bedrock console](https://console.aws.amazon.com/bedrock/) → **Model access** for the model you intend to use (default: Claude 3.5 Sonnet).

If you use an IAM role, instance profile, or AWS SSO, omit the key/secret — boto3 picks up credentials automatically.

Optional overrides:

| Variable | Purpose | Default |
|---|---|---|
| `AWS_REGION` | Bedrock region | — (required) |
| `AWS_ACCESS_KEY_ID` | Static credentials | boto3 chain |
| `AWS_SECRET_ACCESS_KEY` | Static credentials | boto3 chain |
| `AWS_SESSION_TOKEN` | Temporary credentials | — |
| `BEDROCK_MODEL_ID` | Override model from profile | `profile.bedrock.model_id` |

### 3. Start the backend

```bash
source .venv/bin/activate
dotenv run modernize-web        # if using .env file
# or
AWS_REGION=us-east-1 modernize-web   # inline
```

API listens at `http://127.0.0.1:8765`. OpenAPI docs: [http://127.0.0.1:8765/docs](http://127.0.0.1:8765/docs).

### 4. Start the frontend

```bash
cd web && npm install && npm run dev
```

Dashboard at [http://localhost:5173](http://localhost:5173). Vite proxies `/api` to the backend. A **502** on `/api/…` means the backend is not running.

---

## How the pipeline works

```
Governance  →  Discover  →  Worker  →  Pull Request
(optional)
```

| Phase | What it does |
|---|---|
| **Governance** | Generates a Markdown policy report (Dos & Don'ts, per-pattern guidance) and writes it to the configured output path |
| **Discover** | Scans the codebase with ripgrep, refines findings with LLM, and adds modernization tasks to the backlog |
| **Worker** | Picks the highest-priority queued task, runs Planner → Analyst → Architect → Engineer, and commits the changes |
| **Pull Request** | Opens a GitHub PR with the committed changes |

Use **Start first cycle** in the Agent tab to run all phases in sequence. Use **Dry run** to preview without writing files or creating PRs.

---

## Dashboard walkthrough

1. **Add a repo** — paste a GitHub URL or a local path. The API clones the repo and generates a starter `profile.yaml`.
2. **Patterns tab** — add your modernization guidance (what to change, what to avoid, target stack).
3. **Analysis tab** — run a live scan to preview what the agent would find. Accept findings to populate the backlog.
4. **Agent tab** — check preflight, save settings, then click **Start first cycle**. Watch the pipeline progress live.
5. **Board tab** — track tasks across Queued → In Progress → Done → Error.

**Autonomous scheduling:** enable the "Auto-schedule" toggle in the Agent tab to have the server run discover + worker cycles automatically on a configurable interval, respecting daily/weekly quotas.

---

## Environment variables

### Required for LLM steps

| Variable | Description |
|---|---|
| `AWS_REGION` | AWS region with Bedrock access (e.g. `us-east-1`) |

### Optional / overrides

| Variable | Description |
|---|---|
| `BEDROCK_MODEL_ID` | Override the Bedrock model from the repo profile |
| `GITHUB_TOKEN` | For cloning private repos and creating PRs |
| `MODERNIZER_WEB_ROOT` | Absolute root; all repo paths must resolve under it (use in production) |
| `MODERNIZER_WEB_DATA` | Where repo registrations are stored (default: `<cwd>/.modernizer/`) |
| `MODERNIZER_WEB_DIST` | Absolute path to `web/dist` — serves built UI from the API process |
| `MODERNIZER_WEB_HOST` | API bind address (default: `127.0.0.1`) |
| `MODERNIZER_WEB_PORT` | API port (default: `8765`) |

### LangSmith tracing (optional)

LLM agent calls are instrumented with [`langsmith.traceable`](https://docs.smith.langchain.com/). Tracing is fully opt-in and silent when disabled.

| Variable | Description |
|---|---|
| `LANGSMITH_API_KEY` | Your LangSmith API key |
| `LANGSMITH_TRACING` | Set to `true` to enable tracing |
| `LANGSMITH_PROJECT` | Project name in LangSmith (default: `legacy-modernizer`) |

When enabled, the startup log confirms:

```
INFO legacy_modernizer.web_server LangSmith tracing ENABLED — project='legacy-modernizer'
```

---

## HTTP automation

Run a job against a running server without the UI:

```bash
modernizer-run-web-job \
  --base-url http://127.0.0.1:8765 \
  --repo-id <dashboard-repo-uuid> \
  --kind run_cycle
```

Or with `curl`:

```bash
curl -X POST http://127.0.0.1:8765/api/dashboard/repos/<id>/agent-jobs \
  -H "Content-Type: application/json" \
  -d '{"kind": "run_cycle", "dry_run": false}'
```

See [docs/platform-overview.md](docs/platform-overview.md) for all endpoint details. Re-queue stuck `in_progress` tasks from the Agent tab or:

```bash
curl -X POST http://127.0.0.1:8765/api/dashboard/repos/<id>/recover-stale \
  -H "Content-Type: application/json" \
  -d '{"older_than_minutes": 90}'
```

GitHub Actions integration: [docs/deployment.md](docs/deployment.md) and [docs/snippets/gha-trigger-agent-job.yml](docs/snippets/gha-trigger-agent-job.yml).

---

## Project layout

```
src/legacy_modernizer/     # Python package (import root)
  graphs/                  # LangGraph pipelines (worker, discovery)
  graphs/subagents/        # Planner, Analyst, Architect, Engineer, Governance
  integrations/            # Bedrock client, GitHub, Slack
  tools/                   # Agent tools (search_code, find_symbol, etc.)
  backlog/                 # Task store and recovery
  dashboard/               # FastAPI routes + services for the web UI
  services/                # Preflight, guardrails, governance checklist
  web_server.py            # FastAPI app entrypoint

web/                       # Vite + React dashboard (Tailwind + shadcn/ui)
data/profiles/             # Example per-repo YAML profiles
data/registry.example.yaml # Multi-repo manifest template
tests/                     # Pytest test suite
docs/                      # Platform overview, deployment guides
```

The backend uses a **src layout** — all code lives under `src/` so tests and the installed wheel resolve the same package. The PyPI project name is `legacy-modernizer` (hyphen); Python imports use `legacy_modernizer` (underscore).

---

## Running tests

```bash
source .venv/bin/activate
python -m pytest
```

---

## Persistence

Registered repos and settings are stored under `MODERNIZER_WEB_DATA` (default: `<cwd>/.modernizer/`). Add `.modernizer/` to `.gitignore` to avoid committing local state.

# Modernizer-GARNET — Developer Guide

> A comprehensive guide to understanding and working with this codebase.

---

## Table of Contents

1. [What Is This App?](#1-what-is-this-app)
2. [High-Level Architecture](#2-high-level-architecture)
3. [Pipeline Flow: End-to-End](#3-pipeline-flow-end-to-end)
4. [Agent System (LangGraph + Bedrock)](#4-agent-system-langgraph--bedrock)
5. [Storage & Data Layer](#5-storage--data-layer)
6. [API Layer (FastAPI)](#6-api-layer-fastapi)
7. [Integrations](#7-integrations)
8. [Web Dashboard (React + Vite)](#8-web-dashboard-react--vite)
9. [Configuration System (Profile YAML)](#9-configuration-system-profile-yaml)
10. [Registry & Multi-Repo Management](#10-registry--multi-repo-management)
11. [Autonomous Scheduler](#11-autonomous-scheduler)
12. [Security & Guardrails](#12-security--guardrails)
13. [Getting Started (Local Development)](#13-getting-started-local-development)
14. [Project Layout Reference](#14-project-layout-reference)
15. [Key Files to Read First](#15-key-files-to-read-first)
16. [Testing](#16-testing)
17. [Deployment Options](#17-deployment-options)

---

## 1. What Is This App?

Modernizer-GARNET is an **AI-powered legacy code modernization platform**. It automatically:

1. **Scans** repositories for legacy patterns (e.g., deprecated PHP functions, outdated APIs)
2. **Prioritizes** findings into a backlog of tasks
3. **Generates code fixes** using AWS Bedrock LLMs (Claude) via a multi-subagent pipeline
4. **Opens pull requests** on GitHub with the proposed changes
5. **Notifies** teams via Slack

It's designed to run as a **self-hosted server** (single machine) with a web dashboard for managing multiple repositories. Think of it as an autonomous code modernization agent that works through your backlog while you sleep.

---

## 2. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Web Dashboard                           │
│                    (React + Vite, port 5173)                    │
└──────────────────────────┬──────────────────────────────────────┘
                           │ HTTP (REST + SSE)
┌──────────────────────────▼──────────────────────────────────────┐
│                      FastAPI Server (port 8765)                 │
│  ┌──────────┐  ┌──────────┐  ┌───────────┐  ┌──────────────┐   │
│  │ Dashboard │  │  Worker  │  │ Discovery │  │   Webhooks   │   │
│  │   CRUD    │  │   API    │  │    API    │  │  (GitHub PR) │   │
│  └──────────┘  └──────────┘  └───────────┘  └──────────────┘   │
└──────────────────────────┬──────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│                      Services Layer                             │
│  ┌─────────────┐  ┌──────────────┐  ┌────────────────────────┐  │
│  │ Agent Jobs   │  │ Orchestration│  │ Autonomous Scheduler   │  │
│  │ (ThreadPool) │  │   (Quotas)   │  │ (background polling)   │  │
│  └─────────────┘  └──────────────┘  └────────────────────────┘  │
└──────────────────────────┬──────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│                     LangGraph Pipelines                         │
│  ┌────────────────┐  ┌───────────────────────────────────────┐  │
│  │   Discovery    │  │              Worker                    │  │
│  │ scan→refine→   │  │ pick→impact→planner→analyst→architect │  │
│  │ merge backlog  │  │ →engineer→apply→PR→validate→notify    │  │
│  └────────────────┘  └───────────────────────────────────────┘  │
└──────────────────────────┬──────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│                     Integrations                                │
│  ┌──────────┐  ┌───────────────┐  ┌───────┐  ┌──────────────┐  │
│  │  Bedrock │  │ GitHub Client │  │ Slack  │  │  Ripgrep     │  │
│  │  (Claude)│  │ (REST + gh)   │  │ Notify │  │  (impact)    │  │
│  └──────────┘  └───────────────┘  └───────┘  └──────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│                     Storage (JSON files)                        │
│  .modernizer/web_repos.json   (repo catalog)                   │
│  data/processed/backlog.json  (per-repo backlog)                │
│  data/processed/worker_runs.jsonl  (run history)                │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3. Pipeline Flow: End-to-End

The platform operates as a **four-stage pipeline**. Each stage can run independently or chained via `run_cycle`.

### Stage 1: Governance Checklist
- **What**: Generates a markdown checklist of coding standards and migration rules for a repository.
- **How**: If LLM is enabled (`agents.governance_llm_enabled`), sends repo context to Bedrock; otherwise uses a static template.
- **Code**: `services/governance_checklist.py`, `graphs/agents/governance_agent.py`
- **Output**: A `.md` file used by downstream agents as context.

### Stage 2: Discovery (Scan + Refine)
- **What**: Finds legacy patterns in the codebase.
- **How**:
  1. **Regex Scan** (`scanner.py`): Walks files matching profile `patterns[].include_globs`, applies regex, emits `Finding` objects.
  2. **LLM Refinement** (optional, `graphs/agents/discovery_agent.py`): Sends batched findings to Bedrock for reranking and deduplication.
  3. **Merge** (`backlog/json_store.py`): Deduplicates findings by `snippet_hash` and merges into the backlog as `BacklogTask` entries with status `queued`.
- **Code**: `graphs/discovery.py` (LangGraph state machine)
- **Output**: Updated `backlog.json` with new tasks.

### Stage 3: Worker (Plan → Analyze → Fix → PR)
- **What**: Picks one queued task from the backlog and produces a code fix + pull request.
- **How** (multi-subagent pipeline inside `graphs/worker.py`):
  1. **Pick Task**: Selects the next `queued` task (respects `collection_month`/`target_week` filters).
  2. **Impact Gate**: Runs ripgrep to measure blast radius (callers, critical paths). Blocks if thresholds exceeded.
  3. **Planner** (optional): Uses tool-use to explore the codebase (reads files, searches code) and maps the full scope.
  4. **Analyst**: Reviews the finding with tool-use, assigns risk score, can veto (`no_go`).
  5. **Architect**: Produces a structured plan (files to touch, subtasks, test strategy, rollback notes).
  6. **Engineer**: Generates actual code changes (`file_changes` with full file bodies), with linter feedback loops.
  7. **Apply & PR**: Creates git branch, writes files, commits, pushes, opens PR (draft or ready).
  8. **Validate**: Runs validation steps from profile (e.g., `php -l`, `composer test`).
  9. **Notify**: Posts to Slack if configured.
  10. **Finalize**: Updates task status in backlog (`done` or `failed`), writes to runs log.
- **Code**: `graphs/worker.py`, `graphs/subagents/`
- **Output**: GitHub PR + updated backlog.

### Stage 4: PR Review Sweep (Optional)
- **What**: Reads review comments on open PRs and auto-replies.
- **Code**: `services/pr_review_sweep.py`
- **Status**: Stub in current version.

### Combined: `run_cycle`
Runs governance → discovery → worker in sequence. This is what the autonomous scheduler uses.

---

## 4. Agent System (LangGraph + Bedrock)

### LLM Provider
- **AWS Bedrock** with Claude (default: `us.anthropic.claude-3-7-sonnet-20250219-v1:0`)
- Configured via profile YAML `bedrock.model_id` and `bedrock.region`
- Extended thinking support (`bedrock.thinking.enabled`, `bedrock.thinking.budget_tokens`)
- Client: `integrations/bedrock_client.py` wrapping `langchain-aws`'s `ChatBedrockConverse`

### Graph Architecture (LangGraph)
Two main graphs built with LangGraph's `StateGraph`:

| Graph | File | Nodes |
|-------|------|-------|
| **Discovery** | `graphs/discovery.py` | scan → refine (LLM) → merge |
| **Worker** | `graphs/worker.py` | pick → impact_gate → planner → analyst → architect → engineer → apply_and_pr → validate → notify → finalize |

### Subagents (Inside Worker)
Located in `graphs/subagents/`. Each is a function that builds an LLM prompt, calls Bedrock, and parses structured output:

| Subagent | File | Role | Can Use Tools? |
|----------|------|------|----------------|
| **Planner** | `planner.py` | Maps codebase scope before analysis | Yes (read_file, search_code, etc.) |
| **Analyst** | `analyst.py` | Risk assessment, go/no-go decision | Yes |
| **Architect** | `architect.py` | Structured fix plan (files, subtasks) | No |
| **Engineer** | `engineer.py` | Generates file changes, linter loops | Yes (run_linter) |

### Tool System
LLM agents can call 8 tools defined in `tools/agent_tools.py`:

| Tool | Description |
|------|-------------|
| `read_file` | Read file contents (capped at `max_repo_read_bytes`) |
| `read_file_range` | Read specific line range (max 300 lines) |
| `search_code` | Ripgrep pattern search with context lines |
| `list_files` | Directory listing with optional glob filter |
| `list_directory_tree` | Recursive tree view (max depth 5) |
| `find_imports` | Language-aware import/require search |
| `find_symbol` | Find function/class/method definitions |
| `run_linter` | Execute read-only linter commands (safety-blocked: rm, git, curl, sudo) |

Tool execution is managed by `tools/tool_executor.py` which enforces per-agent call caps (`subagents.max_tool_calls_per_agent`).

### Subagent Schemas
Pydantic models in `graphs/subagent_schemas.py` define structured LLM outputs:
- `AnalystPayload`: risk_score, go_recommendation, failure_modes, reasoning
- `ArchitectPayload`: files_to_touch, subtasks, test_strategy, rollback_notes
- `EngineerPayload`: file_changes (list of {path, body}), commit_message, summary

---

## 5. Storage & Data Layer

### Database: **No traditional database.** Everything is JSON files on disk.

The app uses a **JSON-file-based persistence** model (ADR-007 in technical design). This is intentional for single-node simplicity.

### Storage Locations

| What | Default Path | Format | Code |
|------|-------------|--------|------|
| **Repo Catalog** | `.modernizer/web_repos.json` | JSON | `services/store.py` |
| **Backlog** | `data/processed/backlog.json` (per repo) | JSON | `backlog/json_store.py` |
| **Run History** | `data/processed/worker_runs.jsonl` (per repo) | JSONL (append-only) | `backlog/json_store.py` |
| **Governance Docs** | `data/governance/<repo>.md` | Markdown | `services/governance_checklist.py` |
| **Profile Configs** | `data/profiles/<name>.yaml` | YAML | `profile.py` |
| **Registry** | `data/registry.yaml` | YAML | `registry/models.py` |

### Repo Catalog (`web_repos.json`)
- Managed by `services/store.py` → `RepoStore` singleton
- Thread-safe (uses `threading.Lock`)
- Schema: `schemas/repo.py` → `StoredRepo`
- Contains: repo metadata, paths, GitHub settings, agent config, quota counters, timestamps

### Backlog (`backlog.json`)
- Managed by `backlog/json_store.py` → `JsonBacklogStore`
- Schema: `backlog/models.py` → `BacklogEnvelope` containing `BacklogTask` list
- Each task has a status: `queued` → `in_progress` → `done` / `failed` / `skipped`
- Atomic writes (write to `.tmp` then rename)
- Merge-on-load: new findings are deduplicated against existing tasks by `snippet_hash`

### Run History (`worker_runs.jsonl`)
- Append-only JSONL file
- Each line: `WorkerRunRecord` (task_id, status, pr_url, error, timestamps)
- Used for audit trail and debugging

### Data Directory Resolution
- `MODERNIZER_WEB_DATA` env var → custom data directory
- Default: `.modernizer/` in the current working directory
- Per-repo backlog/runs paths are stored in the `StoredRepo` and can be overridden

### Recovery
- `backlog/recovery.py`: Recovers tasks stuck in `in_progress` (crash recovery)
- `services/recover_stale.py`: Re-queues tasks older than N minutes
- API endpoint: `POST /api/dashboard/repos/{repo_id}/recover-stale`

---

## 6. API Layer (FastAPI)

The backend is a **FastAPI** application (`main.py` → `create_app()`).

### Route Groups

| Prefix | File | Purpose |
|--------|------|---------|
| `/health` | `api/routes/health.py` | Health check + scheduler status |
| `/api/discover` | `api/routes/worker.py` | Direct discovery trigger |
| `/api/worker` | `api/routes/worker.py` | Direct worker trigger |
| `/api/run-cycle` | `api/routes/worker.py` | Combined governance+discover+worker |
| `/api/governance` | `api/routes/worker.py` | Generate governance checklist |
| `/api/registry` | `api/routes/worker.py` | Load registry file |
| `/api/dashboard/repos` | `api/routes/repos.py` | Repo CRUD |
| `/api/dashboard/repos/{id}/agent-jobs` | `api/routes/agent.py` | Start/poll agent jobs |
| `/api/dashboard/repos/{id}/analyze-*` | `api/routes/discovery.py` | Discovery streaming |
| `/api/dashboard/repos/{id}/backlog-board` | `api/routes/repos.py` | Backlog view |
| `/api/github/webhook` | `api/routes/webhooks.py` | GitHub webhook receiver |

### Job Execution Model
- Jobs run in a **thread pool** (max 2 concurrent, controlled by `threading.Semaphore`)
- Job lifecycle: `queued` → `running` → `completed` / `failed`
- Events streamed via **Server-Sent Events (SSE)** for real-time UI updates
- Code: `services/agent_jobs.py`

### Webhook Integration
- GitHub sends PR review/comment events to `/api/github/webhook`
- HMAC-SHA256 signature verification (`MODERNIZER_GITHUB_WEBHOOK_SECRET`)
- Auto-triggers `pr_review` jobs when matching events arrive

---

## 7. Integrations

### AWS Bedrock (`integrations/bedrock_client.py`)
- `BedrockClient` class wrapping LangChain's `ChatBedrockConverse`
- Multi-turn tool-use loop with configurable retry rounds (up to 12)
- Extended thinking support for Claude 3.7+
- Timeout: configurable via `guardrails.bedrock_timeout_sec` (default 120s)

### GitHub (`integrations/github_client.py` + `integrations/gh_cli.py`)
Two modes of GitHub interaction:
1. **REST API** (`GitHubClient`): Uses `httpx` with retry logic. Requires `GITHUB_TOKEN` env var.
2. **gh CLI** (`gh_cli.py`): Uses the `gh` command-line tool. Requires `gh auth login`. Set `github.use_gh_cli: true` in profile.

Operations: create PRs, push branches, request reviewers, post comments, reply to review threads.

### Slack (`integrations/slack_client.py`)
- Posts PR notifications via Incoming Webhook
- Webhook URL read from env var (configurable name, default `SLACK_WEBHOOK_URL`)
- Block Kit message format with PR link, validation status, draft indicator

### Git Operations
- Branch creation with collision detection (`graphs/agent_branch.py`)
- Configurable branch naming: `{branch_prefix}-{task_short}` or custom template
- Fetch/sync before branching (`github.sync_before_task`)
- Sync strategies: `ff-only`, `merge`, `rebase`

---

## 8. Web Dashboard (React + Vite)

The frontend is a **React + TypeScript** app in `web/`.

### Tech Stack
- **React 18+** with TypeScript
- **Vite** for dev server and bundling
- **Tailwind CSS** + **shadcn/ui** components
- **Vitest** for testing

### Key Frontend Files
```
web/src/
├── App.tsx              # Root component with routing
├── main.tsx             # Entry point
├── api/                 # HTTP client functions for backend
├── app/                 # App-level layout / providers
├── components/          # Shared UI components (shadcn)
├── features/            # Feature modules (repos, agents, etc.)
├── lib/                 # Utilities
└── pitch/               # Landing / marketing pages
```

### Dashboard Features
- **Repo Management**: Add repos (manual or import from GitHub URL), configure patterns, view backlog
- **Analysis Tab**: Run discovery scans, view findings in real-time via SSE
- **Agent Tab**: Start agent jobs (governance, discover, worker, run_cycle), monitor progress via SSE
- **Backlog Board**: View task statuses, recover stale tasks
- **Autonomous Scheduling**: Enable per-repo autonomous mode with configurable intervals and quotas

---

## 9. Configuration System (Profile YAML)

Each repository is configured via a **profile YAML file** (`data/profiles/<name>.yaml`). The profile schema is defined in `profile.py` → `RepoProfile`.

### Key Profile Sections

| Section | Purpose | Key Fields |
|---------|---------|------------|
| `patterns` | Legacy patterns to detect | `id`, `regex`, `include_globs`, `severity`, `modern_equivalent`, `migration_hints` |
| `bedrock` | LLM config | `region`, `model_id`, `max_tokens`, `thinking.enabled` |
| `github` | Git/PR settings | `base_branch`, `branch_prefix`, `use_gh_cli`, `repository` |
| `human_loop` | PR behavior | `publish_mode` (draft_pr/ready_pr/branch_only), `pr_reviewers` |
| `subagents` | Agent tuning | `enabled`, `analyst_veto_enabled`, `max_engineer_rounds`, `planner_enabled` |
| `agents` | Macro agents | `governance_llm_enabled`, `discovery_llm_enabled` |
| `guardrails` | Safety limits | `blocked_path_substrings`, `max_repo_read_bytes`, `max_patch_files_per_task` |
| `modernization` | Target state | `target_php`, `framework`, `principles`, `enforce_strict_types` |
| `policies` | Run policies | `dry_run`, `tasks_per_invocation`, `worker_collection_month` |
| `autonomy` | Preflight safety | `require_clean_worktree`, `git_fetch_before_pick` |
| `orchestration` | Rate limits | `max_discover_runs_per_day`, `max_worker_tasks_per_day` |
| `slack` | Notifications | `enabled`, `webhook_env_var` |
| `persistence` | Storage config | `backend` (json/sqlite), `backlog_path`, `runs_log_path` |
| `language_detection` | Language auto-detect | `auto_detect`, `override_language` |

### Example Profile
See `data/profiles/example-php.yaml` for a complete PHP modernization profile.

---

## 10. Registry & Multi-Repo Management

For managing multiple repositories at scale, use a **registry YAML** file (`data/registry.yaml`).

```yaml
version: 1
repos:
  - id: my-service
    enabled: true
    repo_root: /path/to/repo
    profile: profiles/my-service.yaml
    governance_output: governance/my-service.md
```

- Schema: `registry/models.py` → `RegistryFile`
- Path resolution: `registry/paths.py` → resolves relative paths against registry location
- API: `GET /api/registry` loads and returns the registry

The registry is the "fleet management" layer for running modernization across many repos.

---

## 11. Autonomous Scheduler

The autonomous scheduler (`services/autonomous_scheduler.py`) enables **unattended operation**.

### How It Works
1. A background thread polls every **45 seconds**.
2. For each repo with `agent_autonomous_enabled: true`:
   - Checks if `agent_interval_seconds` has elapsed since `agent_last_cycle_at`.
   - Checks for cooldown after failures (900s default after `agent_last_failed_at`).
   - Validates quotas (daily/weekly discover runs, worker tasks, PR reviews).
   - If all checks pass, starts a `run_cycle` job.
3. Jobs run in the shared thread pool (max 2 concurrent).

### Quota System
- Per-repo counters tracked in `StoredRepo`:
  - `agent_quota_discover_day`, `agent_quota_discover_week`
  - `agent_quota_worker_tasks_day`
  - `agent_quota_pr_review_day`
- Counters auto-reset on UTC day/week boundary.
- Limits configurable per-repo (dashboard) or per-profile (YAML).

---

## 12. Security & Guardrails

### Path Safety (`services/guardrails.py`)
- **Blocked paths**: Files matching `blocked_path_substrings` (`.env`, `.pem`, `credentials`, etc.) are refused for writes.
- **Write allowlist**: Optional `write_glob_allowlist` restricts which files agents can modify.
- **Workspace root lock**: `MODERNIZER_WEB_ROOT` restricts all file access to a directory subtree.
- **Path traversal prevention**: `assert_write_path_allowed()` blocks `..` traversal.

### LLM Safety
- **Prompt size cap**: `max_llm_user_chars` (default 56KB) truncates user portions of prompts.
- **Secret redaction**: `redact_secrets_in_text()` scrubs AWS keys, Slack tokens, PEM blocks before sending to LLM.
- **Tool call caps**: `max_tool_calls_per_task` (48) and `max_tool_calls_per_agent` (12) prevent runaway tool loops.
- **File size caps**: `max_engineer_file_bytes` (750KB) and `max_patch_files_per_task` (32) limit output scope.

### Engineer Safety (`tools/agent_tools.py`)
- `run_linter` tool blocks dangerous commands: `rm`, `git`, `curl`, `wget`, `sudo`, `chmod`, `kill`
- No pipes, redirects, or shell metacharacters allowed in linter commands
- Subprocess timeout enforcement

### GitHub Webhook Security
- HMAC-SHA256 signature verification on all incoming webhooks.

### Preflight Checks (`services/agent_preflight.py`)
- Clean worktree check (refuses to run with uncommitted changes)
- Git fetch before picking tasks
- Configurable via `autonomy` profile section

---

## 13. Getting Started (Local Development)

### Prerequisites
- **Python 3.11+**
- **Node.js 18+** (for web dashboard)
- **AWS credentials** with Bedrock access (for LLM features)
- **git** and optionally **gh** (GitHub CLI)
- **ripgrep** (`rg`) for code search (used by impact analysis and agent tools)

### Backend Setup

```bash
# Clone
git clone <repo-url> && cd Modernizer-GARNET

# Create virtual environment
python -m venv .venv
source .venv/bin/activate

# Install in dev mode
pip install -e ".[dev]"

# Configure environment
cp .env.example .env   # if exists, otherwise create manually
```

Required `.env` variables:
```env
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
# Optional:
GITHUB_TOKEN=ghp_...              # For REST API mode
SLACK_WEBHOOK_URL=https://...     # For Slack notifications
LANGSMITH_API_KEY=...             # For LangSmith tracing
LANGSMITH_TRACING=true
MODERNIZER_WEB_DATA=.modernizer   # Data directory (default: .modernizer)
```

Start the backend:
```bash
modernize-web
# → Server at http://127.0.0.1:8765
```

### Frontend Setup

```bash
cd web
npm install
npm run dev
# → Dashboard at http://localhost:5173
```

### First Run Workflow

1. Open the dashboard at `http://localhost:5173`
2. **Add a repo**: Click "Add Repo", enter repo root path and profile path (or import from GitHub URL)
3. **Configure patterns**: Edit your profile YAML with regex patterns to detect
4. **Run Governance**: Generate the governance checklist (Agent tab → Governance)
5. **Run Discovery**: Scan for legacy patterns (Agent tab → Discover or Analysis tab)
6. **Review Backlog**: Check the Board tab for queued tasks
7. **Run Worker**: Process a task (Agent tab → Worker or Run Cycle)
8. **Check PR**: Review the generated PR on GitHub

### Headless / CI Usage

```bash
# Start a job via HTTP
python -m legacy_modernizer.run_web_job \
    --base-url http://127.0.0.1:8765 \
    --repo-id <uuid> \
    --kind run_cycle

# Or with curl
curl -X POST http://127.0.0.1:8765/api/dashboard/repos/<id>/agent-jobs \
     -H 'Content-Type: application/json' \
     -d '{"kind": "run_cycle"}'
```

See `docs/snippets/gha-trigger-agent-job.yml` for a GitHub Actions example.

---

## 14. Project Layout Reference

```
├── pyproject.toml                  # Python package config, dependencies
├── src/legacy_modernizer/
│   ├── main.py                     # FastAPI app factory + uvicorn entry
│   ├── profile.py                  # RepoProfile Pydantic model (YAML schema)
│   ├── scanner.py                  # Regex pattern scanner
│   ├── run_web_job.py              # CLI tool to trigger jobs over HTTP
│   │
│   ├── core/
│   │   ├── config.py               # Settings (pydantic-settings, .env)
│   │   ├── exceptions.py           # GuardrailError
│   │   └── paths.py                # Workspace root + path validation
│   │
│   ├── api/
│   │   ├── router.py               # Aggregates all route groups
│   │   └── routes/
│   │       ├── agent.py            # Agent job start/poll/stream
│   │       ├── discovery.py        # Discovery analysis endpoints
│   │       ├── health.py           # Health check
│   │       ├── repos.py            # Dashboard repo CRUD + backlog
│   │       ├── webhooks.py         # GitHub webhook receiver
│   │       └── worker.py           # Direct pipeline endpoints
│   │
│   ├── graphs/
│   │   ├── discovery.py            # Discovery LangGraph (scan→refine→merge)
│   │   ├── worker.py               # Worker LangGraph (pick→...→PR→finalize)
│   │   ├── agent_branch.py         # Branch naming + collision detection
│   │   ├── llm_utils.py            # Bedrock invocation helpers
│   │   ├── json_response.py        # JSON extraction from LLM text
│   │   ├── repo_prefetch.py        # Bounded context prefetch (rg + reads)
│   │   ├── subagent_schemas.py     # Pydantic models for agent outputs
│   │   ├── agents/
│   │   │   ├── discovery_agent.py  # LLM finding reranker
│   │   │   └── governance_agent.py # Governance checklist generator
│   │   └── subagents/
│   │       ├── planner.py          # Scope mapper (tool-use)
│   │       ├── analyst.py          # Risk assessor (tool-use, can veto)
│   │       ├── architect.py        # Fix planner (structured output)
│   │       ├── engineer.py         # Code generator (tool-use, linter loops)
│   │       ├── context.py          # File context reader
│   │       └── modernization_context.py  # System prompt builder
│   │
│   ├── backlog/
│   │   ├── models.py               # Finding, BacklogTask, BacklogEnvelope
│   │   ├── json_store.py           # JSON persistence + JSONL runs log
│   │   └── recovery.py             # Stale task + crash recovery
│   │
│   ├── integrations/
│   │   ├── bedrock_client.py       # AWS Bedrock LLM wrapper
│   │   ├── github_client.py        # GitHub REST API client
│   │   ├── gh_cli.py               # GitHub CLI wrapper
│   │   ├── slack_client.py         # Slack webhook notifier
│   │   ├── github_reviews.py       # PR review (stub)
│   │   └── linear.py               # Linear (stub)
│   │
│   ├── schemas/
│   │   ├── agent.py                # AgentJobStartBody, RecoverStaleBody
│   │   └── repo.py                 # StoredRepo, StoredRepoPatch
│   │
│   ├── registry/
│   │   ├── models.py               # RegistryFile, RegistryRepoEntry
│   │   └── paths.py                # Registry path resolution
│   │
│   ├── services/
│   │   ├── agent_jobs.py           # Job queuing + thread pool execution
│   │   ├── autonomous_scheduler.py # Background auto-run scheduler
│   │   ├── orchestration.py        # Quota management + job selection
│   │   ├── guardrails.py           # Path/secret/prompt safety
│   │   ├── impact.py               # Ripgrep blast radius analysis
│   │   ├── store.py                # RepoStore (JSON catalog)
│   │   ├── preflight.py            # Pre-run safety checks
│   │   ├── repo_service.py         # Repo CRUD business logic
│   │   ├── validation_runner.py    # Post-fix validation execution
│   │   ├── pr_review_sweep.py      # PR review automation
│   │   ├── prioritizer.py          # Task priority scoring
│   │   ├── language_detector.py    # Auto-detect repo language
│   │   └── ...
│   │
│   └── tools/
│       ├── agent_tools.py          # 8 LLM tool definitions + executors
│       └── tool_executor.py        # Stateful tool router with caps
│
├── web/                            # React + Vite dashboard
│   ├── src/
│   │   ├── App.tsx
│   │   ├── api/                    # Backend API client functions
│   │   ├── features/               # Feature-based UI modules
│   │   └── components/             # shadcn/ui shared components
│   └── vite.config.ts
│
├── data/
│   ├── profiles/                   # Profile YAML configs
│   │   └── example-php.yaml
│   └── registry.example.yaml       # Multi-repo registry template
│
├── tests/                          # pytest test suite
│   ├── test_agents.py
│   ├── test_guardrails.py
│   ├── test_orchestration.py
│   └── ...
│
└── docs/
    ├── TECHNICAL_DESIGN_MVP.md     # Full technical design document
    ├── platform-overview.md        # Multi-repo orchestration overview
    ├── deployment.md               # GitHub Actions deployment
    ├── deployment-server.md        # Local server deployment
    └── repos/README.md             # Per-repo documentation guide
```

---

## 15. Key Files to Read First

If you're new to the codebase, read these files in this order:

1. **`docs/TECHNICAL_DESIGN_MVP.md`** — Full architecture, data model, ADRs
2. **`src/legacy_modernizer/profile.py`** — The profile YAML schema (shows all configurable knobs)
3. **`src/legacy_modernizer/main.py`** — App entry point
4. **`src/legacy_modernizer/graphs/worker.py`** — The core worker pipeline (most complex piece)
5. **`src/legacy_modernizer/graphs/discovery.py`** — Discovery pipeline
6. **`src/legacy_modernizer/backlog/models.py`** — Data models (Finding, BacklogTask)
7. **`src/legacy_modernizer/backlog/json_store.py`** — How data is persisted
8. **`src/legacy_modernizer/services/agent_jobs.py`** — How jobs are queued and executed
9. **`src/legacy_modernizer/tools/agent_tools.py`** — What LLM agents can do
10. **`src/legacy_modernizer/integrations/bedrock_client.py`** — LLM interaction

---

## 16. Testing

```bash
# Run all tests
pytest

# Run specific test file
pytest tests/test_guardrails.py

# Run with coverage
pytest --cov=legacy_modernizer
```

Key test files and what they cover:

| Test File | Covers |
|-----------|--------|
| `test_agents.py` | Agent subagent logic |
| `test_guardrails.py` | Path safety, secret redaction |
| `test_orchestration.py` | Quota management, job selection |
| `test_preflight.py` | Pre-run safety checks |
| `test_recovery.py` | Stale task recovery |
| `test_scanner_and_backlog.py` | Regex scanning + backlog merge |
| `test_registry.py` | Registry YAML loading |
| `test_gh_cli.py` | GitHub CLI wrapper |
| `test_git_sync_and_branch.py` | Branch creation, sync |
| `test_web_server.py` | API endpoint tests |
| `test_dashboard_api.py` | Dashboard CRUD endpoints |

---

## 17. Deployment Options

### Option 1: Local Server (Recommended for Getting Started)
- Single machine, runs as a process
- See `docs/deployment-server.md` for full guide
- Use `gh auth login` for GitHub integration

### Option 2: GitHub Actions
- Trigger jobs from CI/CD workflows
- See `docs/deployment.md` for setup with AWS OIDC
- Example workflow: `docs/snippets/gha-trigger-agent-job.yml`

### Option 3: Autonomous Server
- Enable `agent_autonomous_enabled` per repo in the dashboard
- Set `agent_interval_seconds` (e.g., 3600 for hourly)
- Configure quotas to prevent runaway usage
- Optionally wrap with systemd or cron for process management

---

## Quick Reference: Environment Variables

| Variable | Required | Default | Purpose |
|----------|----------|---------|---------|
| `AWS_REGION` | Yes | — | AWS region for Bedrock |
| `AWS_ACCESS_KEY_ID` | Yes | — | AWS credentials |
| `AWS_SECRET_ACCESS_KEY` | Yes | — | AWS credentials |
| `GITHUB_TOKEN` | For REST mode | — | GitHub API token |
| `MODERNIZER_WEB_ROOT` | No | — | Restrict file access to this directory |
| `MODERNIZER_WEB_DATA` | No | `.modernizer` | Data storage directory |
| `MODERNIZER_WEB_HOST` | No | `127.0.0.1` | Server bind host |
| `MODERNIZER_WEB_PORT` | No | `8765` | Server bind port |
| `MODERNIZER_CORS_ORIGINS` | No | `localhost:5173` | CORS allowed origins |
| `MODERNIZER_WEB_DIST` | No | — | Path to built frontend for serving |
| `MODERNIZER_GITHUB_WEBHOOK_SECRET` | No | — | HMAC secret for webhook verification |
| `SLACK_WEBHOOK_URL` | No | — | Slack incoming webhook URL |
| `LANGSMITH_API_KEY` | No | — | LangSmith tracing API key |
| `LANGSMITH_TRACING` | No | `false` | Enable LangSmith tracing |
| `LANGSMITH_PROJECT` | No | `legacy-modernizer` | LangSmith project name |
| `BEDROCK_MODEL_ID` | No | Profile default | Override Bedrock model |

---

## Existing Documentation Reference

For deeper dives, refer to the existing docs:

- [TECHNICAL_DESIGN_MVP.md](TECHNICAL_DESIGN_MVP.md) — Architecture decisions, data model, state machines, sequence diagrams
- [platform-overview.md](platform-overview.md) — Multi-repo orchestration, governance, guardrails matrix
- [deployment-server.md](deployment-server.md) — Local server setup step-by-step
- [deployment.md](deployment.md) — GitHub Actions deployment with AWS OIDC
- [repos/README.md](repos/README.md) — How to write per-repo pattern documentation for agents


┌──────────────────────────┬─────────────┬────────────────────────────────────────────────────────┐
  │        Middleware        │   Agents    │                          Why                           │
  ├──────────────────────────┼─────────────┼────────────────────────────────────────────────────────┤
  │ ModelRetryMiddleware     │ All         │ Bedrock has transient failures (throttling, network).  │
  │                          │             │ Essential for production reliability.                  │
  ├──────────────────────────┼─────────────┼────────────────────────────────────────────────────────┤
  │ ModelCallLimitMiddleware │ All         │ Prevents runaway agents in large codebases. A planner  │
  │                          │             │ on a 500-file repo can loop indefinitely.              │
  ├──────────────────────────┼─────────────┼────────────────────────────────────────────────────────┤
  │                          │ Planner,    │ Both accumulate massive context — planner reads the    │
  │ SummarizationMiddleware  │ Engineer    │ whole tree, engineer accumulates file reads + linter   │
  │                          │             │ output + test results.                                 │
  ├──────────────────────────┼─────────────┼────────────────────────────────────────────────────────┤
  │ ContextEditingMiddleware │ Engineer    │ Old tool results (file reads from 10 turns ago) are    │
  │                          │             │ stale noise. Clear them, keep the last 3–5.            │
  ├──────────────────────────┼─────────────┼────────────────────────────────────────────────────────┤
  │                          │             │ run_linter and run_tests can fail transiently (process │
  │ ToolRetryMiddleware      │ Engineer    │  lock, missing dep). Retry 2–3x before surfacing the   │
  │                          │             │ error.                                                 │
  ├──────────────────────────┼─────────────┼────────────────────────────────────────────────────────┤
  │                          │             │ Engineer makes actual file writes — highest-stakes     │
  │ HumanInTheLoopMiddleware │ Engineer    │ operation. Pause for approval before write_file /      │
  │                          │             │ edit_file.                                             │
  ├──────────────────────────┼─────────────┼────────────────────────────────────────────────────────┤
  │                          │             │ Architect produces a multi-step plan; giving it a      │
  │ TodoListMiddleware       │ Architect   │ write_todos tool helps it track which patches are      │
  │                          │             │ pending.                                               │
  └──────────────────────────┴─────────────┴────────────────────────────────────────────────────────┘



  bedrock:
  region: us-east-1
  engineer_model_id: "us.anthropic.claude-sonnet-4-6"   # heavy
  architect_model_id: "us.anthropic.claude-sonnet-4-6"  # heavy
  analyst_model_id: "us.anthropic.claude-sonnet-4-5-20250929-v1:0"  # medium
  planner_model_id: "us.anthropic.claude-sonnet-4-5-20250929-v1:0"  # medium
  discovery_model_id: "us.anthropic.claude-haiku-4-5-20251001-v1:0" # light
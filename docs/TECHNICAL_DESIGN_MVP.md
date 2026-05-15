# Technical Design Document — Legacy Modernizer (MVP)

**Status:** Draft  
**Last updated:** 2026-05-14  
**Related:** [docs/deployment.md](deployment.md), [docs/platform-overview.md](platform-overview.md), [docs/prd.md](prd.md) (to be added), `specs/` engineering requirements (to be added)

### Document map

| Section | Contents |
|---------|----------|
| [§4](#4-system-and-service-architecture) | Diagrams: system context, **server-hosted deployment**, components (**FastAPI** primary), worker state machine, discover + worker + agent job sequences, **macro orchestration** (quotas, autonomous job selection) |
| [§5.2](#52-api-commands-and-queries) | Legacy synchronous REST (`/api/...`); **dashboard** agent jobs + **recover-stale** (`/api/dashboard/...`); **`POST /api/github/webhook`** (signed); packaged `modernizer-run-web-job` |
| [§8](#8-data-model-persistence-and-future-db) | Default **file/git** backlog; **optional SQLite**; **dashboard repo catalog** (`web_repos.json`) including **quota counters**; entity model; when to use Postgres |
| [§11.1](#111-architectural-decision-records-adr-summary) | ADR summary table |

This document describes the **MVP technical design** for an AI agent that **transforms legacy code toward modern patterns** on a real repository, opening **human-reviewed PRs**. It is the canonical TDR for this repository.

**Operator control plane (implemented):** The product runs on **any machine or VM with filesystem access** to the target checkout: start **`modernize-web`** (`src/legacy_modernizer/main.py`, FastAPI) and the Vite SPA (`web/`). Operators **do not** need a GitHub Actions–based bootstrap—add or import a repo in the dashboard, run **preflight**, start **Agent** jobs (`POST /api/dashboard/repos/{repo_id}/agent-jobs`), and optionally turn on **autonomous** scheduling. **Macro orchestration** (`src/legacy_modernizer/services/orchestration.py`) enforces optional **per-UTC-day / per-ISO-week quotas** (limits in `RepoProfile.orchestration` or dashboard overrides on each `StoredRepo`); the **autonomous scheduler** calls `decide_autonomous_job` so each tick may run **worker-only** (`run_cycle` with `skip_discover`) when the backlog has queued work, otherwise **discover**, within quotas. **PR review sweeps** (`kind: pr_review`) list inline GitHub review comments and post threaded replies (`src/legacy_modernizer/services/pr_review_sweep.py`); optional **`POST /api/github/webhook`** (HMAC-signed, `MODERNIZER_GITHUB_WEBHOOK_SECRET`) can enqueue `pr_review` when review events arrive. The server’s **agent jobs** stream progress over SSE. Re-queue stuck backlog claims with **`POST /api/dashboard/repos/{repo_id}/recover-stale`**. Repo metadata and agent settings live in **`MODERNIZER_WEB_DATA`** (default `.modernizer/web_repos.json`). Legacy synchronous `POST /api/discover`, `/api/worker`, `/api/run-cycle` remain for curl and thin automation. **GitHub Actions** is **optional** only—see [docs/deployment.md](deployment.md) and [docs/snippets/gha-trigger-agent-job.yml](snippets/gha-trigger-agent-job.yml). See [docs/platform-overview.md](platform-overview.md) for flows and examples.

### Agent roles and JSON contracts

**Macro agents (dashboard / scheduler):** **Discover** (`kind: discover`), **Worker** (`kind: worker` or `run_cycle` with `skip_discover`), **Run cycle** (`kind: run_cycle`), **PR review** (`kind: pr_review`, optional `pr_number`). These map to Python entrypoints in `services/agent_jobs.py` and optional `autonomous_scheduler.py`.

**Micro subagents (inside worker LangGraph):** **Supervisor** orchestrates **Planner → Analyst → Architect → Engineer** via `graphs/supervisor.py`; direct **Engineer** path available for simpler tasks. Context (including repo-local **skills / AGENTS.md / Cursor rules**) is built in `graphs/subagents/modernization_context.py` via `format_repo_operator_context_section`. Bedrock JSON is validated in `graphs/subagent_schemas.py` with optional repair in `graphs/llm_utils.maybe_repair_llm_json`. Intake uses `graphs/discovery.py`.

After **`validate`**, **`policies.on_validation_failure`** drives GitHub side-effects (`comment_pr`, `draft_pr`, or `noop`) in `worker.py` (`_validation_policy_node`).

---

## 1. Context and scope

### Problem

Large PHP monoliths accumulate legacy patterns (unsafe SQL, deprecated DB access, poor layering). Manual modernization rarely scales; risk and review cost block batch refactors.

### Initiative

Build an **AI modernization agent** (Python, LangGraph, AWS Bedrock) that **transforms legacy code toward modern patterns**, producing **small, human-reviewed PRs** on a real repository—incrementally, with safety gates.

### Goals (MVP)

- **Discover** legacy findings from configurable patterns and maintain a **prioritized backlog**.
- **Worker** processes **one task per run** (default): pick → impact gate → supervisor|engineer → code review → PR → validate → validation policy → notify → finalize.
- **Web dashboard** (`modernize-web` + SPA): repo catalog, live analysis SSE, backlog board, **Agent** jobs (discover/worker/run_cycle) and optional **autonomous** scheduler—primary operator path for single-repo flows.
- **Integrations:** GitHub (branch + PR); Linear optional; Bedrock for LLM-assisted steps.
- **Profile-driven** behavior per target repo (`data/profiles/*.yaml`).

### Definition of success

First **mergeable** agent PR on the real monolith for a **narrow** pattern set; discover + worker cycles reliable from the **server** (manual Agent runs and/or autonomous scheduler); worker does not double-pick tasks; zero auto-merge; documented operator path from **dashboard or HTTP** to PR.

### In scope (MVP)

**Server-hosted control plane** (`modernize-web` + SPA + agent jobs + optional autonomous loop) on a host that can read/write `repo_root`, profile YAML, and backlog paths; PHP-centric scanner/contracts; regex + profile patterns; `php -l` + rescan + optional PHPUnit recipe; backlog on state branch or equivalent (JSON **or optional SQLite** file); `tasks_per_invocation: 1`. **Optional:** GitHub Actions workflows in the target repo that invoke the same graphs (see [docs/deployment.md](deployment.md)).

### Out of scope (MVP)

Auto-merge; Kafka/event bus; full AST for all languages; universal “any repo” without profile work; Playwright unless profile-enabled; product analytics (Amplitude).

### Assumptions and dependencies

- Server (or operator machine) can authenticate to GitHub for **push + PR** (`gh` + `GH_TOKEN`, or PAT as configured in profile)—not limited to `GITHUB_TOKEN` inside Actions.
- Bedrock model access and region approved for code snippets sent from the agent host.
- Target repo `CONTRIBUTING` / reference paths exist where profile points.
- Engineers available for PR review within agreed pilot window.

---

## 2. Stakeholders, definitions, and personas

### RACI (typical)

| Role | Responsibility |
|------|----------------|
| **Accountable** | Eng lead / owner of modernization initiative |
| **Responsible** | Team implementing `legacy-modernizer` and maintaining profile |
| **Consulted** | Security (LLM data policy), SRE (server secrets, network, concurrency), monolith owners |
| **Informed** | Broader engineering (agent PRs appear with clear labels) |

### Definitions

- **Finding:** One detected legacy match (file, line, pattern id, snippet).
- **Backlog task:** Unit of work derived from findings after dedupe/prioritize.
- **Profile:** YAML describing patterns, impact recipes, gates, validation commands, integrations.
- **GO / NO-GO:** Gate from blast radius, critical path, and failure-mode step before refactor.

### Personas

- **Primary engineer reviewer:** Wants small diffs, clear PR body (impact + risk), CI green.
- **Operator:** Runs **`modernize-web`**, uses the dashboard (or `modernizer-run-web-job` / curl), reads job streams and server logs, handles stuck backlog; may optionally mirror schedules in CI.
- **Security:** Cares what leaves repo to Bedrock and branch protection on `main`.

---

## 3. Requirements

### 3.1 Functional

| ID | Capability |
|----|------------|
| **F1** | `discover`: scan configured globs; emit findings; write/update backlog artifact with stable ids and statuses. |
| **F2** | `worker`: pick next `queued` task (respecting lock/concurrency); run pipeline; update backlog and append run audit (`worker_runs.jsonl` or equivalent). |
| **F3** | Impact: caller discovery per profile recipes; blast radius score; critical-path flag from keywords. |
| **F4** | Failure modes step: structured output (rollback, stop conditions); must not invent metrics not produced by impact step. |
| **F5** | Refactor: produce `FileChange` list; optional schema validation of LLM JSON before write. |
| **F6** | GitHub: create branch, commit, push, open PR with templated body; optional Linear issue link. |
| **F7** | Validation: run profile recipe steps (syntax, rescan patterns, optional PHPUnit/static). |
| **F8** | Policies: `on_validation_failure` behavior (`comment_pr` posts an issue comment, `draft_pr` forces draft, `noop` skips); `tasks_per_invocation`; dry-run mode. |
| **F9** | Macro quotas: optional caps per UTC day / ISO week on discover, worker tasks, and PR review sweeps; counters on each dashboard `StoredRepo`. |
| **F10** | `pr_review` agent job + optional `POST /api/github/webhook` to enqueue sweeps from GitHub review events. |
| **F11** | Autonomous scheduler calls `decide_autonomous_job` (prefers worker when backlog has queued tasks, else discover, within quotas). |

**Edge cases:** empty backlog; all tasks `blocked`; PR already exists for same finding; Bedrock timeout; partial validation failure; profile missing reference file.

### 3.2 Non-functional

- **Performance:** Discover bounded by repo size and max findings per run; worker single-task keeps Bedrock spend predictable. Targets: discover and worker each under a configurable wall-clock budget (profile-tunable timeouts); size jobs for the host’s CPU/RAM.
- **Reliability:** Stateless workers except backlog store; retries with backoff on GitHub/Bedrock 429/5xx; idempotent PR creation keyed by task id + branch naming.
- **Security:** Secrets on the **agent host** (env, secret manager, or CI inject only if you use Actions); path allowlists before LLM; no merge without human; audit log of runs; compliance doc for data to Bedrock.
- **Data integrity:** Backlog updates atomic (lock or optimistic concurrency); branch created from known base SHA.
- **Operability:** [docs/deployment-server.md](deployment-server.md) for a single-server layout; [docs/deployment.md](deployment.md) **only if** you add GitHub Actions; **`GET /api/health`** on `modernize-web` (workspace + catalog path). **Web dashboard (`web/`):** Vite proxies `/api` to `modernize-web` (`vite.config.ts`). URL params `?repo=` and `?tab=` include `overview` \| `patterns` \| `analysis` \| `board` \| **`agent`**; Sonner toasts; React error boundary. Details: `web/README.md`.
- **Usability:** Clear dashboard flows; PR labels (`automated`, pattern id); operator runbook.

---

## 4. System and service architecture

### 4.0 Architecture diagrams

#### 4.0.1 System context (C4 Level 1)

Actors and external systems the modernization product depends on.

```mermaid
flowchart LR
  subgraph actors [Actors]
    eng[Engineer_reviewer]
    op[Operator]
  end
  subgraph product [LegacyModernizer]
    web[modernize-web_FastAPI_SPA]
  end
  subgraph external [External_systems]
    gh[GitHub_API_and_repo]
    aws[AWS_Bedrock]
    lin[Linear_API_optional]
    docker[Docker_host_optional]
  end
  eng --> gh
  op --> web
  web --> gh
  web --> aws
  web --> lin
  web --> docker
```

Automation uses **`modernizer-run-web-job`**, **`curl`**, or GitHub Actions against the same HTTP API—there is no separate Typer CLI shipped with the package (removed v0.2.0).

#### 4.0.2 Deployment — server-hosted agent (recommended MVP)

The agent runs on **a server (or sturdy workstation)** with `REPO_ROOT` on disk: **`modernize-web`** serves the API + optional built UI, starts the **autonomous scheduler**, and executes **agent jobs** (discover / worker / `run_cycle`) in-process. Backlog state stays **outside default branch** where the profile points (state branch, paths under the clone, or artifacts—see [§8](#8-data-model-persistence-and-future-db)). **GitHub Actions is optional:** some teams duplicate the same discover/worker steps in CI for audit or change-control—see [docs/deployment.md](deployment.md); it is **not** the default architecture.

```mermaid
flowchart TB
  subgraph host [Agent_host]
    mw[modernize-web_FastAPI]
    sched[autonomous_scheduler]
    py[Python_graphs_services]
    checkout[git_clone_or_workspace]
  end
  subgraph persist [Persistence_outside_main]
    stateBranch[state_branch_or_paths]
  end
  subgraph cloud [Cloud]
    bedrock[AWS_Bedrock]
    ghapi[GitHub_REST_or_gh_CLI]
  end
  mw --> py
  sched --> mw
  checkout --> py
  py --> stateBranch
  py --> bedrock
  py --> ghapi
```

**Optional CI:** A scheduled GitHub Action can **`curl`** / **`modernizer-run-web-job`** against **`modernize-web`**, or call synchronous **`POST /api/*`** with paths in JSON after `pip install -e .` on the runner.

#### 4.0.3 Internal components (C4 Level 3 — logical)

```mermaid
flowchart TB
  subgraph entry [Primary_entry]
    api[main_py_FastAPI]
  end
  subgraph apiroutes [api_routes]
    wroutes[worker_discovery_run_cycle]
    reporoutes[repos_clone_jobs]
    agentroutes[agent_jobs_preflight_recover]
    discroutes[analyze_jobs_discovery_stream]
    jobroutes[jobs_active_stream]
    webhooks[github_webhook]
    health[health]
  end
  subgraph svcs [Services]
    ajobs[agent_jobs_threaded]
    pre[agent_preflight]
    astore[RepoStore_services_store]
    auto[autonomous_scheduler]
    orch[orchestration]
    scan[scanner]
    pri[prioritizer]
    imp[impact]
    bs[backlog_store]
    val[validation_runner]
    prr[pr_review_sweep]
  end
  subgraph graphs [LangGraph]
    disc[graph_discovery]
    work[graph_worker]
    sup[supervisor]
  end
  subgraph integrations [Integrations]
    bed[bedrock_client]
    ghp[github_client_gh_cli]
    lin2[linear_optional]
    slack[slack_client]
  end
  api --> apiroutes
  wroutes --> disc
  wroutes --> work
  agentroutes --> ajobs
  agentroutes --> pre
  agentroutes --> astore
  auto --> orch --> ajobs
  ajobs --> disc
  ajobs --> work
  disc --> scan --> pri --> bs
  work --> bs --> imp --> val
  work --> sup
  work --> bed
  work --> ghp
  work --> slack
  work --> lin2
```

#### 4.0.4 Worker pipeline (state machine)

```mermaid
stateDiagram-v2
  [*] --> Pick
  Pick --> ImpactGate: task_queued
  Pick --> [*]: no_queued_task
  ImpactGate --> Supervisor: GO_supervisor_path
  ImpactGate --> Engineer: GO_direct_path
  ImpactGate --> FinalizeNoPR: NO_GO
  Supervisor --> CodeReview: changes_produced
  Supervisor --> FinalizeNoPR: no_changes
  Supervisor --> FinalizeDry: dry_run
  Engineer --> CodeReview: changes_produced
  Engineer --> FinalizeNoPR: no_changes
  Engineer --> FinalizeDry: dry_run
  CodeReview --> PR: approved
  CodeReview --> FinalizeNoPR: blocked
  CodeReview --> FinalizeDry: dry_run
  PR --> Validate
  Validate --> ValidationPolicy
  ValidationPolicy --> NotifySlack
  NotifySlack --> Finalize
  Finalize --> [*]
  FinalizeNoPR --> [*]
  FinalizeDry --> [*]
```

#### 4.0.5 Discover job — sequence (simplified)

Server-hosted path: an **agent job** or sync API call runs the discovery graph on `REPO_ROOT` (same steps whether triggered from the **Agent** tab or `POST /api/discover`).

```mermaid
sequenceDiagram
  participant Op as Operator_or_scheduler
  participant API as modernize-web_FastAPI
  participant LG as graph_discovery
  participant Scan as scanner
  participant Pri as prioritizer
  participant BS as backlog_store
  participant GH as Git_git_or_API
  Op->>API: agent_job_discover_or_POST_api_discover
  API->>LG: run_discover
  LG->>Scan: scan_repo
  Scan-->>LG: findings
  LG->>Pri: rank_dedupe
  Pri-->>LG: backlog_json
  LG->>BS: persist
  BS->>GH: push_state_branch_or_commit_paths
```

#### 4.0.6 Worker job — sequence (GO path, simplified)

```mermaid
sequenceDiagram
  participant Op as Operator_or_scheduler
  participant API as modernize-web_FastAPI
  participant BS as backlog_store
  participant LG as LangGraph_worker
  participant LLM as Bedrock
  participant GIT as git_and_GitHub_API
  participant VAL as validation_runner
  Op->>API: agent_job_worker_or_POST_api_worker
  API->>BS: lock_and_pick_task
  BS-->>API: BacklogTask
  API->>LG: run_worker
  LG->>LLM: analyze_plan_refactor_steps
  LLM-->>LG: structured_JSON
  LG->>GIT: branch_commit_push
  GIT-->>LG: pr_url
  LG->>VAL: run_profile_recipes
  VAL-->>LG: junit_or_exit_codes
  LG->>BS: update_task_and_append_run
```

#### 4.0.7 Dashboard agent job — sequence (simplified)

SPA or curl starts an **async** job; the server runs discover/worker functions in a **background thread** and streams JSON events over SSE.

```mermaid
sequenceDiagram
  participant UI as Operator_SPA_or_curl
  participant API as FastAPI_web_server
  participant AJ as agent_jobs
  participant LG as LangGraph_discover_worker
  participant BS as backlog_store
  UI->>API: POST_/api/dashboard/repos/repo_id/agent-jobs
  API->>AJ: start_agent_job_thread
  API-->>UI: job_id_poll_and_stream_URLs
  UI->>API: GET_.../agent-jobs/job_id/stream_SSE
  loop Until_done
    AJ-->>UI: thought_summary_error_events
  end
  AJ->>LG: run_discover_or_run_worker
  LG->>BS: read_write_backlog_runs
```

### 4.1 High-level architecture

**Components**

- **FastAPI app** (`src/legacy_modernizer/main.py`, `modernize-web`): mounts **`/api`** — synchronous **`/api/discover`**, **`/api/worker`**, **`/api/run-cycle`**, **`/api/health`** — plus **`/api/dashboard/...`** routers under `src/legacy_modernizer/api/routes/` (repos CRUD, clone jobs, pattern-intent discovery helpers, **agent** preflight and jobs, **recover-stale**) and **`/api/github/webhook`** (HMAC-signed).
- **Services:** `services/agent_jobs.py` (threaded jobs, in-memory job registry + bounded event buffer, **≤2** concurrent jobs globally, **at most one** active job per `repo_id`), `services/agent_preflight.py`, `services/autonomous_scheduler.py` (daemon poll **45s**; starts `run_cycle` when `agent_autonomous_enabled` and interval elapsed and repo not busy). Repo list: `services/store.py` → **`MODERNIZER_WEB_DATA/web_repos.json`** (default dir `.modernizer/`).
- **LangGraph `discovery` graph** (`graphs/discovery.py`): scanner → prioritizer → backlog store.
- **LangGraph `worker` graph** (`graphs/worker.py`): pick → impact_gate → supervisor|engineer → code_review → pr → validate → validation_policy → notify_slack → finalize.
- **Services:** `scanner`, `impact`, `prioritizer`, `backlog_store`, `validation_runner`, `pr_review_sweep`, `analyze_jobs`, `clone_jobs` (package layout under `src/legacy_modernizer/services/`).
- **Integrations:** `bedrock_client`, `github_client`, `gh_cli`, `slack_client`, `linear` (optional), `github_reviews`.
- **Data:** profile YAML; processed backlog + runs; optional state branch; **dashboard catalog JSON** for operator-managed paths and agent settings.

**External systems:** GitHub API, AWS Bedrock, Linear GraphQL (optional), Docker host (optional for PHPUnit).

**Primary flows**

1. **Dashboard / agent:** Operator registers repo → **Agent** tab or `POST .../agent-jobs` (`first_start` / `run_cycle` / `discover` / `worker` / `pr_review`) → server runs graphs in a background thread → poll or **SSE**; optional **autonomous** scheduler repeats `run_cycle` on `agent_interval_seconds`.
2. **Discover:** Load profile → scan → prioritize → write backlog → persist (state branch / paths in profile).
3. **Worker:** Read backlog → pick task → pipeline → git push → PR → validation → update backlog/PR.
4. **Optional:** CI or scripts call **`modernizer-run-web-job`**, **`curl`**, or sync **`POST /api/*`** with explicit paths—no dashboard catalog required for the legacy REST surface.

### 4.2 Sequence and interaction flows

**(A) Discover (success path)**  
Operator or autonomous scheduler → `modernize-web` loads stored repo + profile → scan → prioritize → write backlog → persist per profile (state branch / paths).

**(B) Worker GO path**  
Pick task → mark `in_progress` → LLM/deterministic steps → gate GO → apply patches → commit → push → create PR → run validators → mark `done` / update PR body.

**(C) Worker NO-GO path**  
Gate fails → no branch or branch deleted → backlog `blocked` or `manual_only` → optional Linear “manual modernization” ticket.

**(D) Dashboard agent job**  
`POST /api/dashboard/repos/{repo_id}/agent-jobs` with JSON body (`kind`, `dry_run`, `skip_discover`, `pr_number` — see `AgentJobStartBody` in `schemas/agent.py`); discovery/worker use **stored** `agent_collection_month`, `agent_collection_week`, `agent_worker_target_week`, `agent_max_new_tasks` on the repo row.

**Failures / retries:** Bedrock failure → retry N times then mark task error with `last_error`; GitHub push conflict → abort with log; validation fail → apply PR policy (draft/close/comment). Dashboard: second job on same repo returns **429**; global concurrency limit returns **429** with “retry shortly.”

### 4.3 Services overview

| Service / integration | Runtime | Responsibility |
|----------------------|---------|----------------|
| `modernizer-run-web-job` | CI or operator shell | Thin console entry → dashboard agent-job HTTP API (`legacy_modernizer.run_web_job`) |
| `modernize-web` FastAPI | Long-lived process on agent host | **Primary:** dashboard catalog, **async** agent jobs, autonomous scheduler; legacy sync REST |
| GitHub Actions | Optional | Org policy–driven schedules calling HTTP; not required for MVP operation |
| AWS Bedrock | Regional API | LLM inference for analyze/refactor/failure text |
| GitHub REST | api.github.com | Branches, PRs, comments |
| Linear API | optional | Issue create/link |
| Docker | optional on host | PHPUnit / static analyzers per profile |

---

## 5. Service drill-down (internal modules)

### 5.1 Definition and capabilities

- **scanner:** Input `REPO_ROOT` + profile patterns; output `List[Finding]`; caps max findings.
- **prioritizer + backlog_store:** Dedupe, rank, persist backlog; locking for worker.
- **impact:** Ripgrep-based recipes; output caller list + scores.
- **validation_runner:** Ordered shell/docker commands from profile; capture stdout/junit.
- **github_pr:** Idempotent branch naming; PR body assembly; optional draft/close.

### 5.2 API (commands and queries)

**HTTP — synchronous (paths + JSON bodies, no long poll)**

- **`POST /api/discover`** — `repo_root`, `profile`, optional `backlog` / `runs_log`, `dry_run`, `collection_month`, `collection_week`, `max_new_tasks`.
- **`POST /api/worker`** — same path fields; `max_tasks` (defaults to `policies.tasks_per_invocation`), `worker_target_week`, month/week filters on body.
- **`POST /api/run-cycle`** — discover then worker; `skip_discover`, `max_new_tasks`, `max_tasks`, `worker_target_week`, etc.
- **`GET /api/health`** — process up; `workspace_root`, `workspace_enforced`, `dashboard_catalog`; autonomous snapshot (`autonomous_scheduler_poll_seconds`, `autonomous_repos_enabled`, `autonomous_repos_busy`).

**HTTP — dashboard (catalog + async agent)**

- **`POST /api/dashboard/repos/from-github`** — synchronous create from GitHub URL.
- **`POST /api/dashboard/clone-jobs`** — start background clone + setup job with SSE stream.
- **`GET /api/dashboard/clone-jobs/{job_id}`** — clone job status.
- **`GET /api/dashboard/clone-jobs/{job_id}/stream`** — **SSE** clone progress events.
- **`GET /api/dashboard/repos/{repo_id}/analyze-stream`** — inline discovery analysis **SSE**.
- **`POST /api/dashboard/repos/{repo_id}/analyze-jobs`** — start background discovery analysis job.
- **`GET /api/dashboard/repos/{repo_id}/agent-preflight`** — cheap checks (paths, hints) before starting a job.
- **`POST /api/dashboard/repos/{repo_id}/agent-jobs`** — body `AgentJobStartBody`: `kind` ∈ `first_start` \| `run_cycle` \| `discover` \| `worker` \| `pr_review`; `dry_run`; `skip_discover` (for `run_cycle`); `pr_number` (for `pr_review`). Returns `job_id`, `poll_url`, `stream_url`.
- **`GET /api/dashboard/repos/{repo_id}/agent-jobs/{job_id}`** — status, `summary`, `error`, `event_count`.
- **`GET /api/dashboard/repos/{repo_id}/agent-jobs/{job_id}/stream`** — **SSE** (`text/event-stream`), JSON objects per line after `data:`.
- **`POST /api/dashboard/repos/{repo_id}/recover-stale`** — body `RecoverStaleBody` (`older_than_minutes`, default 90); re-queues stale `in_progress` tasks in the repo's backlog JSON.
- **`GET /api/dashboard/jobs/active`** — snapshot of all active/recent agent and analyze jobs.
- **`GET /api/dashboard/jobs/stream`** — multiplexed **SSE** stream across all active jobs.
- **`POST /api/github/webhook`** — HMAC-signed; enqueues `pr_review` on `pull_request_review` / `pull_request_review_comment` events.

**Packaged helper:** `modernizer-run-web-job` (console script in `pyproject.toml`) posts to the same agent-job endpoint for CI or scripts.

**Queries:** backlog inspection via JSON on disk / state branch; dashboard repo list via `GET /api/dashboard/repos`.

**Async (MVP):** In-process **threaded** agent jobs + SSE (not a separate queue service). **Scheduling** defaults to the **autonomous scheduler** inside `modernize-web` and manual Agent runs; **optional** external cron or GitHub Actions may call REST or `modernizer-run-web-job`. Future: webhook-driven worker / PR-comment loop (design in platform overview).

**Constraints:** `max_tasks` default from profile; timeouts per recipe step; GitHub rate limit backoff; Bedrock token limits enforced in `input_guard`; dashboard agent job registry prunes old finished jobs (bounded); **≤2** concurrent agent jobs, **one** per repo.

### 5.3 Non-functional per service

- **Scanner:** CPU-bound regex; parallelize files with cap.
- **Bedrock:** Bounded prompt size; streaming optional later.
- **GitHub:** Serialize writes per concurrency group.

---

## 6. Observability and operational readiness

### 6.1 Monitoring and alerting

**SLIs (MVP, lightweight)**

- Discover job success rate; worker job success rate.
- Time to complete per job; Bedrock invocation count and approximate tokens (from `cost_tracker`).

**Alerting (post-MVP or manual):** Slack/email on repeated worker failure—optional; MVP relies on **server logs**, job **SSE** / poll status, and (if used) CI failure notifications.

**Logging:** Structured JSON logs per node; correlation id = task id and optional `github.run_id` when jobs run inside Actions; upload logs as workflow artifacts **only when using CI**.

### 6.2 Health and resilience

- **`GET /api/health`** on `modernize-web`: process up; returns `workspace_root`, `workspace_enforced`, `dashboard_catalog`, and autonomous scheduler fields (`autonomous_scheduler_poll_seconds`, `autonomous_repos_enabled`, `autonomous_repos_busy`).
- **Retries:** HTTP clients for GitHub/Bedrock with exponential backoff and max attempts.
- **Circuit breaker:** optional future for Bedrock; MVP fail-fast with clear backlog error.
- **Idempotency:** PR creation checks existing open PR for same task key; branch names include run id.

---

## 7. Eventing and Kafka design

**MVP:** **Not applicable.** No Kafka. Events are implicit in **GHA runs**, **git history**, **backlog/worker_runs** files, and **in-process** dashboard job buffers (SSE pushes **thought** / **summary** / **error** / **done** style events to the browser—ephemeral, not durable event storage).

**Future:** If central observability or multi-tenant orchestration is needed, introduce topics (e.g. `modernizer.task.completed`) with schema registry—out of MVP scope.

---

## 8. Data model, persistence, and future DB

### 8.1 Persistence strategy: default file/git, optional SQLite

**Dashboard operator catalog:** Separately from backlog artifacts, the SPA persists **registered repos** and agent-related fields in **`web_repos.json`** under **`MODERNIZER_WEB_DATA`** (default **`.modernizer/`** in the server cwd). Implemented in `services/store.py` (`RepoStore`). This file holds `repo_root`, `profile_path`, optional backlog/runs overrides, `github_repository`, `analysis_guidance`, `pattern_intents`, month/week filters, `agent_autonomous_enabled`, `agent_interval_seconds`, `agent_last_cycle_at`, `agent_last_failed_at`, etc. It is **not** a substitute for `backlog.json` / SQLite on the state branch.

**ADR-001 (revised):** The MVP **does not require** a network database (PostgreSQL, MySQL). Default persistence is **git + JSON** (`backlog.json` / `worker_runs.jsonl`) for minimal ops and human-readable diffs.

**SQLite is allowed** as an **optional** MVP implementation when the team wants:

- **Transactions** and clearer **single-writer** semantics (`BEGIN IMMEDIATE` / WAL) than hand-rolled JSON file locking.
- **Structured queries** (e.g. “next `queued` task by priority,” dedupe by `(file_path, pattern_id, snippet_hash)`).
- A **single file** artifact (`modernizer.db` or `data/processed/backlog.sqlite`) that can still be stored on the **state branch** or uploaded as a **workflow artifact**—same deployment constraints as JSON.

**Why not default to SQLite in v0?** One fewer binary format in repo reviews; JSON is trivial to inspect in PRs. Choose SQLite when JSON merge/conflict pain appears first.

**If you use SQLite in CI:** The DB file must **survive between discover and worker** the same way JSON does—commit/push to state branch, or pass artifact between jobs, or regenerate discover output before each worker (worker-only path).

**Implementation sketch (Python):** `sqlite3` stdlib or SQLAlchemy with `sqlite:///…` + **WAL** pragma; single connection per process in worker; migrations via small numbered SQL files or Alembic if you outgrow hand DDL.

### 8.2 Persistence options (ranked)

| Option | Mechanism | Pros | Cons |
|--------|-----------|------|------|
| **A (recommended default)** | Git branch `agent/modernizer-state` holds `backlog.json` (+ optional `worker_runs.jsonl`) | No extra infra; reviewable diffs; stays out of `main` | Merge conflicts if two writers bypass concurrency controls |
| **D (optional)** | Same state branch (or `data/processed/`) holds **`backlog.sqlite`** (SQLite WAL) | ACID; simpler locking story; SQL for backlog queries | Binary file in git; need migration discipline (`alembic` / `sqlite` DDL version table) |
| **B** | Workflow artifacts only | Simple permissions | Awkward to chain discover → worker without download/upload |
| **C** | Commit backlog to `main` | Easy read | Pollutes mainline history—**avoid** for MVP |

### 8.3 Logical entity model

```mermaid
erDiagram
  FINDING ||--o{ BACKLOG_TASK : spawns_or_merges_into
  BACKLOG_TASK ||--o{ WORKER_RUN : audited_by
  BACKLOG_TASK ||--o| CONTRACT_SNAPSHOT : may_have
  REPO_PROFILE ||--o{ FINDING : configures_detection_of
  REPO_PROFILE ||--o{ BACKLOG_TASK : configures_gates_for

  FINDING {
    string id
    string file_path
    int line
    string pattern_id
    string snippet_hash
    string severity
  }

  BACKLOG_TASK {
    string task_id
    string status
    string priority
    string last_error
    string content_hash
  }

  WORKER_RUN {
    string run_id
    datetime started_at
    string outcome
    string pr_url
  }

  CONTRACT_SNAPSHOT {
    string task_id
    json method_signatures
    json query_fingerprints
  }

  REPO_PROFILE {
    string name
    yaml patterns
    yaml validation_recipes
  }
```

**Implementation note:** `REPO_PROFILE` is read from disk (`data/profiles/*.yaml`); it is not stored in the backlog store. With SQLite, optional `schema_migrations` table tracks DDL version. `Contract` may be a JSON column on `tasks` or a separate table.

### 8.4 Stored shapes (JSON vs SQLite)

| Artifact | JSON mode | SQLite mode (optional) |
|----------|-----------|-------------------------|
| Backlog / tasks | `backlog.json` envelope + array | Tables `tasks` (id, status, priority, payload JSON, content_hash, version) |
| Run audit | `worker_runs.jsonl` | Table `worker_runs` (id, task_id, started_at, outcome, pr_url, log_ref) |
| Findings (optional archive) | embedded in task or separate export | Table `findings` or blob in `tasks.payload` |
| Profile | YAML on disk only | same |

JSON Schemas for API/LLM I/O and for JSON columns should live under `specs/contracts/` when implemented.

### 8.5 When to add PostgreSQL (or scale out SQLite)

**SQLite (MVP):** Already covered in [§8.1](#81-persistence-strategy-default-filegit-optional-sqlite)—single-file, embedded, no server.

**PostgreSQL** when any of the following become true:

- Many **concurrent workers across machines** (not only one agent host or a single CI concurrency group).
- **Central** multi-repo reporting, SLA dashboards, or heavy analytics on history.
- Need **network-attached** DB for security zoning (secrets in Vault, DB in private subnet).

**Sketch (Postgres):** tables `tasks`, `runs`, `findings_archive`, `profiles_versioned`; migrations (Alembic); `SELECT … FOR UPDATE SKIP LOCKED` for worker dequeue.

### 8.6 Retention and history

- **Artifacts:** when using GitHub Actions, follow org default (often 90 days) for logs/junit; on a bare server, rotate local log files per your policy.
- **State branch:** retained until operator prunes; consider tagging `backlog-snapshot-YYYYMMDD` before risky profile changes (JSON or SQLite file).
- **Git history** on the state branch remains the audit trail for persisted backlog changes.
- **SQLite:** same retention as JSON file; optionally `VACUUM` or snapshot copy before profile migrations.

---

**MVP:** Instrument **operational counters** only (via logs/artifacts or simple `worker_runs.jsonl` parsing): tasks completed, PRs opened, PRs merged (manual tag), NO-GO rate. **No Amplitude** in MVP.

**Future:** Dashboard on PR acceptance rate, time-to-review—derive from GitHub API.

---

## 10. Rollout, risk, and change management

**Rollout:** P0–P4 phased plan (discover-only → worker dry-run → PR on fork/canary → narrow pattern on monolith → **autonomous or scheduled** worker with `max_tasks=1`); feature flags via profile (`enable_pr: false` dry-run) and dashboard/HTTP job payloads (not GHA-specific).

**Rollback:** Disable scheduled worker; revert profile pattern additions; close open agent branches if needed.

**Risks:** Bad refactor → mitigated by validation + no auto-merge + narrow patterns. Token cost → `max_tasks`, schedule frequency. Wrong caller count → conservative NO-GO.

---

## 11. Cross-references and governance

- **Documents:** `docs/prd.md`, `docs/deployment.md`, `specs/README.md` (engineering REQ traceability, when added).
- **Decision log:** Record major tradeoffs (server vs CI triggers, state branch vs artifacts, Bedrock vs other LLM) in `specs/implementation/decisions.md` or ADRs.
- **Tickets:** Map EPICs to MVP slices (discover, worker dry-run, first PR) in the team’s issue tracker.

### 11.1 Architectural decision records (ADR summary)

| ID | Decision | Status | Notes |
|----|----------|--------|-------|
| **ADR-001** | **No network DB required**; default **git + JSON** backlog; **optional SQLite** single-file store | Accepted | See [§8.1](#81-persistence-strategy-default-filegit-optional-sqlite), [§8.2](#82-persistence-options-ranked) option D. |
| **ADR-002** | **Server-hosted `modernize-web`** as default deployment; **optional** “Mode A” GitHub Actions in the monolith for CI-only teams | Accepted | Actions are a trigger layer, not the product core; see [§4.0.2](#402-deployment--server-hosted-agent-recommended-mvp). Mode B (tool repo + PAT) documented separately. |
| **ADR-003** | **Dedicated state branch** preferred over committing backlog to `main` | Accepted | Reduces noise on default branch; aligns with [§8.2](#82-persistence-options-ranked) options A/D. |
| **ADR-004** | **LangGraph** for orchestration (discovery graph vs worker graph) | Accepted | Clear separation of inventory vs transformation; checkpointing optional later. |
| **ADR-005** | **AWS Bedrock** as primary LLM provider for MVP | Proposed | Alternatives: OpenAI API, Azure OpenAI—abstract via `LlmClient` interface. |
| **ADR-006** | **One task per worker invocation** by default (`tasks_per_invocation: 1`) | Accepted | Controls cost and review load; explicit override for rare bulk experiments. |
| **ADR-007** | **Impact analysis via ripgrep recipes** in profile, not full LSP in MVP | Accepted | Faster to ship; known false positives—conservative NO-GO mitigates. |
| **ADR-008** | **Human merge only** — no auto-merge | Accepted | Non-negotiable for regulated / high-risk codebases. |
| **ADR-009** | **Kafka / event bus** — not used in MVP | Accepted | Server process + git + JSONL sufficient; optional CI triggers; see [§7](#7-eventing-and-kafka-design). |
| **ADR-010** | **SDD specs (`specs/mvp`)** for engineering this repo only, not loaded by runtime agent | Accepted | Runtime = code + profile + prompts; reduces coupling. |
| **ADR-011** | **Web dashboard + async agent jobs** as primary operator path; **HTTP automation** (`modernizer-run-web-job`, `curl`, optional Actions) | Accepted | FastAPI `main.py`, `api/routes/` + `services/`, threaded jobs + SSE, `MODERNIZER_WEB_DATA`; autonomous scheduler for repeat `run_cycle`. |

Long-form ADRs (problem, options, outcome) should be added under `specs/implementation/decisions/` as `ADR-00x-title.md` when implementation starts.

---

## Phased rollout reference (P0–P4)

| Phase | Goal | Success signal |
|-------|------|----------------|
| **P0** | Discover only; backlog visible (state branch or paths in profile) | Discover completes from **server**; backlog non-empty on real repo |
| **P1** | Worker **dry-run** from dashboard or HTTP | NO-GO paths exercised; JSON/summary visible in job result |
| **P2** | Real branch + PR on fork or canary directory if available | One PR merged manually after review |
| **P3** | Real PR on monolith narrow pattern (single high-priority pattern / REQ) | One small PR merged; post-merge no incident |
| **P4** | **Autonomous** or external schedule with `max_tasks=1` | Steady trickle of PRs |

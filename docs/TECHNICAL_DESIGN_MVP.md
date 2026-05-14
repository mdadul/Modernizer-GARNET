# Technical Design Document — Legacy Modernizer (MVP)

**Status:** Draft  
**Last updated:** 2026-05-13  
**Related:** [docs/deployment.md](deployment.md), [docs/prd.md](prd.md) (to be added), `specs/` engineering requirements (to be added)

### Document map

| Section | Contents |
|---------|----------|
| [§4](#4-system-and-service-architecture) | Diagrams: system context, deployment (Mode A), components, worker state machine, discover + worker sequences |
| [§8](#8-data-model-persistence-and-future-db) | Default **file/git** backlog; **optional SQLite**; entity model; when to use Postgres |
| [§11.1](#111-architectural-decision-records-adr-summary) | ADR summary table |

This document describes the **MVP technical design** for an AI agent that **transforms legacy code toward modern patterns** on a real repository, opening **human-reviewed PRs**. It is the canonical TDR for this repository.

### Agent roles and JSON contracts

Worker LangGraph: `src/legacy_modernizer/graphs/worker.py`. **Think / orient** context is built in `graphs/subagents/modernization_context.py`. **Analyst / Architect / Engineer** live under `graphs/subagents/` with Bedrock JSON validated by Pydantic in `graphs/subagent_schemas.py` and an optional repair pass in `graphs/llm_utils.maybe_repair_llm_json`. Intake uses `graphs/discovery.py`.

---

## 1. Context and scope

### Problem

Large PHP monoliths accumulate legacy patterns (unsafe SQL, deprecated DB access, poor layering). Manual modernization rarely scales; risk and review cost block batch refactors.

### Initiative

Build an **AI modernization agent** (Python, LangGraph, AWS Bedrock) that **transforms legacy code toward modern patterns**, producing **small, human-reviewed PRs** on a real repository—incrementally, with safety gates.

### Goals (MVP)

- **Discover** legacy findings from configurable patterns and maintain a **prioritized backlog**.
- **Worker** processes **one task per run** (default): plan → analyze → impact → failure modes → code plan → gate → refactor → PR → post-validation hooks.
- **Web dashboard** (`modernize-web` + SPA): repo catalog, live analysis SSE, backlog board, **Agent** jobs (discover/worker/run_cycle) and optional **autonomous** scheduler—primary operator path for single-repo flows.
- **Integrations:** GitHub (branch + PR); Linear optional; Bedrock for LLM-assisted steps.
- **Profile-driven** behavior per target repo (`data/profiles/*.yaml`).

### Definition of success

First **mergeable** agent PR on the real monolith for a **narrow** pattern set; discover job stable on schedule; worker does not double-pick tasks; zero auto-merge; documented operator path from dispatch to PR.

### In scope (MVP)

Mode A deployment (workflows in target repo); PHP-centric scanner/contracts; regex + profile patterns; `php -l` + rescan + optional PHPUnit recipe; backlog on state branch or equivalent (JSON **or optional SQLite** file); `tasks_per_invocation: 1`.

### Out of scope (MVP)

Auto-merge; Kafka/event bus; full AST for all languages; universal “any repo” without profile work; Playwright unless profile-enabled; product analytics (Amplitude).

### Assumptions and dependencies

- Org allows `GITHUB_TOKEN` or PAT to create branches and PRs from workflows.
- Bedrock model access and region approved for code snippets sent from CI.
- Target repo `CONTRIBUTING` / reference paths exist where profile points.
- Engineers available for PR review within agreed pilot window.

---

## 2. Stakeholders, definitions, and personas

### RACI (typical)

| Role | Responsibility |
|------|----------------|
| **Accountable** | Eng lead / owner of modernization initiative |
| **Responsible** | Team implementing `legacy-modernizer` and maintaining profile |
| **Consulted** | Security (LLM data policy), SRE (GHA secrets, concurrency), monolith owners |
| **Informed** | Broader engineering (agent PRs appear with clear labels) |

### Definitions

- **Finding:** One detected legacy match (file, line, pattern id, snippet).
- **Backlog task:** Unit of work derived from findings after dedupe/prioritize.
- **Profile:** YAML describing patterns, impact recipes, gates, validation commands, integrations.
- **GO / NO-GO:** Gate from blast radius, critical path, and failure-mode step before refactor.

### Personas

- **Primary engineer reviewer:** Wants small diffs, clear PR body (impact + risk), CI green.
- **Operator:** Runs or schedules GHA, reads logs/artifacts, handles stuck backlog.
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
| **F8** | Policies: `on_validation_failure` behavior; `tasks_per_invocation`; dry-run mode. |

**Edge cases:** empty backlog; all tasks `blocked`; PR already exists for same finding; Bedrock timeout; partial validation failure; profile missing reference file.

### 3.2 Non-functional

- **Performance:** Discover bounded by repo size and max findings per run; worker single-task keeps Bedrock spend predictable. Targets: discover under a configurable budget (e.g. 20 min GHA); worker under 30 min default (profile-tunable timeouts).
- **Reliability:** Stateless workers except backlog store; retries with backoff on GitHub/Bedrock 429/5xx; idempotent PR creation keyed by task id + branch naming.
- **Security:** Secrets in GHA only; path allowlists before LLM; no merge without human; audit log of runs; compliance doc for data to Bedrock.
- **Data integrity:** Backlog updates atomic (lock or optimistic concurrency); branch created from known base SHA.
- **Operability:** `docs/deployment.md`, `workflow_dispatch` inputs, artifacts for logs/junit; optional FastAPI `/health` if containerized. **Web dashboard (`web/`):** the Vite dev server proxies `/api` to `modernize-web` (see `vite.config.ts`). Operators can share dashboard context with `?repo=` and `?tab=` (`overview` \| `patterns` \| `analysis` \| `board`); Sonner toasts report mutation outcomes; a React error boundary catches client faults. Details: `web/README.md`.
- **Usability:** Clear CLI help; PR labels (`automated`, pattern id); operator runbook.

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
    cli[CLI_or_CI_job]
  end
  subgraph external [External_systems]
    gh[GitHub_API_and_repo]
    aws[AWS_Bedrock]
    lin[Linear_API_optional]
    docker[Docker_host_optional]
  end
  eng --> gh
  op --> cli
  cli --> gh
  cli --> aws
  cli --> lin
  cli --> docker
```

#### 4.0.2 Deployment — Mode A (recommended MVP)

Agent workflows run **inside the target monolith repository**; checkout root is `REPO_ROOT`. Backlog state is stored **outside default branch** (dedicated state branch or artifacts—see [§8](#8-data-model-persistence-and-future-db)).

```mermaid
flowchart TB
  subgraph gha [GitHub_Actions]
    jobD[job_discover]
    jobW[job_worker]
  end
  subgraph runner [ubuntu_runner]
    checkout[checkout_monolith_main]
    py[Python_app_legacy_modernize]
    gitW[git_push_branch_PR]
  end
  subgraph persist [Persistence_outside_main]
    stateBranch[state_branch_or_artifacts]
  end
  subgraph cloud [Cloud]
    bedrock[AWS_Bedrock]
    ghapi[GitHub_REST]
  end
  jobD --> checkout --> py --> stateBranch
  jobW --> checkout --> py --> gitW --> ghapi
  py --> bedrock
  gitW --> stateBranch
```

#### 4.0.3 Internal components (C4 Level 3 — logical)

```mermaid
flowchart TB
  subgraph entry [Entrypoints]
    cli[app_cli]
    api[app_main_optional_FastAPI]
  end
  subgraph graphs [LangGraph]
    disc[graph_discovery]
    work[graph_worker]
  end
  subgraph services [Services]
    scan[scanner]
    pri[prioritizer]
    imp[impact]
    con[contract]
    bs[backlog_store]
    val[validation_runner]
    idem[idempotency]
  end
  subgraph integrations [Integrations]
    bed[bedrock]
    ghp[github_pr]
    lin2[linear_optional]
  end
  cli --> disc
  cli --> work
  disc --> scan --> pri --> bs
  work --> bs --> imp --> con --> val
  work --> bed
  work --> ghp
  work --> lin2
  api --> cli
```

#### 4.0.4 Worker pipeline (state machine)

```mermaid
stateDiagram-v2
  [*] --> PickTask
  PickTask --> Plan: task_queued
  Plan --> Analyze
  Analyze --> Impact
  Impact --> FailureModes
  FailureModes --> CodePlanGate
  CodePlanGate --> Refactor: GO_or_GO_flag
  CodePlanGate --> UpdateBacklogBlocked: NO_GO
  Refactor --> OpenPR
  OpenPR --> Validate
  Validate --> UpdateBacklogDone: pass
  Validate --> PRPolicy: fail
  PRPolicy --> UpdateBacklogDone
  UpdateBacklogDone --> [*]
  UpdateBacklogBlocked --> [*]
```

#### 4.0.5 Discover job — sequence (simplified)

```mermaid
sequenceDiagram
  participant GHA as GitHub_Actions
  participant CLI as legacy_modernize_CLI
  participant Scan as scanner
  participant Pri as prioritizer
  participant BS as backlog_store
  participant GH as Git_git_or_API
  GHA->>CLI: discover
  CLI->>Scan: scan_repo
  Scan-->>CLI: findings
  CLI->>Pri: rank_dedupe
  Pri-->>CLI: backlog_json
  CLI->>BS: persist
  BS->>GH: push_state_branch_or_artifact
```

#### 4.0.6 Worker job — sequence (GO path, simplified)

```mermaid
sequenceDiagram
  participant GHA as GitHub_Actions
  participant CLI as legacy_modernize_CLI
  participant BS as backlog_store
  participant LG as LangGraph_worker
  participant LLM as Bedrock
  participant GIT as git_and_GitHub_API
  participant VAL as validation_runner
  GHA->>CLI: worker
  CLI->>BS: lock_and_pick_task
  BS-->>CLI: BacklogTask
  CLI->>LG: run_pipeline
  LG->>LLM: analyze_plan_refactor_steps
  LLM-->>LG: structured_JSON
  LG->>GIT: branch_commit_push
  GIT-->>LG: pr_url
  LG->>VAL: run_profile_recipes
  VAL-->>LG: junit_or_exit_codes
  LG->>BS: update_task_and_append_run
```

### 4.1 High-level architecture

**Components**

- **CLI / optional API** (`app/cli.py`, `app/main.py` health): entrypoints.
- **LangGraph `discovery` graph:** scanner → prioritizer → backlog store.
- **LangGraph `worker` graph:** pick task → plan → analyze → impact → failure_modes → code_plan → gate → refactor → pr_validate.
- **Services:** `scanner`, `impact`, `contract`, `prioritizer`, `backlog_store`, `validation_runner`, `idempotency`.
- **Integrations:** `bedrock`, `github_pr`, `linear` (optional).
- **Data:** profile YAML; processed backlog + runs; optional state branch only containing those files.

**External systems:** GitHub API, AWS Bedrock, Linear GraphQL (optional), Docker host (optional for PHPUnit).

**Primary flows**

1. Schedule/dispatch → checkout repo → `discover` → push/update backlog state.
2. Dispatch `worker` → checkout → read backlog → pipeline → git push → PR → validation commands → update backlog/PR.

### 4.2 Sequence and interaction flows

**(A) Discover (success path)**  
Operator/GHA → checkout → load profile → scan → prioritize → write backlog → (optional) upload artifact / push state branch.

**(B) Worker GO path**  
Pick task → mark `in_progress` → LLM/deterministic steps → gate GO → apply patches → commit → push → create PR → run validators → mark `done` / update PR body.

**(C) Worker NO-GO path**  
Gate fails → no branch or branch deleted → backlog `blocked` or `manual_only` → optional Linear “manual modernization” ticket.

**Failures / retries:** Bedrock failure → retry N times then mark task error with `last_error`; GitHub push conflict → abort with log; validation fail → apply PR policy (draft/close/comment).

### 4.3 Services overview

| Service / integration | Runtime | Responsibility |
|----------------------|---------|----------------|
| `legacy-modernize` CLI | GHA `ubuntu-latest` or local dev | Orchestrates graphs, reads env/profile |
| GitHub Actions | GitHub-hosted | Schedules jobs, secrets, concurrency |
| AWS Bedrock | Regional API | LLM inference for analyze/refactor/failure text |
| GitHub REST | api.github.com | Branches, PRs, comments |
| Linear API | optional | Issue create/link |
| Docker | optional on runner | PHPUnit / static analyzers per profile |

---

## 5. Service drill-down (internal modules)

### 5.1 Definition and capabilities

- **scanner:** Input `REPO_ROOT` + profile patterns; output `List[Finding]`; caps max findings.
- **prioritizer + backlog_store:** Dedupe, rank, persist backlog; locking for worker.
- **impact:** Ripgrep-based recipes; output caller list + scores.
- **validation_runner:** Ordered shell/docker commands from profile; capture stdout/junit.
- **github_pr:** Idempotent branch naming; PR body assembly; optional draft/close.

### 5.2 API (commands and queries)

**Synchronous commands (MVP)**

- `legacy-modernize discover [--profile PATH]`
- `legacy-modernize worker [--profile PATH] [--dry-run] [--max-tasks N]`

**Queries:** read-only inspection via backlog JSON export or `BACKLOG.md` generation (optional).

**Async:** none in MVP (GHA job is the queue); future: webhook-driven worker.

**Constraints:** `max_tasks` default 1; timeouts per recipe step; GitHub rate limit backoff; Bedrock token limits enforced in `input_guard`.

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

**Alerting (post-MVP or manual):** Slack/email on repeated worker failure—optional; MVP relies on GHA failure notifications.

**Logging:** Structured JSON logs per node; correlation id = `github.run_id` + task id; upload logs as workflow artifacts.

### 6.2 Health and resilience

- **`GET /health` / `/ready`** (if FastAPI enabled): process up; optional profile file readable.
- **Retries:** HTTP clients for GitHub/Bedrock with exponential backoff and max attempts.
- **Circuit breaker:** optional future for Bedrock; MVP fail-fast with clear backlog error.
- **Idempotency:** PR creation checks existing open PR for same task key; branch names include run id.

---

## 7. Eventing and Kafka design

**MVP:** **Not applicable.** No Kafka. Events are implicit in **GHA runs**, **git history**, and **backlog/worker_runs** files.

**Future:** If central observability or multi-tenant orchestration is needed, introduce topics (e.g. `modernizer.task.completed`) with schema registry—out of MVP scope.

---

## 8. Data model, persistence, and future DB

### 8.1 Persistence strategy: default file/git, optional SQLite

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

- Many **concurrent workers across machines** (not only GHA `concurrency` + single runner).
- **Central** multi-repo reporting, SLA dashboards, or heavy analytics on history.
- Need **network-attached** DB for security zoning (secrets in Vault, DB in private subnet).

**Sketch (Postgres):** tables `tasks`, `runs`, `findings_archive`, `profiles_versioned`; migrations (Alembic); `SELECT … FOR UPDATE SKIP LOCKED` for worker dequeue.

### 8.6 Retention and history

- **Artifacts:** follow org default (often 90 days) for logs/junit from GHA.
- **State branch:** retained until operator prunes; consider tagging `backlog-snapshot-YYYYMMDD` before risky profile changes (JSON or SQLite file).
- **Git history** on the state branch remains the audit trail for persisted backlog changes.
- **SQLite:** same retention as JSON file; optionally `VACUUM` or snapshot copy before profile migrations.

---

**MVP:** Instrument **operational counters** only (via logs/artifacts or simple `worker_runs.jsonl` parsing): tasks completed, PRs opened, PRs merged (manual tag), NO-GO rate. **No Amplitude** in MVP.

**Future:** Dashboard on PR acceptance rate, time-to-review—derive from GitHub API.

---

## 10. Rollout, risk, and change management

**Rollout:** P0–P4 phased plan (discover-only → worker dry-run → PR on fork/canary → narrow pattern on monolith → scheduled worker with `max_tasks=1`); feature flag via profile (`enable_pr: false` dry-run) and GHA inputs.

**Rollback:** Disable scheduled worker; revert profile pattern additions; close open agent branches if needed.

**Risks:** Bad refactor → mitigated by validation + no auto-merge + narrow patterns. Token cost → `max_tasks`, schedule frequency. Wrong caller count → conservative NO-GO.

---

## 11. Cross-references and governance

- **Documents:** `docs/prd.md`, `docs/deployment.md`, `specs/README.md` (engineering REQ traceability, when added).
- **Decision log:** Record major tradeoffs (Mode A vs B, state branch vs artifacts, Bedrock vs other LLM) in `specs/implementation/decisions.md` or ADRs.
- **Tickets:** Map EPICs to MVP slices (discover, worker dry-run, first PR) in the team’s issue tracker.

### 11.1 Architectural decision records (ADR summary)

| ID | Decision | Status | Notes |
|----|----------|--------|-------|
| **ADR-001** | **No network DB required**; default **git + JSON** backlog; **optional SQLite** single-file store | Accepted | See [§8.1](#81-persistence-strategy-default-filegit-optional-sqlite), [§8.2](#82-persistence-options-ranked) option D. |
| **ADR-002** | **Mode A deployment** — workflows live in target monolith repo | Accepted | Simplest `REPO_ROOT`; see diagram [§4.0.2](#402-deployment--mode-a-recommended-mvp). Mode B (tool repo + PAT) documented separately. |
| **ADR-003** | **Dedicated state branch** preferred over committing backlog to `main` | Accepted | Reduces noise on default branch; aligns with [§8.2](#82-persistence-options-ranked) options A/D. |
| **ADR-004** | **LangGraph** for orchestration (discovery graph vs worker graph) | Accepted | Clear separation of inventory vs transformation; checkpointing optional later. |
| **ADR-005** | **AWS Bedrock** as primary LLM provider for MVP | Proposed | Alternatives: OpenAI API, Azure OpenAI—abstract via `LlmClient` interface. |
| **ADR-006** | **One task per worker invocation** by default (`tasks_per_invocation: 1`) | Accepted | Controls cost and review load; explicit override for rare bulk experiments. |
| **ADR-007** | **Impact analysis via ripgrep recipes** in profile, not full LSP in MVP | Accepted | Faster to ship; known false positives—conservative NO-GO mitigates. |
| **ADR-008** | **Human merge only** — no auto-merge | Accepted | Non-negotiable for regulated / high-risk codebases. |
| **ADR-009** | **Kafka / event bus** — not used in MVP | Accepted | GHA + git + JSONL sufficient; see [§7](#7-eventing-and-kafka-design). |
| **ADR-010** | **SDD specs (`specs/mvp`)** for engineering this repo only, not loaded by runtime agent | Accepted | Runtime = code + profile + prompts; reduces coupling. |

Long-form ADRs (problem, options, outcome) should be added under `specs/implementation/decisions/` as `ADR-00x-title.md` when implementation starts.

---

## Phased rollout reference (P0–P4)

| Phase | Goal | Success signal |
|-------|------|----------------|
| **P0** | CI green on `discover` only; backlog visible (state branch or artifact) | Scheduled discover completes; backlog non-empty on real repo |
| **P1** | `worker --dry-run` on `workflow_dispatch` | JSON report attached; NO-GO paths exercised |
| **P2** | Real branch + PR on fork or canary directory if available | One PR merged manually after review |
| **P3** | Real PR on monolith narrow pattern (single high-priority pattern / REQ) | One small PR merged; post-merge no incident |
| **P4** | Enable schedule for worker (e.g. weekly) with `max_tasks=1` | Steady trickle of PRs |

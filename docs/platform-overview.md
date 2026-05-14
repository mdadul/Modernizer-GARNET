# Platform overview — multi-repo modernization

This document describes the **intended product shape**: many repositories, each with its own profile and docs, orchestrated by automation (cron / queue / workers) and multiple agent roles. Slack notifications are **out of scope for now** (integration exists but stays disabled by default).

---

## 1. Goals

| Goal | Mechanism |
|------|-----------|
| Any number of target repos | **Registry** YAML: one row per repo (`id`, `repo_root`, `profile`, `pattern_docs`). |
| Repo-specific “how we modernize” | **Profile YAML** per repo + **pattern docs** (Markdown) listed in the registry. |
| Human + AI guardrails first | **Governance** phase produces a do/don’t / best-practice checklist before aggressive discovery. |
| Steady intake, not “everything at once” | **Discovery** stamps `meta.collection_month` (`YYYY-MM`) and/or `meta.target_week` (ISO week, e.g. `2026-W20`); cap new tasks with dashboard fields or `max_new_tasks` on API bodies. |
| One change at a time | **`policies.tasks_per_invocation`** (default 1) drives worker batch size when API omits `max_tasks`; autonomous scheduler still uses profile default. |
| Safe automation | **Preflight** (clean tree, fetch), **validation** steps in profile, **draft PRs** / human-loop defaults. |
| Review feedback | **PR review sweep** (`kind: pr_review`): fetches inline review comments, posts threaded replies (optional Bedrock draft). **`POST /api/github/webhook`** (signed with `MODERNIZER_GITHUB_WEBHOOK_SECRET`) can enqueue sweeps on `pull_request_review` / `pull_request_review_comment` for repos whose `github_repository` matches the payload. |

---

## 2. User-facing flow (web dashboard + files)

### 2.0 Web dashboard (primary control plane)

Operators add repositories through **`modernize-web`** and the Vite SPA; paths are stored under **`MODERNIZER_WEB_DATA`** (`web_repos.json`). The **Agent** tab (or `POST /api/dashboard/repos/{repo_id}/agent-jobs`) runs **governance** (optional), **discover**, **worker**, **pr_review**, or a full **run_cycle** / **first_start**. The tab shows **quota usage** (discover / worker / PR review per UTC day and ISO week) and optional **dashboard overrides** for caps (else `RepoProfile.orchestration`). Enable **autonomous** on a repo to let the server scheduler pick **worker-only** vs **discover** jobs based on backlog depth and quotas.

**HTTP example (run cycle)**

```bash
export RID=<repo-uuid-from-catalog>
curl -sS -X POST "http://127.0.0.1:8765/api/dashboard/repos/$RID/agent-jobs" \
  -H "Content-Type: application/json" \
  -d '{"kind":"run_cycle","dry_run":false,"skip_governance":true,"skip_discover":false}'
# Poll: GET http://127.0.0.1:8765/api/dashboard/repos/$RID/agent-jobs/{job_id}
```

Packaged helper (same API): `modernizer-run-web-job --base-url http://127.0.0.1:8765 --repo-id $RID --kind run_cycle`.

**Registry YAML** (`data/registry.example.yaml`) remains useful as a **catalog of paths** for documentation and tooling; fleet-scale automation without the dashboard should call **`GET /api/registry`** or run **one agent job per repo** via `modernizer-run-web-job` / `curl` (the Typer **`modernize`** CLI was removed in v0.2.0 — see [CHANGELOG.md](../CHANGELOG.md)).

### 2.1b Registry YAML (optional — path catalog for fleets)

1. **Checkout** each repo on the server (plain `git clone` / `git pull`).
2. **Copy** `data/registry.example.yaml` to e.g. `data/registry.yaml`.
3. Add an entry:

   - `id` — stable key.
   - `repo_root` — path to the clone (absolute on server, or relative to the registry file’s directory).
   - `profile` — path to that repo’s `RepoProfile` YAML.
   - `pattern_docs` — list of Markdown files describing **new patterns** and migration notes for *this* repo.

4. **Pattern doc** content should explain: what legacy looks like, what “good” looks like, risks, and links to internal standards. See `docs/repos/README.md`.

### 2.2 Governance agent (Bedrock)

Run once per repo from the **Agent** tab (**Governance only** job) or synchronous **`POST /api/governance`** with `profile`, `output`, `pattern_docs[]`, optional `repo_root`, `dry_run`, `no_llm`.

With **`AWS_REGION`** (or `bedrock.region` in the profile) set, **`agents.governance_llm_enabled: true`** (default) calls **Bedrock** to author Markdown with fixed section headers. If the model output is too short, Bedrock is unavailable, or you set **`no_llm: true`**, the API falls back to the **deterministic template** from `render_governance_markdown`. Use **`dry_run: true`** to skip Bedrock unless `subagents.run_llm_in_dry_run` is true.

Point **`agents.governance_doc_path`** at the written file so the discovery agent can read that excerpt during monthly refinement.

### 2.3 Discovery agent (regex + Bedrock refine)

Use the **Agent** tab (**Discover only** or **`run_cycle`**) or **`POST /api/discover`** with JSON:

`repo_root`, `profile`, optional `backlog`, `runs_log`, `collection_month`, `collection_week`, `max_new_tasks`, `dry_run`.

- With **`agents.discovery_llm_enabled: true`** (default) and a region configured, the **Discovery refinement** step sends a capped batch of findings plus an optional governance excerpt to Bedrock and expects JSON `finding_ids` (subset, ordered). On failure or **`dry_run: true`** (unless `run_llm_in_dry_run`), refinement is skipped and raw scan results pass through.

- New tasks get `meta.collection_month` when `collection_month` is set, and `meta.target_week` when `collection_week` is set (both may be set together).
- Older backlog rows are unchanged; merge rules still skip `in_progress` / `done` / `blocked`.

### 2.4 Worker (implementation agents + PR + tests)

Use **Agent** (**Worker only** or **`run_cycle`**) or **`POST /api/worker`** / **`POST /api/run-cycle`** with `repo_root`, `profile`, optional `collection_month`, `worker_target_week`, `max_tasks`, `dry_run`.

- **`max_tasks`**: if omitted, the worker uses **`policies.tasks_per_invocation`** from the profile (same for **`POST /api/worker`** and **`POST /api/run-cycle`**).
- **Month filter**: `policies.worker_collection_month` or request `collection_month` — only `queued` tasks whose `meta.collection_month` matches.
- **Week filter**: `policies.worker_target_week` or `worker_target_week` — only tasks whose `meta.target_week` matches. If a month filter is set, the week filter is not applied for that run (month wins).

**Git (stable base):** set `github.sync_before_task: true` so each worker invocation **fetches** `github.remote_name` and fast-forwards (or merge/rebase per `github.sync_strategy`) local `github.base_branch` before creating the agent branch. Set `base_branch` to `main` or `master` to match the target repo.

**Branch names:** optional `github.branch_name_template` with placeholders `{prefix}`, `{task_short}`, `{pattern_slug}`, `{iso_week}`, `{date}` (see `graphs/agent_branch.py`).

The worker graph runs **Analyst → Architect → Engineer** (when `subagents.enabled`), optional deterministic **repo prefetch** before Engineer, **validation** from the profile, then **PR**. **Slack** is skipped unless `slack.enabled: true`.

### 2.5 Multi-repo automation

Operate **one repo per dashboard row** (each with its own `repo_id`) and use **`modernizer-run-web-job`** or **`curl`** in your orchestrator. **`GET /api/registry`** lists rows from a registry YAML path for reporting only.

---

## 3. Cron, queue, process, sandbox

| Concern | Suggestion |
|---------|------------|
| **Cron** | Prefer **autonomous** in the dashboard, or GitHub Actions calling **`modernizer-run-web-job`** / **`curl`** against `modernize-web` (see [docs/snippets/gha-trigger-agent-job.yml](snippets/gha-trigger-agent-job.yml)). Use `max_tasks: 1` in API bodies or profile `tasks_per_invocation: 1`. |
| **Queue** | Backlog JSON is the queue; optional future: Redis/SQS — same semantics (`queued` → `in_progress` → `done` / `error`). |
| **Process** | One OS process per worker invocation keeps blast radius small; **`modernize-web`** runs agent jobs in background threads. |
| **Sandbox** | Run validation in **CI** on the PR (target repo workflows). Host agent uses **preflight** + read-only except agent branch. Optional: Linux namespaces / dedicated CI runner for `php -l`, unit tests. |
| **Stuck tasks** | **Agent** tab **Recover stale in_progress** or **`POST /api/dashboard/repos/{id}/recover-stale`**. |

Example weekly workflow (trigger a remote **`modernize-web`**; secrets `MODERNIZER_BASE_URL`, `MODERNIZER_REPO_ID`):

See **[docs/snippets/gha-trigger-agent-job.yml](snippets/gha-trigger-agent-job.yml)** for a full copy-paste job.

---

## 4. Agent roles and JSON contracts

Subgraph: `src/legacy_modernizer/graphs/worker.py` (`pick` → impact gate → analyst → architect → engineer → PR → validate).

| Operator language | Responsibility | Code |
|-------------------|----------------|------|
| Think / orient | Repo modernization context, principles, pattern hints | `graphs/subagents/modernization_context.py` |
| Intake / discover | Scan + optional LLM refine → backlog | `graphs/discovery.py`, `graphs/agents/discovery_agent.py` |
| Analyze | Risk, failure modes, go / no-go | `graphs/subagents/analyst.py` |
| Plan | Files, constraints, steps, optional `subtasks` | `graphs/subagents/architect.py` |
| Code | Patches + sanitize + optional multi-round engineer | `graphs/subagents/engineer.py` |
| Bounded read / search | Prefetch and `graphs/repo_prefetch.py` (rg + capped reads) | `legacy_modernizer.tools`, `services/guardrails.py` |

**JSON contracts:** Pydantic models in `src/legacy_modernizer/graphs/subagent_schemas.py`. After Bedrock returns text, `invoke_llm_json` parses JSON; `maybe_repair_llm_json` performs **one** repair pass on parse failure.

---

## 5. Guardrails and human-loop matrix

**Guardrail chain (defense in depth):** prompt clamp / redaction (`guardrails.max_llm_user_chars`) → model → JSON parse + schema validate → path sanitize + optional `write_glob_allowlist` → `assert_write_path_allowed` on disk writes → task caps (`max_patch_files_per_task`, `max_engineer_file_bytes`, `max_tool_calls_per_task`, prefetch caps) → `validation_steps` on the PR branch. Bedrock read timeout: `guardrails.bedrock_timeout_sec`.

**`human_loop.publish_mode` vs outcomes**

| Mode | Impact gate NO-GO / analyst veto | Engineer yields no writes after sanitize | Validation fails |
|------|----------------------------------|-------------------------------------------|------------------|
| `draft_pr` | No PR; task `blocked` | PR opened **draft** (empty patch banner in body) | Task `error`; PR stays open |
| `ready_pr` | No PR; task `blocked` | PR opened **draft** when zero writes (safety) | Task `error`; GitHub follow-up per `policies.on_validation_failure` (`comment_pr` / `draft_pr` / `noop`) |
| `branch_only` | No branch push for blocked path | Push branch; no PR | Task `error` (no auto-fix) |

Critical-path impact can force **draft** or **block** via `human_loop.critical_path_publish`.

---

## 6. PR review comments

**Implemented (reply sweep):** `POST …/agent-jobs` with `{"kind":"pr_review","dry_run":false}` runs `src/legacy_modernizer/services/pr_review_sweep.py`: lists inline review comments and posts threaded replies. When the profile has **`github.use_gh_cli: true`** and **`gh`** is installed, listing and replies use **`gh api`** from the clone (same **`gh auth login`** as `gh pr create`); otherwise **`GH_TOKEN` / `GITHUB_TOKEN`** and the REST client are used. **`POST /api/github/webhook`** (HMAC `sha256`, secret `MODERNIZER_GITHUB_WEBHOOK_SECRET`) updates `agent_webhook_last_at` for matching repos and may enqueue `pr_review` on `pull_request_review` / `pull_request_review_comment` events.

**Not implemented (full triage + code fix loop):** automatically editing the PR branch from arbitrary review feedback remains out of scope; the worker graph still owns code changes with human-reviewed PRs.

**Validation failure policy:** After `validation_steps`, `policies.on_validation_failure` can post a PR issue comment (`comment_pr`), force draft (`draft_pr`), or skip (`noop`) — see `graphs/worker.py` (`_validation_policy_node`). With **`github.use_gh_cli: true`**, those GitHub writes use **`gh api`** as well.

---

## 6b. Glossary — macro vs micro agents

| Operator term | Meaning in this repo |
|----------------|----------------------|
| **Ticket planner** | Macro **discover** job (regex scan + optional LLM refine + backlog merge). |
| **Task analyzer** | Micro **impact gate** + **Planner** + **Analyst** inside `run_worker` per picked task. |
| **Implementer** | Micro **Architect → Engineer → validate → PR** in `run_worker`. |
| **Reviewer (PR comments)** | Macro **`pr_review`** job (fetch comments, reply); not the same as human GitHub reviewers. |

---

## 7. UI

The production control plane is the **Vite + React** app under **`web/`** (see project README). A minimal static placeholder under **`ui/`** (`ui/README.md`) remains for field sketches only. The **Agent** tab includes **orchestration quota** readouts and optional override fields (saved with other repo settings), job kinds including **PR review sweep**, and the same autonomous controls as before.

---

## 8. Related docs

- [deployment-server.md](deployment-server.md) — local server, `gh`, clone layout.
- [repos/README.md](repos/README.md) — pattern doc convention.

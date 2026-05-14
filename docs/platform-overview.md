# Platform overview — multi-repo modernization

This document describes the **intended product shape**: many repositories, each with its own profile and docs, orchestrated by automation (cron / queue / workers) and multiple agent roles. Slack notifications are **out of scope for now** (integration exists but stays disabled by default).

---

## 1. Goals

| Goal | Mechanism |
|------|-----------|
| Any number of target repos | **Registry** YAML: one row per repo (`id`, `repo_root`, `profile`, `pattern_docs`). |
| Repo-specific “how we modernize” | **Profile YAML** per repo + **pattern docs** (Markdown) listed in the registry. |
| Human + AI guardrails first | **Governance** phase produces a do/don’t / best-practice checklist before aggressive discovery. |
| Steady intake, not “everything at once” | **Discovery** stamps `meta.collection_month` (`YYYY-MM`) and/or `meta.target_week` (ISO week, e.g. `2026-W20`); cap new tasks with `--max-new-tasks`. |
| One change at a time | **`policies.tasks_per_invocation`** (default 1) drives worker batch size when CLI/API omit `--max-tasks`; cron can still run weekly with `max_tasks: 1`. |
| Safe automation | **Preflight** (clean tree, fetch), **validation** steps in profile, **draft PRs** / human-loop defaults. |
| Review feedback | **PR comment loop** (design + stub): triage → verify → implement or reply — **never blind application**. A future webhook-driven loop may resume LangGraph work from PR comments; not required for the web-first autonomous MVP. |

---

## 2. User-facing flow (web dashboard + files)

### 2.0 Web dashboard (primary control plane)

Operators add repositories through **`modernize-web`** and the Vite SPA; paths are stored under **`MODERNIZER_WEB_DATA`** (`web_repos.json`). The **Agent** tab (or `POST /api/dashboard/repos/{repo_id}/agent-jobs`) runs **governance** (optional), **discover**, **worker**, or a full **run_cycle** / **first_start** without manually assembling legacy `/api/worker` JSON. Enable **autonomous** on a repo to let the server scheduler repeat discover+worker on a configurable interval.

**HTTP example (run cycle)**

```bash
export RID=<repo-uuid-from-catalog>
curl -sS -X POST "http://127.0.0.1:8765/api/dashboard/repos/$RID/agent-jobs" \
  -H "Content-Type: application/json" \
  -d '{"kind":"run_cycle","dry_run":false,"skip_governance":true,"skip_discover":false}'
# Poll: GET http://127.0.0.1:8765/api/dashboard/repos/$RID/agent-jobs/{job_id}
```

Packaged helper (same API): `modernizer-run-web-job --base-url http://127.0.0.1:8765 --repo-id $RID --kind run_cycle`.

The **`modernize`** CLI below remains supported for registry-scale automation and docs compatibility; treat it as **secondary** to the dashboard for single-repo workflows.

### 2.1 Add a repository

1. **Checkout** the repo on the server (or use `modernize clone-workspace`).
2. **Copy** `data/registry.example.yaml` to e.g. `data/registry.yaml`.
3. Add an entry:

   - `id` — stable key.
   - `repo_root` — path to the clone (absolute on server, or relative to the registry file’s directory).
   - `profile` — path to that repo’s `RepoProfile` YAML.
   - `pattern_docs` — list of Markdown files describing **new patterns** and migration notes for *this* repo (what the UI would eventually capture).

4. **Pattern doc** content should explain: what legacy looks like, what “good” looks like, risks, and links to internal standards. See `docs/repos/README.md`.

### 2.2 Governance agent (Bedrock)

Run once per repo (or when profile/pattern docs change):

```bash
modernize governance \
  --profile path/to/profile.yaml \
  --output data/governance/my-service.md \
  --pattern-doc docs/repos/my-service/patterns.md
```

With **`AWS_REGION`** (or `bedrock.region` in the profile) set, **`agents.governance_llm_enabled: true`** (default) calls **Bedrock** to author Markdown with fixed section headers. If the model output is too short, Bedrock is unavailable, or you pass **`--no-llm`**, the CLI falls back to the **deterministic template** from `render_governance_markdown`. Use **`--dry-run`** to skip Bedrock unless `subagents.run_llm_in_dry_run` is true.

Point **`agents.governance_doc_path`** at the written file so the discovery agent can read that excerpt during monthly refinement.

### 2.3 Discovery agent (regex + Bedrock refine)

Scheduled (e.g. 1st of month): scan with regex, then optionally **re-rank/filter** findings with Bedrock before backlog merge:

```bash
modernize discover \
  --repo-root /path/to/clone \
  --profile path/to/profile.yaml \
  --collection-month 2026-05 \
  --collection-week 2026-W20 \
  --max-new-tasks 40
```

- With **`agents.discovery_llm_enabled: true`** (default) and a region configured, the **Discovery refinement** step sends a capped batch of findings plus an optional governance excerpt to Bedrock and expects JSON `finding_ids` (subset, ordered). On failure or **`--dry-run`** (unless `run_llm_in_dry_run`), refinement is skipped and raw scan results pass through.

- New tasks get `meta.collection_month` when `--collection-month` is set, and `meta.target_week` when `--collection-week` is set (both may be set together).
- Older backlog rows are unchanged; merge rules still skip `in_progress` / `done` / `blocked`.

### 2.4 Worker (implementation agents + PR + tests)

Pick tasks by **month** or **week** metadata (CLI flags override profile defaults):

```bash
modernize worker \
  --repo-root /path/to/clone \
  --profile path/to/profile.yaml \
  --collection-month 2026-05
```

```bash
modernize worker \
  --repo-root /path/to/clone \
  --profile path/to/profile.yaml \
  --worker-target-week 2026-W20
```

- **`--max-tasks`**: if omitted, the worker uses **`policies.tasks_per_invocation`** from the profile (same behavior for **`POST /api/worker`** and **`POST /api/run-cycle`** when `max_tasks` is omitted).
- **Month filter**: `policies.worker_collection_month` or `--collection-month` — only `queued` tasks whose `meta.collection_month` matches.
- **Week filter**: `policies.worker_target_week` or `--worker-target-week` — only tasks whose `meta.target_week` matches. If a month filter is set, the week filter is not applied for that run (month wins).

**Git (stable base):** set `github.sync_before_task: true` so each worker invocation **fetches** `github.remote_name` and fast-forwards (or merge/rebase per `github.sync_strategy`) local `github.base_branch` before creating the agent branch. Set `base_branch` to `main` or `master` to match the target repo.

**Branch names:** optional `github.branch_name_template` with placeholders `{prefix}`, `{task_short}`, `{pattern_slug}`, `{iso_week}`, `{date}` (see `graphs/agent_branch.py`).

The worker graph runs **Analyst → Architect → Engineer** (when `subagents.enabled`), optional deterministic **repo prefetch** before Engineer, **validation** from the profile, then **PR**. **Slack** is skipped unless `slack.enabled: true`.

### 2.5 Run all enabled repos

```bash
modernize run-registry --registry data/registry.yaml
```

Optional: `--repo-id example-service` for a single entry.

---

## 3. Cron, queue, process, sandbox

| Concern | Suggestion |
|---------|------------|
| **Cron** | **Weekly MVP (one PR):** e.g. GitHub Actions `schedule: cron: '0 7 * * 1'` (Mondays 07:00 UTC) calling `modernize run-cycle` with **`--max-tasks 1`** (or rely on profile `tasks_per_invocation: 1`), **`github.sync_before_task: true`**, and the same **`--collection-month`** / **`--collection-week`** / **`--worker-target-week`** you used at intake. Separate monthly `discover` jobs remain valid. |
| **Queue** | Backlog JSON is the queue; optional future: Redis/SQS — same semantics (`queued` → `in_progress` → `done` / `error`). |
| **Process** | One OS process per worker invocation keeps blast radius small; use `systemd` `Type=oneshot` + timer. |
| **Sandbox** | Run validation in **CI** on the PR (target repo workflows). Host agent uses **preflight** + read-only except agent branch. Optional: Linux namespaces / dedicated CI runner for `php -l`, unit tests. |
| **Stuck tasks** | `modernize recover-stale` re-queues stale `in_progress` claims after crashes. |

Example weekly workflow snippet (in the **target** repo, after installing `legacy-modernizer`):

```yaml
on:
  schedule:
    - cron: "0 7 * * 1"
jobs:
  modernize-weekly:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - run: pip install -e path/to/legacy-modernizer
      - run: |
          modernize run-cycle --repo-root . --profile data/profiles/my.yaml \
            --collection-week "${WEEK_LABEL}" --worker-target-week "${WEEK_LABEL}"
        env:
          WEEK_LABEL: "2026-W20"
```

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
| `ready_pr` | No PR; task `blocked` | PR opened **draft** when zero writes (safety) | Task `error` per `policies.on_validation_failure` |
| `branch_only` | No branch push for blocked path | Push branch; no PR | Task `error` (no auto-fix) |

Critical-path impact can force **draft** or **block** via `human_loop.critical_path_publish`.

---

## 6. PR review comments (planned behavior)

Stub: `src/legacy_modernizer/integrations/github_reviews.py`.

Intended pipeline:

1. **List** unresolved review comments on the open PR.
2. **Triage agent** — valid bug/style/security vs nitpick vs incorrect (with short rationale).
3. **Verifier agent** — ensures proposed change passes tests and matches governance checklist.
4. **Implementer** — applies patch, pushes commits to the same branch.
5. **Responder** — if comment is invalid, add a PR comment explaining why (with evidence), without changing code.

This is **not** implemented end-to-end yet; the worker already enforces **tests via `validation_steps`** before marking a task done.

---

## 7. UI (placeholder)

Until a web UI ships, the **registry + Markdown pattern docs** are the source of truth. A minimal static placeholder lives under `ui/` (see `ui/README.md`) to illustrate fields a future app would POST into registry generation or a small API.

---

## 8. Related docs

- [deployment-server.md](deployment-server.md) — local server, `gh`, clone layout.
- [repos/README.md](repos/README.md) — pattern doc convention.

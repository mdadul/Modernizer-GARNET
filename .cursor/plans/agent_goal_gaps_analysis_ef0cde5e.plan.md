---
name: Agent goal gaps analysis
overview: "Product direction: autonomous modernization agent operated entirely from the web (add repo → configure → first start), then continuous discovery/worker execution aligned with the platform pipeline. CLI: deprecate in docs first; remove entry points only after web parity. Supersedes pure gap-analysis framing with this execution-oriented roadmap."
todos:
  - id: web-onboarding-ux
    content: "Design/implement guided flow: add repo → profile/pattern/governance setup in UI → validate paths/Bedrock hints"
    status: completed
  - id: first-start-orchestration
    content: "`Start agent` (first run) triggers ordered pipeline—governance (if enabled) → discover/refine → initial backlog; persist state in repo store + profile"
    status: completed
  - id: dashboard-worker-jobs
    content: Dashboard API + SPA for worker/run-cycle (job model, SSE or poll) using stored `repo_root`/`profile`/backlog paths—no raw path forms for operators
    status: completed
  - id: autonomous-loop
    content: Background scheduler or job queue (interval or webhook) to repeat discover caps + worker `tasks_per_invocation` without manual clicks—policy-driven
    status: completed
  - id: cli-deprecation-phase1
    content: "Docs/README/platform-overview: web-first; mark `modernize` as legacy/CI-only until web parity; keep GHA examples working during transition"
    status: completed
  - id: cli-removal-phase2
    content: After parity—remove or shrink CLI (`pyproject` scripts), replace CI examples with `curl`/REST or small internal runner calling same services
    status: completed
  - id: pr-comment-loop-followup
    content: Optional later—PR comment webhook loop (platform §5) once autonomous core is stable
    status: completed
isProject: false
---

# Web-first autonomous agent (updated plan)

## Stakeholder direction (new)

- **Autonomous product agent:** After initial setup, the system should drive **governance → discovery → worker** (and repeats per profile policies) without requiring terminal use for normal operation.
- **Operator surface = Web UI only** for the happy path: **add repo → setup config → start agent the first time**; subsequent work is **scheduled or continuous** based on the same modernization plan (backlog months/weeks, `tasks_per_invocation`, caps).
- **CLI:** You chose **deprecate in docs first**, then **delete CLI in a later phase** once web parity is proven—CI examples in [docs/platform-overview.md](docs/platform-overview.md) keep working during transition, then migrate to REST or a minimal runner.

---

## How this maps to the earlier gap analysis


| Prior gap                                | How this plan addresses it                                                                                     |
| ---------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Dashboard does not call worker/run-cycle | **First-class dashboard worker jobs** (new routes + SPA)—operators never need `/api/worker` with manual paths. |
| “Same flows as CLI”                      | Web becomes the **canonical** path; CLI documented as transitional.                                            |
| PR comment loop stub                     | **Follow-up** after autonomous core; not required for “first start” MVP.                                       |
| Skills vs `StateGraph`                   | Unchanged technically; optional doc note when touching worker—**not** a blocker for web autonomy.              |


---

## Target operator journey (web)

1. **Add repository** — Existing GitHub import / manual paths ([web](web/) + [dashboard routes](src/legacy_modernizer/dashboard/routes/)); ensure catalog stores everything needed to resolve `repo_root`, `profile`, backlog, runs paths under `MODERNIZER_WEB_ROOT` when enforced.
2. **Setup config** — UI for pattern intents, long guidance, profile fields that today live in YAML-only edits: surface **governance path**, **collection month/week defaults**, **Bedrock/LLM toggles**, **human_loop.publish_mode**, caps—either embedded forms or “edit profile” with validation against [RepoProfile](src/legacy_modernizer/profile.py).
3. **Start agent (first time)** — Single primary CTA that:
  - Runs **preflight** checks (clean tree policy, path lock) with clear errors in UI.
  - Invokes **orchestrated sequence**: optional governance generation → `run_discover` with profile flags → optional immediate **worker** pass (`run_worker` or `run_cycle` semantics) using `policies.tasks_per_invocation`.
4. **Autonomous thereafter** — Server-side **scheduler or job queue** (new component): periodic discover (respect `--max-new-tasks` / profile caps) + worker invocations; status surfaces on board + **Run history** (existing `worker_runs.jsonl` reads). Operator intervenes only for failures, PR review in GitHub, or policy changes—not for every cycle.

```mermaid
flowchart TB
  subgraph web [Web_UI]
    A[Add_repo]
    C[Setup_config]
    S[Start_agent_first_time]
  end
  subgraph api [Dashboard_API]
    O[Orchestrator_service]
    J[Job_queue_or_scheduler]
  end
  subgraph graphs [Existing_graphs]
    G[governance_optional]
    D[run_discover]
    W[run_worker]
  end
  A --> C --> S --> O
  O --> G --> D --> W
  J --> D
  J --> W
```



---

## Phased CLI strategy (per your answer)

- **Phase 1 — Deprecate:** README, [docs/platform-overview.md](docs/platform-overview.md), and [docs/TECHNICAL_DESIGN_MVP.md](docs/TECHNICAL_DESIGN_MVP.md) state that **the dashboard is the primary control plane**; `modernize` / `modernize-web` split is transitional; GHA snippets may still call CLI until templates are updated.
- **Phase 2 — Remove:** After automated tests and at least one release prove web-only operations, remove or narrow `[project.scripts]` in `pyproject.toml`, replace CI docs with **authenticated REST** calls to the same FastAPI handlers (or a tiny `python -m legacy_modernizer.run_job` that only wraps HTTP).

---

## Technical building blocks (reuse, do not rewrite graphs)

- **Discovery / worker logic** stays in [src/legacy_modernizer/graphs/](src/legacy_modernizer/graphs/)—new code is **orchestration + HTTP + persistence of job state**, not a second agent framework.
- **Existing** [src/legacy_modernizer/web_server.py](src/legacy_modernizer/web_server.py) `POST /api/worker` and `POST /api/run-cycle` are internal references; dashboard should call **new** `/api/dashboard/...` endpoints that resolve paths from [store](src/legacy_modernizer/dashboard/store.py) and enforce workspace rules.

---

## Out of scope for first autonomous MVP (unless you expand)

- Full **PR comment triage loop** (webhook + reply agent).
- **Linear** integration.
- Replacing **LangGraph `StateGraph`** with `create_agent()` (unnecessary for this product goal).

---

## Risks / constraints

- **Long-running jobs:** Worker and discover can exceed HTTP timeouts—use **async jobs + polling/SSE** (same pattern as [analyze_jobs](src/legacy_modernizer/dashboard/services/analyze_jobs.py)).
- `**MODERNIZER_WEB_ROOT`:** All roots must remain enforceable for multi-tenant safety.
- **Autonomy vs safety:** Profile `autonomy` / `human_loop` must remain visible in UI so “autonomous” does not mean silent override of draft-PR defaults.

This document is the **iterated product plan**; implementation begins only after you explicitly ask to execute (separate from plan mode).
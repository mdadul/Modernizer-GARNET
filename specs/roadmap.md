# Roadmap — Legacy Modernizer (GARNET)

Phases are ordered by dependency, not by calendar. Each phase is small enough to ship and test independently. Do not start a phase until the previous one is stable.

---

## Phase 0 — Solid foundation (done)

Core pipeline is running end-to-end in production.

- [x] LangGraph Discovery pipeline (pattern scan → LLM refine → backlog write)
- [x] LangGraph Worker pipeline (pick → supervisor → code_review → PR → validate)
- [x] FastAPI backend (`modernize-web`) with SSE job streaming
- [x] React dashboard (repos, patterns, analysis, board, agent tabs)
- [x] Per-repo YAML profiles with guardrails
- [x] GitHub PR creation (`gh` CLI + REST)
- [x] Autonomous scheduler with daily/weekly quotas
- [x] PR review sweep (`kind: pr_review`)
- [x] Middleware stack (retry, summarization, context editing, tool retry)
- [x] Design pattern docs and code-review node

---

## Phase 1 — Reliability and observability

Make the existing pipeline trustworthy enough to run unattended on real repos.

- [ ] **Structured run logging**: persist per-node timing and token counts to `worker_runs.jsonl`; expose in dashboard board view
- [ ] **Job health endpoint**: surface stuck `in_progress` tasks in `/api/health` response
- [ ] **Retry budget tracking**: expose retry counts per task in backlog; flag tasks that exhaust retries
- [ ] **LangSmith trace links**: include trace URL in job SSE summary events when tracing is enabled
- [ ] **Test coverage gaps**: add pytest coverage for worker graph nodes, guardrails, and backlog locking

---

## Phase 2 — Multi-language support

Remove the implicit PHP-only assumptions so any language can be targeted with a profile.

- [ ] **Language-agnostic scanner**: move PHP-specific default patterns out of `scanner.py` into the example profile; `default_patterns` becomes empty unless the profile specifies a language preset
- [ ] **Validation recipe library**: add example recipes for Python (`pytest`, `mypy`), JavaScript (`eslint`, `vitest`), Java (`mvn test`) alongside the existing PHP recipes
- [ ] **Profile generator**: when a user adds a new repo via the dashboard, run a lightweight language detection heuristic and pre-populate the profile with the right preset
- [ ] **Pattern doc templates**: add starter Markdown templates for common modernization goals (dependency upgrades, test framework migrations, SQL safety)

---

## Phase 3 — Smarter discovery

Improve signal-to-noise in the backlog so the worker spends time on high-value tasks.

- [ ] **Intent-based discovery tuning**: allow profiles to specify negative examples ("do not flag X") and feed them into the LLM refinement prompt
- [ ] **Duplicate suppression**: hash-based deduplication of findings across discovery runs; surface "already fixed" findings separately
- [ ] **Priority scoring UI**: show the priority score and its components (severity, blast radius estimate, pattern weight) on the Board tab
- [ ] **Batch accept/reject**: let the operator accept or reject groups of findings from the Analysis tab before they enter the backlog

---

## Phase 4 — Engineer quality improvements

Raise the merge rate of agent PRs by making the Engineer subagent smarter and safer.

- [ ] **Prefetch budget control**: make `repo_prefetch` configurable (max files, max bytes) in the profile and expose current usage in job events
- [ ] **Multi-round engineer**: implement the optional subtask loop in the Worker pipeline for tasks that require changes across many files
- [ ] **Patch sanitization metrics**: log how many lines were stripped by the sanitizer; alert when the ratio is high (indicates prompt drift)
- [ ] **Test generation**: optional Engineer step that appends or updates unit tests for changed functions; gated by `subagents.generate_tests: true` in profile

---

## Phase 5 — Closed-loop PR feedback

Let review comments inform the next worker cycle without requiring manual re-queuing.

- [ ] **Review comment triage**: classify inline PR comments as "must fix", "suggestion", or "informational" using an LLM pass
- [ ] **Auto re-queue on blocking comments**: when a PR has unresolved blocking comments and is not merged after N days, create a follow-up backlog task with the comment context attached
- [ ] **PR comment → task context**: pass the original review thread into the next worker run so the Engineer has the reviewer's intent
- [ ] **Merge rate dashboard**: track open PRs, time-to-merge, and closed-without-merge rate per pattern in the board view

---

## Phase 6 — Multi-repo fleet operations

Scale to managing many repos from a single server.

- [ ] **Registry-driven batch jobs**: `POST /api/registry/run-cycle` triggers discover+worker across all enabled registry entries with per-repo concurrency limits
- [ ] **Cross-repo backlog view**: aggregate board showing tasks across all registered repos, filterable by pattern and status
- [ ] **Shared pattern library**: allow profiles to `import` common pattern docs from a central library path rather than duplicating them per repo
- [ ] **Fleet health dashboard**: overview page showing per-repo quota usage, last run, PR open count, and error rate

---

## Phase 7 — Self-improvement and meta-learning (future)

Use the pipeline's own run history to improve its profiles and prompts.

- [ ] **Pattern effectiveness scoring**: after N worker runs per pattern, compute a GO/NO-GO rate and surface patterns with high NO-GO rates for human review
- [ ] **Prompt improvement suggestions**: compare successful and failed runs for the same pattern; surface prompt edits that correlate with higher GO rates
- [ ] **Profile diff PRs**: when the agent detects a pattern doc is stale (findings drop to near zero), open a PR against the profile repo proposing an update

---

## Deferral log

Things explicitly out of scope until a phase demands them:

| Item | Deferred until |
|------|---------------|
| Auto-merge | Never (policy: humans merge all PRs) |
| Kafka / event bus | Phase 6+ if multi-host concurrency is needed |
| PostgreSQL | Phase 6 if multi-host concurrency or central analytics needed |
| Full AST (tree-sitter, LSP) | Phase 4+ for languages where ripgrep patterns are insufficient |
| Playwright / browser testing | Profile-enabled only; not a default recipe |
| Product analytics (Amplitude) | Post-MVP |

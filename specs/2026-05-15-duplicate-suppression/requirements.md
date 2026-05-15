# Duplicate Suppression

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

Discovery runs repeatedly over the same codebase. When a finding has already been addressed
(the PR merged, the code line removed) but the `backlog.json` has not been manually curated,
the next scan re-creates a task for the same location. Conversely, a finding may be created
twice under different `task_id` values because the scanner produced a slightly different
`id` slug between runs.

Currently `JsonBacklogStore.merge_tasks` deduplicates by `task_id` (string equality), which
only catches exact re-runs. It does not detect:

- The same code location appearing in a later run after the previous task was marked `done`.
- Near-duplicate findings with the same `snippet_hash` that got different IDs (e.g. after a
  pattern rename).

The result is a noisy backlog that operators must purge by hand, eroding trust in the board.

---

## Goal

Use `Finding.snippet_hash` (SHA-256 of the code snippet, already computed by `scanner.py`)
as a cross-run duplicate key. When a new finding's hash matches a task that is `done` or
`blocked`, surface it as `"already_fixed"` rather than silently re-queuing it. When the same
hash already exists in a `queued` or `in_progress` task, suppress the duplicate entirely.

---

## Scope

### In scope

- Extend `BacklogTask.status` to include `"already_fixed"` and `"suppressed"` as new
  terminal literal values.
- Add `snippet_hash` as a secondary merge key in `JsonBacklogStore.merge_tasks`.
- Add a `bulk_suppress_by_hash(hashes: set[str]) -> int` helper on `JsonBacklogStore`.
- Add a `GET /api/repos/{repo_id}/backlog-board?status=already_fixed` filter so the
  frontend can list fixed findings separately.
- Surface "already fixed" findings on the Analysis tab as a collapsible read-only panel
  (frontend, `web/src/features/analysis/AnalysisTab.tsx`).
- Unit and integration tests.

### Out of scope

- Automatic code inspection to confirm a fix exists (that requires a Worker run).
- Fuzzy/semantic deduplication (snippet hash is exact; semantic dedup is a separate feature).
- Retroactive migration of existing `backlog.json` files (on first run new logic applies to
  incoming tasks only; existing `done` tasks are preserved as-is).
- A dedicated "suppressed" UI page (suppressed tasks are invisible to the operator; only
  `already_fixed` are surfaced).

---

## Architecture Overview

### Model change — `BacklogTask.status`

```python
status: Literal[
    "queued", "in_progress", "done", "blocked", "error",
    "already_fixed", "suppressed",
] = "queued"
```

`already_fixed` — a new scan produced a finding whose `snippet_hash` matched an existing
`done` or `blocked` task. The task is re-recorded with this status so the operator can see
it without it cluttering the active queue.

`suppressed` — a new scan produced a finding whose `snippet_hash` already exists in a
`queued` or `in_progress` task. The duplicate is swallowed and not written.

### Merge key strategy

`JsonBacklogStore.merge_tasks` currently merges on `merge_key(task)` (default = `task_id`).

The updated implementation adds a secondary `snippet_hash` index:

1. Build `hash_to_status: dict[str, str]` from all existing tasks
   (`finding.snippet_hash → task.status` for the first finding in each task).
2. For each incoming task:
   - If `hash_to_status[h]` is `"done"` or `"blocked"` → set `status = "already_fixed"`,
     write the task.
   - If `hash_to_status[h]` is `"queued"` or `"in_progress"` → set `status = "suppressed"`,
     skip writing (or write with `suppressed` if persistence of the event is desired).
   - Otherwise → normal merge path.

The `merge_key` callable API is preserved; no callers change.

### API change

`GET /api/repos/{repo_id}/backlog-board` already returns `tasks`. Add an optional query
parameter `?include_fixed=true` that includes `already_fixed` tasks in the response under
a separate `fixed_tasks` key. Default behaviour (no param) is unchanged.

Alternatively, a dedicated endpoint:
`GET /api/repos/{repo_id}/fixed-findings` returning `{tasks: [...], total: int}`.

### Frontend — Analysis tab

Add a collapsible `<FixedFindingsPanel />` below the existing stream panel in
`web/src/features/analysis/AnalysisTab.tsx`. It fetches `fixed-findings` on mount (when
`repoId` is available) and renders a compact list: file path, line, pattern ID, and the date
the original task was completed (`meta.completed_at` if present).

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Extend `BacklogTask.status` Literal |
| `src/legacy_modernizer/backlog/json_store.py` | Hash-based secondary merge; `bulk_suppress_by_hash` helper |
| `src/legacy_modernizer/api/routes/repos.py` | New `GET /repos/{repo_id}/fixed-findings` endpoint |
| `src/legacy_modernizer/services/backlog_board.py` | Pass `already_fixed` tasks through or expose separately |
| `web/src/features/analysis/AnalysisTab.tsx` | `FixedFindingsPanel` component |
| `web/src/api/client.ts` | `fetchFixedFindings(repoId)` function |
| `web/src/api/schemas.ts` | Add `"already_fixed" | "suppressed"` to `BacklogTask.status` union |
| `tests/test_json_store.py` | New dedup tests |
| `tests/test_duplicate_suppression.py` (new) | Integration tests for merge behaviour |

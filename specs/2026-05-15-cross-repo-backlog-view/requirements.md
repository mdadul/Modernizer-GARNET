# Cross-Repo Backlog View

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

The Board tab (`web/src/features/board/BoardTab.tsx`) is scoped to a single repo.
When an operator manages a fleet of repositories, they must switch between each repo
to understand which tasks are pending across the whole fleet. There is no aggregated
view, so high-priority work in obscure repos goes unnoticed and sprint planning
across repos is not possible.

On the backend, `backlog_board.py` reads a single `JsonBacklogStore` for one repo.
There is no endpoint that merges tasks from multiple backlogs, nor any way to filter
by `pattern_id` or `status` across repos.

---

## Goal

Add `GET /api/backlog?repos=all&pattern=X&status=pending` that aggregates
`BacklogTask` records from every registered repo's backlog file and returns them
with a `repo_id` annotation. Add an "All Repos" selector to the Board tab that
calls this endpoint and renders a unified Kanban view.

---

## Scope

### In scope

- New FastAPI route `GET /api/backlog` with query params:
  - `repos: str = "all"` — comma-separated repo ids or the literal `"all"`
  - `pattern: str = ""` — filter by `BacklogTask.pattern_id` (substring match)
  - `status: str = ""` — filter by `BacklogTask.status` (exact match)
- Each task in the response is annotated with `repo_id: str` and `repo_name: str`
- Backend iterates the repo store (`get_repo_store()`), resolves each repo's
  `backlog_path`, and calls `JsonBacklogStore.load()`; repos whose backlog file
  does not exist are silently omitted (empty backlog)
- New TypeScript type `AggregatedBacklogResponse` in `web/src/api/schemas.ts`
- New `fetchAggregatedBacklog(params)` helper in `web/src/api/client.ts`
- "All Repos" option in the repo selector in the Board tab; when selected, the
  board renders aggregated tasks grouped by `repo_id` (or flat, user-toggled)
- Tasks from the aggregated view are read-only in the UI (no inline edits or
  status transitions from the cross-repo view)

### Out of scope

- Writing or mutating tasks via the aggregated endpoint
- Real-time streaming of cross-repo task updates
- Aggregation across repos not registered in the repo store (arbitrary paths)
- Pagination (full list returned; practical limit ~500 tasks across fleet)

---

## Architecture Overview

### New API endpoint

```python
# src/legacy_modernizer/api/routes/backlog.py

@router.get("/backlog")
def get_aggregated_backlog(
    repos: str = "all",
    pattern: str = "",
    status: str = "",
) -> AggregatedBacklogResponse:
    ...
```

The handler:
1. Calls `get_repo_store().list()` to obtain all `StoredRepo` records
2. Filters by `repo_ids` if `repos != "all"`
3. For each repo, resolves `backlog_path` via `optional_allowed_path`, loads
   `JsonBacklogStore`, and annotates each `BacklogTask` with `repo_id`/`repo_name`
4. Applies `pattern` and `status` filters
5. Returns `AggregatedBacklogResponse(tasks=..., repo_count=..., updated_at=...)`

### Response schema

```python
class AggregatedBacklogTask(BaseModel):
    repo_id: str
    repo_name: str
    task_id: str
    status: str
    priority: int
    pattern_id: str
    title: str
    pr_url: str | None
    kanban_column: str
    findings_count: int

class AggregatedBacklogResponse(BaseModel):
    tasks: list[AggregatedBacklogTask]
    repo_count: int
    updated_at: str   # UTC ISO-8601 of response generation time
```

### Frontend integration

`web/src/features/board/BoardTab.tsx` currently receives `board` as a prop of type
`BacklogBoardResponse`. The new cross-repo mode receives `AggregatedBacklogResponse`
from a separate query hook (`useAggregatedBacklog`).

A repo selector dropdown (already present in the parent page) gains an "All Repos"
option with value `"__all__"`. When selected:
- The page switches to the aggregated query hook
- `BoardTab` renders a `repo_id` column (or groups tasks into collapsible sections
  per repo using shadcn/ui `Collapsible`)

The `TaskDetailSheet` is hidden in cross-repo mode (read-only constraint from scope).

### Filtering

Query params are forwarded as-is from the frontend. The backend substring-matches
`pattern_id` using `pattern.lower() in task.pattern_id.lower()` and exact-matches
`status`.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/api/routes/backlog.py` | New file — `GET /backlog` route |
| `src/legacy_modernizer/api/router.py` | Include `backlog.router` |
| `src/legacy_modernizer/schemas/repo.py` | Add `AggregatedBacklogTask`, `AggregatedBacklogResponse` |
| `src/legacy_modernizer/services/backlog_board.py` | Add `aggregate_backlog(repo_ids, pattern, status)` service function |
| `web/src/api/schemas.ts` | Add `AggregatedBacklogTask`, `AggregatedBacklogResponse` TS types |
| `web/src/api/client.ts` | Add `fetchAggregatedBacklog(params)` |
| `web/src/features/board/BoardTab.tsx` | Add "All Repos" selector and cross-repo rendering branch |
| `tests/test_cross_repo_backlog.py` | New test file |

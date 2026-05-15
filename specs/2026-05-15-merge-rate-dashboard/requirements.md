# Merge Rate Dashboard

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

GARNET can open dozens of PRs across multiple repos and patterns, but there is
currently no visibility into how well those PRs are doing over time. Operators
cannot answer basic questions such as: "Which patterns produce PRs that reviewers
accept quickly?" or "Are our `security` pattern PRs stalling more than
`legacy_refactor` ones?" Without this data, operators cannot tune the modernizer's
scope, prioritization weights, or review automation to improve the pipeline's
real-world impact.

---

## Goal

Expose per-pattern PR outcome metrics via a new FastAPI endpoint
`GET /api/repos/{repo_id}/metrics` and render them as a table (and optional bar
chart) in the Board tab of the React frontend. The metrics must be derived from
existing stored data (`backlog.json`, `worker_runs.jsonl`, and GitHub PR state)
without requiring a separate database.

---

## Scope

### In scope

- New FastAPI route `GET /api/repos/{repo_id}/metrics` returning a JSON array of
  `PatternMetrics` objects:
  ```json
  [
    {
      "pattern_id": "php-mysql-to-pdo",
      "open_prs": 2,
      "merged_prs": 5,
      "closed_unmerged": 1,
      "avg_time_to_merge_days": 3.2,
      "total_tasks": 8
    }
  ]
  ```
- New service function `services/metrics.py:compute_pr_metrics(backlog_path, runs_path, profile)`
  that queries GitHub for the PR state of each task with a `pr_url`, groups
  results by `pattern_id`, and computes the aggregates above
- New Pydantic schema `PatternMetrics` in `schemas/repo.py` (or a new
  `schemas/metrics.py`)
- Board tab UI: a "Metrics" section below the kanban board, showing the table;
  data is fetched on mount when the selected repo has `pr_url`-bearing tasks
- Optional bar chart using `recharts` (already available in the React bundle if
  used by the `overview` feature; otherwise render table only)

### Out of scope

- Per-PR or per-file granularity (pattern-level aggregation only)
- Historical snapshots / time-series charts (single point-in-time snapshot)
- Metrics for the Discovery pipeline
- Writing metric data back to `backlog.json` or any database
- Real-time streaming of metric updates (one-shot fetch on page load)

---

## Architecture Overview

### Data source

`BacklogTask` records with `pr_url` set are the source of truth. Each task maps
to one PR. The service fetches live PR state from GitHub (open / closed /
merged) to compute current counts and `merged_at` timestamps.

For performance, GitHub calls are batched: a single pass over all tasks extracts
all PR numbers, then `GitHubClient.get_pull` is called per PR (no batch endpoint
available from GitHub's REST API v3; rate-limit headroom is tracked via response
headers).

### `PatternMetrics` schema

```python
# schemas/metrics.py
from pydantic import BaseModel

class PatternMetrics(BaseModel):
    pattern_id: str
    open_prs: int
    merged_prs: int
    closed_unmerged: int
    avg_time_to_merge_days: float | None
    total_tasks: int
```

### `compute_pr_metrics` service

```python
# services/metrics.py
def compute_pr_metrics(
    backlog_path: Path,
    runs_path: Path,
    profile: RepoProfile,
) -> list[PatternMetrics]:
    ...
```

Algorithm:
1. Load backlog; filter tasks with non-empty `pr_url`
2. Group by `pattern_id`
3. For each group, call `GitHubClient.get_pull` per task's PR number
4. Classify each PR as `open`, `merged` (state=closed + merged_at set), or
   `closed_unmerged` (state=closed + merged_at is None)
5. For merged PRs, compute `(merged_at - task_created_at_or_pr_created_at)` in
   days; average across the group
6. Return list of `PatternMetrics`

### FastAPI route

```python
# api/routes/repos.py (or a new api/routes/metrics.py)
@router.get("/{repo_id}/metrics", response_model=list[PatternMetrics])
async def get_repo_metrics(repo_id: str) -> list[PatternMetrics]:
    ...
```

The route resolves the repo's `backlog_path`, `runs_path`, and `RepoProfile`
from `get_repo_store()` following the same pattern as the existing
`/api/repos/{repo_id}/backlog` route.

### React frontend

`web/src/features/board/BoardTab.tsx` gains a collapsible "PR Metrics" panel
below the kanban columns. It calls
`GET /api/repos/{repoId}/metrics` on mount and renders a shadcn/ui `<Table>`
with columns: Pattern, Open, Merged, Closed w/o merge, Avg days to merge.

A `PatternMetrics` Zod schema is added to `web/src/api/schemas.ts`.
A `fetchRepoMetrics(repoId: string)` helper is added to `web/src/api/client.ts`.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/services/metrics.py` | New file — `compute_pr_metrics`, `PatternMetrics` (if not in schemas) |
| `src/legacy_modernizer/schemas/metrics.py` | New file — `PatternMetrics` Pydantic schema |
| `src/legacy_modernizer/api/routes/repos.py` | Add `GET /{repo_id}/metrics` endpoint |
| `src/legacy_modernizer/integrations/github_client.py` | `get_pull` already added by `auto-requeue-blocking-comments`; no further change |
| `web/src/api/schemas.ts` | Add `PatternMetrics` Zod schema |
| `web/src/api/client.ts` | Add `fetchRepoMetrics` helper |
| `web/src/features/board/BoardTab.tsx` | Add PR Metrics panel |
| `tests/test_metrics.py` | New test file |

# Cross-Repo Backlog View — Implementation Plan

**Reference:** `specs/2026-05-15-cross-repo-backlog-view/requirements.md`

---

## Step 1 — Add response schemas (`schemas/repo.py`)

Add after the existing `StoredRepo` / `StoredRepoPatch` definitions.

```python
from datetime import UTC, datetime

class AggregatedBacklogTask(BaseModel):
    repo_id: str
    repo_name: str
    task_id: str
    status: str
    priority: int
    pattern_id: str
    title: str
    pr_url: str | None = None
    kanban_column: str
    findings_count: int

class AggregatedBacklogResponse(BaseModel):
    tasks: list[AggregatedBacklogTask]
    repo_count: int
    updated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
```

---

## Step 2 — Add `aggregate_backlog` service function (`services/backlog_board.py`)

```python
from legacy_modernizer.schemas.repo import AggregatedBacklogResponse, AggregatedBacklogTask

def aggregate_backlog(
    repo_ids: list[str] | None,
    pattern: str,
    status: str,
) -> AggregatedBacklogResponse:
    store = get_repo_store()
    store.load()
    all_repos = store.list()

    if repo_ids is not None:
        id_set = set(repo_ids)
        all_repos = [r for r in all_repos if r.id in id_set]

    tasks: list[AggregatedBacklogTask] = []
    seen_repo_ids: set[str] = set()

    for repo in all_repos:
        bp = optional_allowed_path(repo.backlog_path)
        if bp is None:
            continue
        bp = bp.resolve()
        if not bp.exists():
            continue
        try:
            profile_path = resolve_allowed_path(repo.profile_path, must_exist=True, is_dir=False)
            prof = RepoProfile.load(profile_path)
        except Exception:
            continue
        runs_path = optional_allowed_path(repo.runs_log_path)
        rp = runs_path.resolve() if runs_path else bp.with_suffix(".runs.jsonl")
        try:
            envelope = JsonBacklogStore(bp, rp).load()
        except Exception:
            continue

        seen_repo_ids.add(repo.id)
        for task in envelope.tasks:
            if status and task.status != status:
                continue
            if pattern and pattern.lower() not in task.pattern_id.lower():
                continue
            tasks.append(AggregatedBacklogTask(
                repo_id=repo.id,
                repo_name=repo.name,
                task_id=task.task_id,
                status=task.status,
                priority=task.priority,
                pattern_id=task.pattern_id,
                title=task.title or task.task_id[:40],
                pr_url=task.pr_url,
                kanban_column=kanban_column(task),
                findings_count=len(task.findings),
            ))

    tasks.sort(key=lambda t: (t.priority, t.repo_id))
    return AggregatedBacklogResponse(
        tasks=tasks,
        repo_count=len(seen_repo_ids),
    )
```

---

## Step 3 — New route file (`api/routes/backlog.py`)

Create `src/legacy_modernizer/api/routes/backlog.py`:

```python
"""HTTP routes: cross-repo aggregated backlog view."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from legacy_modernizer.schemas.repo import AggregatedBacklogResponse
from legacy_modernizer.services import backlog_board

router = APIRouter()


@router.get("/backlog")
def get_aggregated_backlog(
    repos: str = "all",
    pattern: str = "",
    status: str = "",
) -> AggregatedBacklogResponse:
    repo_ids: list[str] | None = None
    if repos != "all":
        repo_ids = [r.strip() for r in repos.split(",") if r.strip()]
    return backlog_board.aggregate_backlog(repo_ids, pattern, status)
```

---

## Step 4 — Register router (`api/router.py`)

```python
from legacy_modernizer.api.routes import backlog

# add inside api_router setup (no prefix — route is /api/backlog)
api_router.include_router(backlog.router)
```

---

## Step 5 — Frontend TypeScript types (`web/src/api/schemas.ts`)

```typescript
export interface AggregatedBacklogTask {
  repo_id: string
  repo_name: string
  task_id: string
  status: string
  priority: number
  pattern_id: string
  title: string
  pr_url: string | null
  kanban_column: string
  findings_count: number
}

export interface AggregatedBacklogResponse {
  tasks: AggregatedBacklogTask[]
  repo_count: number
  updated_at: string
}
```

---

## Step 6 — Fetch helper (`web/src/api/client.ts`)

```typescript
export interface AggregatedBacklogParams {
  repos?: string   // "all" or comma-separated ids
  pattern?: string
  status?: string
}

export async function fetchAggregatedBacklog(
  params: AggregatedBacklogParams = {},
): Promise<AggregatedBacklogResponse> {
  const qs = new URLSearchParams()
  if (params.repos) qs.set('repos', params.repos)
  if (params.pattern) qs.set('pattern', params.pattern)
  if (params.status) qs.set('status', params.status)
  const res = await fetch(`/api/backlog?${qs}`)
  if (!res.ok) throw new Error(`backlog fetch failed: ${res.status}`)
  return res.json()
}
```

---

## Step 7 — Board tab integration (`web/src/features/board/BoardTab.tsx`)

### 7a. Add "All Repos" state

The parent page (`RepoPage` or equivalent) manages a `selectedRepoId` string.
Add a sentinel value `"__all__"` to the repo selector:

```tsx
<SelectItem value="__all__">All Repos</SelectItem>
```

### 7b. Conditional data source in parent

```tsx
const isAllRepos = selectedRepoId === '__all__'

const { data: aggregated, isLoading: aggLoading } = useQuery({
  queryKey: ['aggregated-backlog', patternFilter, statusFilter],
  queryFn: () => fetchAggregatedBacklog({ pattern: patternFilter, status: statusFilter }),
  enabled: isAllRepos,
})
```

### 7c. Cross-repo board rendering

When `isAllRepos`, pass `aggregated` to a new `<CrossRepoBoardTab>` component
(or a conditional branch in `BoardTab`) that:
- Groups tasks by `repo_name` using `Array.prototype.reduce`
- Renders each group inside a shadcn/ui `<Collapsible>` with the repo name as header
- Shows `repo_id`, `pattern_id`, `status`, `priority`, and `pr_url` columns
- Hides `<TaskDetailSheet>` (cross-repo tasks are read-only in this view)

### 7d. Filter bar

Add pattern and status filter inputs (shadcn/ui `Input` + `Select`) above the board.
Debounce pattern input 300 ms before updating the query key.

---

## Implementation Order Summary

1. `schemas/repo.py` — `AggregatedBacklogTask`, `AggregatedBacklogResponse`
2. `services/backlog_board.py` — `aggregate_backlog`
3. `api/routes/backlog.py` — new route file
4. `api/router.py` — include backlog router
5. `web/src/api/schemas.ts` — TS types
6. `web/src/api/client.ts` — fetch helper
7. `web/src/features/board/BoardTab.tsx` — "All Repos" mode

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/schemas/repo.py` | Modify |
| `src/legacy_modernizer/services/backlog_board.py` | Modify |
| `src/legacy_modernizer/api/routes/backlog.py` | New |
| `src/legacy_modernizer/api/router.py` | Modify |
| `web/src/api/schemas.ts` | Modify |
| `web/src/api/client.ts` | Modify |
| `web/src/features/board/BoardTab.tsx` | Modify |
| `tests/test_cross_repo_backlog.py` | New |

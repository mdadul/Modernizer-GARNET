# Retry Budget Tracking — Implementation Plan

**Reference:** `specs/2026-05-15-retry-budget-tracking/requirements.md`

---

## Step 1 — Add fields to `BacklogTask` (`backlog/models.py`)

**After the existing `priority_label` field:**
```python
    retry_count: int = 0
    """Number of times this task has been attempted and failed."""
    retry_exhausted: bool = False
    """True when retry_count has reached the profile max_task_retries limit."""
```

Both fields use defaults that ensure backward compatibility: existing
`backlog.json` files without these fields will parse cleanly.

---

## Step 2 — Add policy field to `RepoProfile` (`profile.py`)

Locate `PoliciesConfig` (or equivalent policies dataclass in `profile.py`).
Add:

```python
max_task_retries: int = 5
"""Maximum number of error-state retries before a task is marked retry_exhausted."""
```

Default of 5 gives tasks a reasonable budget without running indefinitely.

---

## Step 3 — Add `increment_retry` to `JsonBacklogStore` (`backlog/json_store.py`)

Add after the `merge_tasks` method:

```python
def increment_retry(self, task_id: str, max_retries: int) -> BacklogTask | None:
    """Atomically increment retry_count; set retry_exhausted if budget exceeded.

    Returns the updated task or None if task_id is not found.
    """
    env = self.load()
    updated: BacklogTask | None = None
    for task in env.tasks:
        if task.task_id == task_id:
            task.retry_count += 1
            if task.retry_count >= max_retries:
                task.retry_exhausted = True
            updated = task
            break
    if updated is not None:
        self.save(env)
    return updated
```

Notes:
- Uses the same load/save pattern as `merge_tasks` (no separate locking needed
  because each `run_worker` call is single-threaded per repo, enforced by
  `_running_repo_ids`).
- Returns `None` rather than raising if task is not found, to avoid hard failures
  during error recovery.

---

## Step 4 — Wire into worker pipeline (`graphs/worker.py`)

### 4a. Filter exhausted tasks in `_pick_task`

**Before:**
```python
queued_all = sorted(
    [t for t in env.tasks if t.status == "queued"],
    key=lambda t: (t.priority, t.task_id),
)
```

**After:**
```python
queued_all = sorted(
    [t for t in env.tasks if t.status == "queued" and not t.retry_exhausted],
    key=lambda t: (t.priority, t.task_id),
)
```

### 4b. Increment on error finalize — `_finalize` (around line 655)

In the error-path branch of `_finalize` that sets `task.status = "error"`, after
saving the task, add:

```python
profile: RepoProfile = state["profile"]
store.increment_retry(task.task_id, profile.policies.max_task_retries)
```

### 4c. Repeat in `_finalize_no_pr` (around line 699)

Same pattern as 4b — locate the error branch and call `increment_retry` after
updating task status.

---

## Step 5 — Frontend types and UI (`web/src/`)

### 5a. `web/src/api/schemas.ts`

Add to the `BacklogTask` interface:
```typescript
retry_count: number;
retry_exhausted: boolean;
```

### 5b. `web/src/features/board/BoardTab.tsx`

Add a "Retries" column in the task table header. In the row cell:
```tsx
{task.retry_count > 0 && (
  <span className={`text-xs font-mono px-1 rounded ${task.retry_exhausted ? "bg-red-100 text-red-700" : "bg-orange-100 text-orange-700"}`}>
    {task.retry_exhausted ? `↺ ${task.retry_count} exhausted` : `↺ ${task.retry_count}`}
  </span>
)}
```

### 5c. `web/src/features/board/TaskDetailSheet.tsx`

In the detail metadata section, add:
```tsx
<div className="flex items-center gap-2">
  <span className="text-sm text-muted-foreground">Retries:</span>
  <span className="text-sm">{task.retry_count}</span>
  {task.retry_exhausted && (
    <Badge variant="destructive">Exhausted</Badge>
  )}
</div>
```

---

## Implementation Order Summary

1. `backlog/models.py` — add `retry_count`, `retry_exhausted` fields
2. `profile.py` — add `max_task_retries` to policies config
3. `backlog/json_store.py` — add `increment_retry`
4. `graphs/worker.py` — filter in `_pick_task`; call `increment_retry` in error
   finalize paths
5. `web/src/api/schemas.ts` — extend `BacklogTask` type
6. `web/src/features/board/BoardTab.tsx` — retry badge column
7. `web/src/features/board/TaskDetailSheet.tsx` — detail row

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Modify |
| `src/legacy_modernizer/profile.py` | Modify |
| `src/legacy_modernizer/backlog/json_store.py` | Modify |
| `src/legacy_modernizer/graphs/worker.py` | Modify |
| `web/src/api/schemas.ts` | Modify |
| `web/src/features/board/BoardTab.tsx` | Modify |
| `web/src/features/board/TaskDetailSheet.tsx` | Modify |

# Retry Budget Tracking

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

When the worker pipeline fails on a task (network error, Bedrock timeout, LLM
parse failure), the task is marked `status="error"` and may be retried on the
next run cycle. There is no record of how many times a task has been attempted,
and no mechanism to stop retrying tasks that have exhausted a reasonable attempt
budget. This leads to:

- Tasks that fail repeatedly consuming job quota indefinitely
- No way for operators to triage which tasks are truly broken vs. transiently
  failing
- The board UI showing `error` status with no indication of retry history

---

## Goal

Add `retry_count: int` and `retry_exhausted: bool` fields to `BacklogTask`.
Increment `retry_count` in the worker pipeline every time a task is moved to
`status="error"`. Set `retry_exhausted=True` when `retry_count` reaches the
per-profile `max_task_retries` limit and skip those tasks in `_pick_task`. Surface
retry information in the Board tab.

---

## Scope

### In scope

- `retry_count: int = 0` and `retry_exhausted: bool = False` fields on
  `BacklogTask` in `backlog/models.py`
- `max_task_retries: int = 5` policy field on `RepoProfile` (in
  `profile.py` under `policies`)
- Worker pipeline increments `retry_count` and saves the envelope whenever a
  task transitions to `error` in `_finalize` and `_finalize_no_pr`
- `_pick_task` skips tasks where `retry_exhausted=True`
- `JsonBacklogStore` gains an `increment_retry(task_id)` method that atomically
  loads, increments, compares against the profile limit, sets
  `retry_exhausted`, and saves
- Board UI displays a retry badge (count + "exhausted" label) on `BacklogTask`
  cards

### Out of scope

- Per-task retry delays (exponential back-off)
- Resetting retry counts when a task is manually re-queued (can be added later)
- Discovery pipeline retry tracking

---

## Architecture Overview

### `BacklogTask` changes

```python
class BacklogTask(BaseModel):
    ...
    retry_count: int = 0
    """Number of times this task has been attempted and failed."""
    retry_exhausted: bool = False
    """True when retry_count >= profile.policies.max_task_retries."""
```

Both fields default to values that preserve backward compatibility with existing
`backlog.json` files (missing fields parse as defaults).

### Profile policy

`RepoProfile.policies` (defined in `profile.py`) gains:

```python
max_task_retries: int = 5
```

### `increment_retry` on `JsonBacklogStore`

```python
def increment_retry(self, task_id: str, max_retries: int) -> BacklogTask:
    """Load envelope, increment retry_count for task_id, save, return updated task."""
    env = self.load()
    for task in env.tasks:
        if task.task_id == task_id:
            task.retry_count += 1
            if task.retry_count >= max_retries:
                task.retry_exhausted = True
            break
    self.save(env)
    return next(t for t in env.tasks if t.task_id == task_id)
```

### Worker pipeline changes

In `_finalize` and `_finalize_no_pr` (`graphs/worker.py`), after setting
`task.status = "error"`, call:

```python
store.increment_retry(task.task_id, profile.policies.max_task_retries)
```

In `_pick_task`, filter queued candidates:

```python
queued = [t for t in queued_all if t.status == "queued" and not t.retry_exhausted]
```

### Board UI

`web/src/features/board/BoardTab.tsx` and `TaskDetailSheet.tsx`: render a badge
showing retry count (e.g., `↺ 3`) in orange when `retry_count > 0`, and a red
"Exhausted" chip when `retry_exhausted=True`.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `retry_count`, `retry_exhausted` to `BacklogTask` |
| `src/legacy_modernizer/backlog/json_store.py` | Add `increment_retry(task_id, max_retries)` |
| `src/legacy_modernizer/profile.py` | Add `max_task_retries: int = 5` to `PoliciesConfig` |
| `src/legacy_modernizer/graphs/worker.py` | Call `increment_retry` in error finalize paths; filter in `_pick_task` |
| `web/src/api/schemas.ts` | Add `retry_count: number` and `retry_exhausted: boolean` to `BacklogTask` type |
| `web/src/features/board/BoardTab.tsx` | Retry badge column |
| `web/src/features/board/TaskDetailSheet.tsx` | Retry count and exhausted label in detail view |

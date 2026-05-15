# Batch Accept / Reject

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

After a discovery run the Analysis tab shows a stream of findings but offers no in-UI way to
decide which ones enter the backlog. The operator must either accept everything (noisy
backlog), manually edit `backlog.json`, or wait for the Worker to pick tasks one by one.

Large repos generate 50–200 findings per scan. Without bulk triage, the first Worker run
always starts from a backlog that has not been curated, wasting compute on low-value tasks.

---

## Goal

Let an operator select groups of findings on the Analysis tab and apply a single
`accept` or `reject` action. Accepted findings enter the backlog as `queued` tasks; rejected
findings are deleted from the backlog. The action is idempotent and reversible until a task
is `in_progress`.

---

## Scope

### In scope

- New FastAPI endpoint: `POST /api/repos/{repo_id}/findings/batch`
  body: `{ "action": "accept" | "reject", "task_ids": [...] }`
- `JsonBacklogStore.bulk_update_status(task_ids, new_status)` helper.
- Analysis tab multi-select UI: checkboxes on finding cards, toolbar with Accept/Reject
  buttons, select-all toggle.
- Status `"rejected"` added to `BacklogTask.status` Literal.
- Rejected tasks are hidden from the Board and from the Worker pick step.
- Unit tests, integration tests, and manual acceptance tests.

### Out of scope

- Undo history / audit log (the `meta` dict can store a `rejected_at` timestamp but no
  event stream is required in this spec).
- Bulk re-accept of previously rejected tasks (operator can re-run discovery).
- Filtering or grouping findings before batch selection (separate UX feature).
- Accept/reject at the _Finding_ sub-item level (actions apply to the full `BacklogTask`).

---

## Architecture Overview

### Model change — `BacklogTask.status`

```python
status: Literal[
    "queued", "in_progress", "done", "blocked", "error",
    "already_fixed", "suppressed", "rejected",
] = "queued"
```

`rejected` — operator explicitly dismissed this task; it is excluded from Worker picks and
the Board active queue, but remains in `backlog.json` for auditability.

### `JsonBacklogStore.bulk_update_status`

```python
def bulk_update_status(
    self,
    task_ids: list[str],
    new_status: str,
    *,
    guard_statuses: set[str] | None = None,
) -> int:
    """Update status of tasks matching task_ids.

    guard_statuses: if provided, only update tasks whose current status is in the set.
    Returns count updated.
    """
    env = self.load()
    id_set = set(task_ids)
    updated = 0
    for t in env.tasks:
        if t.task_id not in id_set:
            continue
        if guard_statuses and t.status not in guard_statuses:
            continue
        t.status = new_status  # type: ignore[assignment]
        updated += 1
    if updated:
        self.save(env)
    return updated
```

`guard_statuses={"queued"}` prevents overwriting `in_progress` or `done` tasks.

### New Pydantic schema — `BatchFindingsAction`

```python
# src/legacy_modernizer/schemas/repo.py  (or a new file)
class BatchFindingsAction(BaseModel):
    action: Literal["accept", "reject"]
    task_ids: list[str] = Field(min_length=1)
```

### New API endpoint

```python
# src/legacy_modernizer/api/routes/repos.py
@router.post("/repos/{repo_id}/findings/batch")
def batch_findings_action(repo_id: str, body: BatchFindingsAction) -> dict[str, Any]:
    store = _store_for_repo(repo_id)  # helper that resolves backlog path
    if body.action == "reject":
        n = store.bulk_update_status(
            body.task_ids,
            "rejected",
            guard_statuses={"queued"},
        )
    else:  # accept — ensure queued (idempotent)
        n = store.bulk_update_status(
            body.task_ids,
            "queued",
            guard_statuses={"rejected"},
        )
    return {"updated": n, "action": body.action}
```

`_store_for_repo` resolves the `backlog_path` for a registered repo using the same catalog
lookup pattern used by `backlog_board.load_backlog_board`.

### Worker change — skip `rejected`

In `graphs/worker.py`, `_node_pick_task` already filters by `status == "queued"`. Add
`"rejected"` to the exclusion condition (it is already excluded because the filter is
`status == "queued"`, not a blocklist — no code change required if this is the case).
Verify and add a comment.

### Frontend — Analysis tab multi-select

**File:** `web/src/features/analysis/AnalysisTab.tsx`

1. Add a `selectedIds: Set<string>` state.
2. Each finding card (summary-tone stream line that maps to a task) gets a leading
   `<Checkbox>` from `@/components/ui/checkbox`.
3. A sticky toolbar appears when `selectedIds.size > 0` showing:
   - count of selected items
   - `Accept` button (calls `POST .../findings/batch` with `action: "accept"`)
   - `Reject` button (calls `POST .../findings/batch` with `action: "reject"`)
   - Deselect-all link
4. Select-all `<Checkbox>` at the top of the list.
5. After a batch action, invalidate the `backlog-board` query so the Board tab refreshes.

The Analysis tab currently shows an SSE stream. The multi-select applies to the **summary
lines** that represent completed findings (those with `tone === "summary"` and a valid
`task_id` in `line.meta`). Non-summary lines (thought, error) are not selectable.

Alternatively, if the Analysis tab is used post-discovery (static finding list from
`/backlog-board`), fetch the current `queued` tasks and render them as a selectable list
(not a stream). The exact integration depends on the current Analysis tab data flow (to be
confirmed during implementation).

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `"rejected"` to `BacklogTask.status` Literal |
| `src/legacy_modernizer/backlog/json_store.py` | `bulk_update_status` helper |
| `src/legacy_modernizer/schemas/repo.py` | `BatchFindingsAction` schema |
| `src/legacy_modernizer/api/routes/repos.py` | `POST /repos/{repo_id}/findings/batch` endpoint |
| `src/legacy_modernizer/graphs/worker.py` | Verify / comment `rejected` exclusion in pick node |
| `web/src/features/analysis/AnalysisTab.tsx` | Multi-select, checkboxes, Accept/Reject toolbar |
| `web/src/api/client.ts` | `batchFindingsAction(repoId, action, taskIds)` |
| `web/src/api/schemas.ts` | Add `"rejected"` to `BacklogTask.status` union |
| `tests/test_json_store.py` | Tests for `bulk_update_status` |
| `tests/test_batch_accept_reject.py` (new) | API endpoint integration tests |

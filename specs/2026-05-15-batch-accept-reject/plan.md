# Batch Accept / Reject — Implementation Plan

**Ref:** `requirements.md` (2026-05-15)

---

## Step Groups

### Step 1 — Extend `BacklogTask.status`

**File:** `src/legacy_modernizer/backlog/models.py`

Add `"rejected"` to the status Literal (alongside any other new values from the
duplicate-suppression feature if that ships first):

```python
status: Literal[
    "queued", "in_progress", "done", "blocked", "error",
    "already_fixed", "suppressed", "rejected",
] = "queued"
```

---

### Step 2 — `bulk_update_status` on `JsonBacklogStore`

**File:** `src/legacy_modernizer/backlog/json_store.py`

Add after `bulk_suppress_by_hash` (or independently if duplicate-suppression ships later):

```python
def bulk_update_status(
    self,
    task_ids: list[str],
    new_status: str,
    *,
    guard_statuses: set[str] | None = None,
) -> int:
    """Set status=new_status on tasks listed in task_ids.

    guard_statuses: if provided, skip tasks whose current status is NOT in the set.
    Returns the number of tasks actually updated.
    """
    env = self.load()
    id_set = set(task_ids)
    updated = 0
    for t in env.tasks:
        if t.task_id not in id_set:
            continue
        if guard_statuses is not None and t.status not in guard_statuses:
            continue
        t.status = new_status  # type: ignore[assignment]
        updated += 1
    if updated:
        self.save(env)
    return updated
```

---

### Step 3 — `BatchFindingsAction` schema

**File:** `src/legacy_modernizer/schemas/repo.py`

Add at the bottom of the file:

```python
class BatchFindingsAction(BaseModel):
    action: Literal["accept", "reject"]
    task_ids: list[str] = Field(min_length=1, max_length=500)
```

`max_length=500` guards against accidental mass-reject of a huge backlog in a single call.

---

### Step 4 — API endpoint

**File:** `src/legacy_modernizer/api/routes/repos.py`

Add a private resolver helper (reuse the catalog/store lookup already used for
`get_backlog_board`):

```python
def _store_for_repo(repo_id: str) -> "JsonBacklogStore":
    from legacy_modernizer.backlog.json_store import JsonBacklogStore
    from legacy_modernizer.services.store import resolve_backlog_paths
    paths = resolve_backlog_paths(repo_id)  # raises ValueError if not found
    return JsonBacklogStore(paths["backlog"], paths.get("runs"))
```

Then add the route:

```python
from legacy_modernizer.schemas.repo import BatchFindingsAction

@router.post("/repos/{repo_id}/findings/batch")
def batch_findings_action(repo_id: str, body: BatchFindingsAction) -> dict[str, Any]:
    try:
        store = _store_for_repo(repo_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Repository not found in catalog") from None

    if body.action == "reject":
        n = store.bulk_update_status(
            body.task_ids,
            "rejected",
            guard_statuses={"queued"},
        )
    else:
        # accept: re-queue previously rejected tasks
        n = store.bulk_update_status(
            body.task_ids,
            "queued",
            guard_statuses={"rejected"},
        )
    return {"updated": n, "action": body.action}
```

---

### Step 5 — Worker pick node guard (verify)

**File:** `src/legacy_modernizer/graphs/worker.py`

Locate `_node_pick_task`. Confirm the existing filter is `status == "queued"` (not a
blocklist). Add an inline comment:

```python
# Note: "rejected", "suppressed", "already_fixed", "done", "blocked", "error"
# are all excluded because we only pick status == "queued".
candidates = [t for t in tasks if t.status == "queued"]
```

No code change required if the filter is already correct; comment only.

---

### Step 6 — Frontend — API client

**File:** `web/src/api/client.ts`

```typescript
export async function batchFindingsAction(
  repoId: string,
  action: 'accept' | 'reject',
  taskIds: string[],
): Promise<{ updated: number; action: string }> {
  const res = await fetch(`/api/repos/${repoId}/findings/batch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, task_ids: taskIds }),
  })
  if (!res.ok) throw new Error(`batchFindingsAction ${res.status}`)
  return res.json()
}
```

**File:** `web/src/api/schemas.ts`

Extend `BacklogTask.status`:

```typescript
status:
  | 'queued' | 'in_progress' | 'done' | 'blocked' | 'error'
  | 'already_fixed' | 'suppressed' | 'rejected'
```

---

### Step 7 — Frontend — multi-select in AnalysisTab

**File:** `web/src/features/analysis/AnalysisTab.tsx`

Key additions:

```tsx
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Checkbox } from '@/components/ui/checkbox'
import { batchFindingsAction } from '@/api/client'

// Inside AnalysisTab component:
const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
const queryClient = useQueryClient()

const batchMutation = useMutation({
  mutationFn: ({ action, ids }: { action: 'accept' | 'reject'; ids: string[] }) =>
    batchFindingsAction(repoId, action, ids),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['backlog-board', repoId] })
    setSelectedIds(new Set())
  },
})

function toggleSelect(id: string) {
  setSelectedIds((prev) => {
    const next = new Set(prev)
    next.has(id) ? next.delete(id) : next.add(id)
    return next
  })
}
```

Render a sticky toolbar when `selectedIds.size > 0`:

```tsx
{selectedIds.size > 0 && (
  <div className="sticky top-0 z-10 flex items-center gap-2 rounded-lg
                  border border-[#E2E5EF] bg-white px-4 py-2 shadow-sm">
    <span className="text-[12px] text-[#454E6E]">
      {selectedIds.size} selected
    </span>
    <Button
      size="sm"
      variant="outline"
      onClick={() => batchMutation.mutate({ action: 'accept', ids: [...selectedIds] })}
      disabled={batchMutation.isPending}
    >
      Accept
    </Button>
    <Button
      size="sm"
      variant="destructive"
      onClick={() => batchMutation.mutate({ action: 'reject', ids: [...selectedIds] })}
      disabled={batchMutation.isPending}
    >
      Reject
    </Button>
    <button
      type="button"
      className="ml-auto text-[11px] text-[#9AA3BE] hover:text-[#454E6E]"
      onClick={() => setSelectedIds(new Set())}
    >
      Clear
    </button>
  </div>
)}
```

Each selectable finding card gets a leading `<Checkbox>`:

```tsx
<Checkbox
  checked={selectedIds.has(task.task_id)}
  onCheckedChange={() => toggleSelect(task.task_id)}
  aria-label={`Select task ${task.task_id}`}
/>
```

A select-all checkbox at the list header:

```tsx
<Checkbox
  checked={selectableTaskIds.every((id) => selectedIds.has(id))}
  onCheckedChange={(checked) => {
    if (checked) setSelectedIds(new Set(selectableTaskIds))
    else setSelectedIds(new Set())
  }}
  aria-label="Select all"
/>
```

---

### Step 8 — Tests

See `validation.md` for test table.

---

## Implementation Order

1. `models.py` — add `"rejected"` status
2. `json_store.py` — `bulk_update_status`
3. `schemas/repo.py` — `BatchFindingsAction`
4. `routes/repos.py` — endpoint
5. `worker.py` — verify + comment
6. `schemas.ts` / `client.ts` — TypeScript
7. `AnalysisTab.tsx` — multi-select UI
8. Tests

---

## Files Changed

| File | Nature of change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `"rejected"` to `status` Literal |
| `src/legacy_modernizer/backlog/json_store.py` | `bulk_update_status` helper |
| `src/legacy_modernizer/schemas/repo.py` | `BatchFindingsAction` schema |
| `src/legacy_modernizer/api/routes/repos.py` | `POST /repos/{repo_id}/findings/batch` |
| `src/legacy_modernizer/graphs/worker.py` | Comment on pick filter (no logic change) |
| `web/src/api/client.ts` | `batchFindingsAction` |
| `web/src/api/schemas.ts` | Add `"rejected"` to status union |
| `web/src/features/analysis/AnalysisTab.tsx` | Multi-select state, toolbar, checkboxes |
| `tests/test_json_store.py` | `bulk_update_status` test cases |
| `tests/test_batch_accept_reject.py` | API endpoint integration tests |

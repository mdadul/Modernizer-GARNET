# Duplicate Suppression — Implementation Plan

**Ref:** `requirements.md` (2026-05-15)

---

## Step Groups

### Step 1 — Extend `BacklogTask.status` in `models.py`

**File:** `src/legacy_modernizer/backlog/models.py`

Change the `status` field Literal:

```python
status: Literal[
    "queued", "in_progress", "done", "blocked", "error",
    "already_fixed", "suppressed",
] = "queued"
```

No other model changes required. Existing `backlog.json` files that lack the new values
deserialise unchanged (old tasks keep their current status).

---

### Step 2 — Hash-indexed merge in `JsonBacklogStore`

**File:** `src/legacy_modernizer/backlog/json_store.py`

Replace the current `merge_tasks` with a version that builds a `snippet_hash` index before
merging. Keep the existing `merge_key` API as the primary deduplicate path; hash dedup is
applied as a **pre-pass**:

```python
def merge_tasks(
    self,
    incoming: list[BacklogTask],
    merge_key: Callable[[BacklogTask], str],
) -> BacklogEnvelope:
    current = self.load()

    # Build hash → status index from current backlog
    hash_status: dict[str, str] = {}
    for t in current.tasks:
        for f in t.findings:
            if f.snippet_hash and f.snippet_hash not in hash_status:
                hash_status[f.snippet_hash] = t.status

    by_key: dict[str, BacklogTask] = {merge_key(t): t for t in current.tasks}
    suppressed_count = 0

    for t in incoming:
        hashes = {f.snippet_hash for f in t.findings if f.snippet_hash}
        matched_status = next(
            (hash_status[h] for h in hashes if h in hash_status), None
        )

        if matched_status in ("done", "blocked"):
            t = t.model_copy(update={"status": "already_fixed"})
        elif matched_status in ("queued", "in_progress"):
            suppressed_count += 1
            continue  # drop silently

        k = merge_key(t)
        existing = by_key.get(k)
        if existing and existing.status in ("in_progress", "done", "blocked"):
            continue
        by_key[k] = t

    if suppressed_count:
        logger.info("merge_tasks: suppressed %d duplicate(s) by snippet_hash", suppressed_count)
    return BacklogEnvelope(tasks=list(by_key.values()))
```

Add a helper for bulk operations:

```python
def bulk_suppress_by_hash(self, hashes: set[str]) -> int:
    """Mark tasks whose findings contain any hash in `hashes` as suppressed.
    Returns count of tasks updated."""
    env = self.load()
    updated = 0
    for t in env.tasks:
        if t.status not in ("queued",):
            continue
        task_hashes = {f.snippet_hash for f in t.findings}
        if task_hashes & hashes:
            t.status = "suppressed"  # type: ignore[assignment]
            updated += 1
    if updated:
        self.save(env)
    return updated
```

---

### Step 3 — New API endpoint

**File:** `src/legacy_modernizer/api/routes/repos.py`

Add after `get_backlog_task`:

```python
@router.get("/repos/{repo_id}/fixed-findings")
def get_fixed_findings(repo_id: str) -> dict[str, Any]:
    """Return tasks with status='already_fixed' for the given repo."""
    try:
        board = backlog_board.load_backlog_board(repo_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Repository not found in catalog") from None
    fixed = [t for t in (board.get("tasks") or []) if t.get("status") == "already_fixed"]
    return {"tasks": fixed, "total": len(fixed)}
```

---

### Step 4 — Frontend — API client

**File:** `web/src/api/client.ts`

Add:

```typescript
export async function fetchFixedFindings(repoId: string) {
  const res = await fetch(`/api/repos/${repoId}/fixed-findings`)
  if (!res.ok) throw new Error(`fetchFixedFindings ${res.status}`)
  return res.json() as Promise<{ tasks: BacklogTask[]; total: number }>
}
```

**File:** `web/src/api/schemas.ts`

Extend the `status` union in `BacklogTask`:

```typescript
status:
  | 'queued' | 'in_progress' | 'done' | 'blocked' | 'error'
  | 'already_fixed' | 'suppressed'
```

---

### Step 5 — Frontend — `FixedFindingsPanel` in AnalysisTab

**File:** `web/src/features/analysis/AnalysisTab.tsx`

Add a collapsible section at the bottom of the tab. Use `useQuery` (TanStack Query, already
in the project) to call `fetchFixedFindings`:

```tsx
import { useQuery } from '@tanstack/react-query'
import { fetchFixedFindings } from '@/api/client'

function FixedFindingsPanel({ repoId }: { repoId: string }) {
  const { data } = useQuery({
    queryKey: ['fixed-findings', repoId],
    queryFn: () => fetchFixedFindings(repoId),
    enabled: !!repoId,
  })
  const tasks = data?.tasks ?? []
  if (!tasks.length) return null

  return (
    <details className="mt-4 rounded-lg border border-[#E2E5EF]">
      <summary className="cursor-pointer px-4 py-2 text-sm font-medium text-[#454E6E]">
        Already fixed ({tasks.length})
      </summary>
      <ul className="divide-y divide-[#E2E5EF] px-4 pb-2">
        {tasks.map((t) => (
          <li key={t.task_id} className="py-1.5 text-[12px] text-[#8A93B0]">
            <span className="font-mono">{t.findings?.[0]?.file_path ?? t.task_id}</span>
            {' · '}
            <span>{t.pattern_id}</span>
          </li>
        ))}
      </ul>
    </details>
  )
}
```

Pass `repoId` prop from the parent component that owns the Analysis tab.

---

### Step 6 — Tests

**Files:** `tests/test_json_store.py`, `tests/test_duplicate_suppression.py` (new)

See `validation.md` for test table.

---

## Implementation Order

1. `models.py` — status Literal extension (safe, backward-compat)
2. `json_store.py` — merge logic + `bulk_suppress_by_hash`
3. `repos.py` — new API endpoint
4. `client.ts` / `schemas.ts` — TypeScript types and fetch helper
5. `AnalysisTab.tsx` — `FixedFindingsPanel`
6. Tests

---

## Files Changed

| File | Nature of change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Extend `status` Literal |
| `src/legacy_modernizer/backlog/json_store.py` | Hash-indexed merge; `bulk_suppress_by_hash` |
| `src/legacy_modernizer/api/routes/repos.py` | `GET /repos/{repo_id}/fixed-findings` |
| `web/src/api/client.ts` | `fetchFixedFindings` helper |
| `web/src/api/schemas.ts` | Extend `BacklogTask.status` union |
| `web/src/features/analysis/AnalysisTab.tsx` | `FixedFindingsPanel` component |
| `tests/test_json_store.py` | New hash-dedup test cases |
| `tests/test_duplicate_suppression.py` | New integration test file |

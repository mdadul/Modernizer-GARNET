# Pattern Effectiveness Scoring — Implementation Plan

**Reference:** `specs/2026-05-15-pattern-effectiveness-scoring/requirements.md`

---

## Step 1 — Extend `WorkerRunRecord` and add `PatternEffectivenessRecord` (`backlog/models.py`)

### 1a. Add `pattern_id` to `WorkerRunRecord`

```python
class WorkerRunRecord(BaseModel):
    run_id: str
    task_id: str
    started_at: str
    outcome: str
    pr_url: str | None = None
    log_ref: str | None = None
    failure_stage: str | None = None
    detail: str | None = None
    pattern_id: str | None = None   # NEW — populated by worker pipeline
```

The field is `None`-defaulted so all existing JSONL lines deserialise without error.

### 1b. Add `PatternEffectivenessRecord`

```python
from typing import Literal

BadgeColor = Literal["green", "yellow", "red", "grey"]

class PatternEffectivenessRecord(BaseModel):
    pattern_id: str
    total_runs: int
    go_count: int
    no_go_count: int
    go_rate: float          # 0.0–1.0; 0.0 when total_runs == 0
    badge: BadgeColor
    last_run_at: str | None = None   # ISO-8601 UTC of most recent run
```

---

## Step 2 — Thread `pattern_id` into `WorkerRunRecord` in `graphs/worker.py`

Locate the `_finalize` node (or wherever `store.append_run` is called with a
`WorkerRunRecord`). Pass the task's `pattern_id`:

```python
record = WorkerRunRecord(
    run_id=state["run_id"],
    task_id=task.task_id,
    started_at=state["started_at"],
    outcome=final_outcome,
    pr_url=state.get("pr_url"),
    failure_stage=state.get("failure_stage"),
    detail=state.get("detail"),
    pattern_id=task.pattern_id or None,   # NEW
)
store.append_run(record)
```

`BacklogTask.pattern_id` already exists (default `""`); convert empty string to `None`
when constructing the record so filtering in `compute_effectiveness` is clean.

---

## Step 3 — Create `services/effectiveness.py`

```python
"""Per-pattern GO/NO-GO scoring from worker_runs.jsonl."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from legacy_modernizer.backlog.models import PatternEffectivenessRecord, WorkerRunRecord

_GO_OUTCOMES = frozenset({"done"})
_NO_GO_OUTCOMES = frozenset({"no_go", "error", "blocked"})

BADGE_GREEN_THRESHOLD = 0.75
BADGE_YELLOW_THRESHOLD = 0.40


def _outcome_is_go(record: WorkerRunRecord) -> bool | None:
    """Return True (GO), False (NO-GO), or None (ambiguous/skip)."""
    if record.outcome in _NO_GO_OUTCOMES:
        return False
    if record.outcome in _GO_OUTCOMES and record.pr_url:
        return True
    if record.outcome in _GO_OUTCOMES and not record.pr_url:
        # Task completed but no PR was opened (e.g. dry_run or branch_only mode).
        # Count as GO since the agent judged it actionable.
        return True
    return None


def compute_effectiveness(
    runs_path: Path,
    min_runs: int = 5,
) -> dict[str, PatternEffectivenessRecord]:
    if not runs_path.exists():
        return {}

    go_counts: dict[str, int] = defaultdict(int)
    no_go_counts: dict[str, int] = defaultdict(int)
    last_run: dict[str, str] = {}

    for line in runs_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            rec = WorkerRunRecord.model_validate(obj)
        except Exception:  # noqa: BLE001
            continue
        pid = rec.pattern_id
        if not pid:
            continue
        is_go = _outcome_is_go(rec)
        if is_go is True:
            go_counts[pid] += 1
        elif is_go is False:
            no_go_counts[pid] += 1
        if rec.started_at:
            prev = last_run.get(pid)
            if prev is None or rec.started_at > prev:
                last_run[pid] = rec.started_at

    all_ids = set(go_counts) | set(no_go_counts)
    result: dict[str, PatternEffectivenessRecord] = {}
    for pid in all_ids:
        g = go_counts[pid]
        n = no_go_counts[pid]
        total = g + n
        rate = g / total if total > 0 else 0.0
        if total < min_runs:
            badge: Literal["green", "yellow", "red", "grey"] = "grey"
        elif rate >= BADGE_GREEN_THRESHOLD:
            badge = "green"
        elif rate >= BADGE_YELLOW_THRESHOLD:
            badge = "yellow"
        else:
            badge = "red"
        result[pid] = PatternEffectivenessRecord(
            pattern_id=pid,
            total_runs=total,
            go_count=g,
            no_go_count=n,
            go_rate=round(rate, 4),
            badge=badge,
            last_run_at=last_run.get(pid),
        )
    return result
```

---

## Step 4 — Add API route in `api/routes/repos.py`

Add below existing repo routes (no new file needed):

```python
from legacy_modernizer.backlog.models import PatternEffectivenessRecord
from legacy_modernizer.services.effectiveness import compute_effectiveness

@router.get("/{repo_id}/patterns/effectiveness", response_model=list[PatternEffectivenessRecord])
def get_pattern_effectiveness(repo_id: str) -> list[PatternEffectivenessRecord]:
    store = get_repo_store()
    store.load()
    stored = store.get(repo_id)
    if stored is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    prof_path = resolve_allowed_path(stored.profile_path, must_exist=True, is_dir=False)
    prof = RepoProfile.load(prof_path)
    _, runs_path = _resolve_paths(
        prof,
        optional_allowed_path(stored.backlog_path),
        optional_allowed_path(stored.runs_log_path),
    )
    min_runs = prof.subagents.pattern_effectiveness_min_runs
    scores = compute_effectiveness(runs_path, min_runs=min_runs)
    # Sort ascending by go_rate so lowest-scoring patterns surface first
    return sorted(scores.values(), key=lambda r: r.go_rate)
```

---

## Step 5 — Add `pattern_effectiveness_min_runs` to `SubagentConfig` (`profile.py`)

```python
class SubagentConfig(BaseModel):
    ...
    pattern_effectiveness_min_runs: int = 5
    """Minimum worker runs required before a pattern receives a non-grey badge."""
```

---

## Step 6 — Frontend

### 6a. `web/src/api/schemas.ts`

```typescript
export type BadgeColor = "green" | "yellow" | "red" | "grey";

export interface PatternEffectivenessRecord {
  pattern_id: string;
  total_runs: number;
  go_count: number;
  no_go_count: number;
  go_rate: number;           // 0.0–1.0
  badge: BadgeColor;
  last_run_at: string | null;
}
```

### 6b. `web/src/api/client.ts`

```typescript
export async function fetchPatternEffectiveness(
  repoId: string
): Promise<PatternEffectivenessRecord[]> {
  const res = await fetch(`/api/dashboard/repos/${repoId}/patterns/effectiveness`);
  if (!res.ok) return [];
  return res.json();
}
```

### 6c. `web/src/features/patterns/PatternEffectivenessPanel.tsx` (new file)

Render a shadcn/ui `<Table>` with columns: Pattern ID | Runs | GO | NO-GO | GO Rate | Badge.
Badge is a `<Badge variant="outline">` with Tailwind colour classes keyed by `badge` value.
Fetch on mount via `useEffect`; re-fetch when `jobStatus === "completed"`.

```tsx
const BADGE_CLASSES: Record<BadgeColor, string> = {
  green:  "text-green-700 bg-green-50 border-green-200",
  yellow: "text-yellow-700 bg-yellow-50 border-yellow-200",
  red:    "text-red-700 bg-red-50 border-red-200",
  grey:   "text-slate-500 bg-slate-50 border-slate-200",
};
```

### 6d. Mount in Patterns tab

In the component that renders the Patterns tab (whichever page mounts `PatternEditor`),
add `<PatternEffectivenessPanel repoId={repo.id} />` below the existing editor card.

---

## Implementation Order Summary

1. `backlog/models.py` — add `pattern_id` to `WorkerRunRecord`, add `PatternEffectivenessRecord`
2. `profile.py` — add `SubagentConfig.pattern_effectiveness_min_runs`
3. `graphs/worker.py` — thread `pattern_id` into `WorkerRunRecord` on append
4. `services/effectiveness.py` — new module with `compute_effectiveness`
5. `api/routes/repos.py` — add GET endpoint
6. `web/src/api/schemas.ts` + `client.ts` — type + fetch helper
7. `web/src/features/patterns/PatternEffectivenessPanel.tsx` — new component
8. Patterns tab mount point — render panel

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Modify |
| `src/legacy_modernizer/profile.py` | Modify |
| `src/legacy_modernizer/graphs/worker.py` | Modify |
| `src/legacy_modernizer/services/effectiveness.py` | New |
| `src/legacy_modernizer/api/routes/repos.py` | Modify |
| `web/src/api/schemas.ts` | Modify |
| `web/src/api/client.ts` | Modify |
| `web/src/features/patterns/PatternEffectivenessPanel.tsx` | New |
| `tests/test_effectiveness.py` | New |

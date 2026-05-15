# Merge Rate Dashboard — Implementation Plan

**References:** `specs/2026-05-15-merge-rate-dashboard/requirements.md`

---

## Step Group 1 — `PatternMetrics` Pydantic schema

**File:** `src/legacy_modernizer/schemas/metrics.py` (new)

```python
"""Pydantic schemas for PR outcome metrics."""

from __future__ import annotations

from pydantic import BaseModel


class PatternMetrics(BaseModel):
    pattern_id: str
    open_prs: int = 0
    merged_prs: int = 0
    closed_unmerged: int = 0
    avg_time_to_merge_days: float | None = None
    total_tasks: int = 0
```

---

## Step Group 2 — `compute_pr_metrics` service

**File:** `src/legacy_modernizer/services/metrics.py` (new)

```python
"""Compute per-pattern PR outcome metrics from the backlog + GitHub."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.integrations.github_client import (
    GitHubClient,
    parse_github_repository,
    parse_pr_number_from_url,
    resolve_token,
)
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.schemas.metrics import PatternMetrics

logger = logging.getLogger(__name__)


def compute_pr_metrics(
    backlog_path: Path,
    runs_path: Path,
    profile: RepoProfile,
) -> list[PatternMetrics]:
    """Return per-pattern PR outcome aggregates.

    Fetches live PR state from GitHub for each task with a ``pr_url``.
    Rate-limit friendly: processes at most 100 PRs per call to avoid
    hitting GitHub's secondary rate limit.
    """
    token = resolve_token()
    if not token:
        logger.warning("compute_pr_metrics: GH_TOKEN not set; returning empty metrics")
        return []

    env = JsonBacklogStore(backlog_path, runs_path).load()
    tasks_with_pr = [t for t in env.tasks if t.pr_url]
    if not tasks_with_pr:
        return []

    owner, repo = parse_github_repository(profile)

    # Group task pr_urls by pattern_id
    pattern_tasks: dict[str, list] = defaultdict(list)
    for task in tasks_with_pr[:100]:
        pattern_tasks[task.pattern_id or "unknown"].append(task)

    result: list[PatternMetrics] = []

    with GitHubClient(token, owner, repo) as gh:
        for pattern_id, tasks in pattern_tasks.items():
            open_count = merged_count = closed_unmerged_count = 0
            merge_durations: list[float] = []

            for task in tasks:
                pr_number = parse_pr_number_from_url(task.pr_url)
                if pr_number is None:
                    continue
                try:
                    pr: dict[str, Any] = gh.get_pull(pr_number)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("get_pull #%s failed: %s", pr_number, exc)
                    continue

                state = pr.get("state", "")
                merged_at_raw: str | None = pr.get("merged_at")
                created_at_raw: str | None = pr.get("created_at")

                if state == "open":
                    open_count += 1
                elif state == "closed" and merged_at_raw:
                    merged_count += 1
                    # Compute time to merge
                    if created_at_raw:
                        try:
                            created = datetime.fromisoformat(
                                created_at_raw.replace("Z", "+00:00")
                            )
                            merged = datetime.fromisoformat(
                                merged_at_raw.replace("Z", "+00:00")
                            )
                            duration_days = (merged - created).total_seconds() / 86400.0
                            merge_durations.append(duration_days)
                        except ValueError:
                            pass
                elif state == "closed":
                    closed_unmerged_count += 1

            avg_days = (
                round(sum(merge_durations) / len(merge_durations), 2)
                if merge_durations
                else None
            )
            result.append(
                PatternMetrics(
                    pattern_id=pattern_id,
                    open_prs=open_count,
                    merged_prs=merged_count,
                    closed_unmerged=closed_unmerged_count,
                    avg_time_to_merge_days=avg_days,
                    total_tasks=len(tasks),
                )
            )

    return sorted(result, key=lambda m: m.pattern_id)
```

---

## Step Group 3 — FastAPI endpoint

**File:** `src/legacy_modernizer/api/routes/repos.py`

Import `compute_pr_metrics` and `PatternMetrics`. Add the endpoint after the
existing repo routes:

```python
from legacy_modernizer.schemas.metrics import PatternMetrics
from legacy_modernizer.services.metrics import compute_pr_metrics

@router.get("/{repo_id}/metrics", response_model=list[PatternMetrics])
async def get_repo_metrics(repo_id: str) -> list[PatternMetrics]:
    """Return per-pattern PR outcome metrics for the given repo."""
    store = get_repo_store()
    store.load()
    repo = store.get(repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repo not found")

    profile_path = Path(repo.profile_path) if repo.profile_path else None
    if profile_path is None or not profile_path.exists():
        raise HTTPException(status_code=422, detail="Repo has no valid profile_path")

    from legacy_modernizer.profile import RepoProfile
    profile = RepoProfile.from_yaml(profile_path)

    backlog_path = Path(repo.local_path) / ".modernizer" / "backlog.json"
    runs_path = Path(repo.local_path) / ".modernizer" / "worker_runs.jsonl"

    return compute_pr_metrics(backlog_path, runs_path, profile)
```

---

## Step Group 4 — Frontend: Zod schema and API client helper

**File:** `web/src/api/schemas.ts`

Add at the end of the existing schemas:

```typescript
import { z } from 'zod'

export const PatternMetricsSchema = z.object({
  pattern_id: z.string(),
  open_prs: z.number().int(),
  merged_prs: z.number().int(),
  closed_unmerged: z.number().int(),
  avg_time_to_merge_days: z.number().nullable(),
  total_tasks: z.number().int(),
})

export type PatternMetrics = z.infer<typeof PatternMetricsSchema>
export const PatternMetricsListSchema = z.array(PatternMetricsSchema)
```

**File:** `web/src/api/client.ts`

Add after existing helpers:

```typescript
import { PatternMetricsListSchema, type PatternMetrics } from './schemas'

export async function fetchRepoMetrics(repoId: string): Promise<PatternMetrics[]> {
  return fetchJsonParsed(`/api/repos/${repoId}/metrics`, PatternMetricsListSchema)
}
```

---

## Step Group 5 — Board tab: PR Metrics panel

**File:** `web/src/features/board/BoardTab.tsx`

Add state and effect for metrics data. Insert a collapsible metrics table below
the existing kanban columns:

```tsx
import { fetchRepoMetrics } from '../../api/client'
import type { PatternMetrics } from '../../api/schemas'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'

// Inside the BoardTab component:
const [metrics, setMetrics] = useState<PatternMetrics[]>([])
const [metricsLoading, setMetricsLoading] = useState(false)

useEffect(() => {
  if (!repoId) return
  setMetricsLoading(true)
  fetchRepoMetrics(repoId)
    .then(setMetrics)
    .catch((err: unknown) => console.error('metrics fetch failed', err))
    .finally(() => setMetricsLoading(false))
}, [repoId])

// JSX (place after closing tag of kanban board section):
{metrics.length > 0 && (
  <section className="mt-6">
    <h2 className="text-sm font-semibold text-muted-foreground mb-2">PR Metrics by Pattern</h2>
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Pattern</TableHead>
          <TableHead className="text-right">Open</TableHead>
          <TableHead className="text-right">Merged</TableHead>
          <TableHead className="text-right">Closed w/o merge</TableHead>
          <TableHead className="text-right">Avg days to merge</TableHead>
          <TableHead className="text-right">Total tasks</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {metrics.map((m) => (
          <TableRow key={m.pattern_id}>
            <TableCell className="font-mono text-xs">{m.pattern_id}</TableCell>
            <TableCell className="text-right">{m.open_prs}</TableCell>
            <TableCell className="text-right">{m.merged_prs}</TableCell>
            <TableCell className="text-right">{m.closed_unmerged}</TableCell>
            <TableCell className="text-right">
              {m.avg_time_to_merge_days != null
                ? m.avg_time_to_merge_days.toFixed(1)
                : '—'}
            </TableCell>
            <TableCell className="text-right">{m.total_tasks}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  </section>
)}
{metricsLoading && (
  <p className="text-xs text-muted-foreground mt-4">Loading metrics…</p>
)}
```

---

## Step Group 6 — Unit tests

**File:** `tests/test_metrics.py` (new)

Key scenarios:
- All PRs are merged → `merged_prs == N`, `avg_time_to_merge_days` is set
- Mixed open/merged/closed-unmerged → counts are correct
- No GH_TOKEN → returns `[]` with a warning log, no exception
- `get_pull` raises for one PR → that PR is skipped; others are included
- Pattern with no tasks in backlog → not included in result

---

## Implementation Order Summary

1. Create `schemas/metrics.py` with `PatternMetrics` (Step 1)
2. Create `services/metrics.py` with `compute_pr_metrics` (Step 2)
3. Add `GET /{repo_id}/metrics` endpoint to `api/routes/repos.py` (Step 3)
4. Add Zod schema and `fetchRepoMetrics` to frontend (Step 4)
5. Render PR Metrics table in `BoardTab.tsx` (Step 5)
6. Write backend unit tests (Step 6)
7. `make lint && make test-python && make test` (includes ESLint)

---

## Files Changed Table

| File | Action |
|---|---|
| `src/legacy_modernizer/schemas/metrics.py` | Create |
| `src/legacy_modernizer/services/metrics.py` | Create |
| `src/legacy_modernizer/api/routes/repos.py` | Edit — add `/metrics` route |
| `web/src/api/schemas.ts` | Edit — add `PatternMetrics` Zod schema |
| `web/src/api/client.ts` | Edit — add `fetchRepoMetrics` |
| `web/src/features/board/BoardTab.tsx` | Edit — add metrics panel |
| `tests/test_metrics.py` | Create |

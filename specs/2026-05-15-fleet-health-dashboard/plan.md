# Fleet Health Dashboard — Implementation Plan

**Reference:** `specs/2026-05-15-fleet-health-dashboard/requirements.md`

---

## Step 1 — Pydantic schemas (`schemas/fleet.py`)

Create `src/legacy_modernizer/schemas/fleet.py`:

```python
"""Fleet health response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class QuotaSnapshot(BaseModel):
    discover_runs: int = 0
    worker_tasks: int = 0
    pr_review_cycles: int = 0
    discover_limit: int | None = None
    worker_tasks_limit: int | None = None


class RepoHealthRecord(BaseModel):
    repo_id: str
    repo_name: str
    last_run_at: str | None = None
    last_failed_at: str | None = None
    quota_used_today: QuotaSnapshot = Field(default_factory=QuotaSnapshot)
    open_prs: int = 0
    error_rate_7d: float = 0.0
    last_error: str | None = None
    status: Literal["healthy", "degraded", "failing"] = "healthy"


class FleetHealthResponse(BaseModel):
    repos: list[RepoHealthRecord] = Field(default_factory=list)
    generated_at: str = ""
```

---

## Step 2 — `FleetHealthService` (`services/fleet_health.py`)

Create `src/legacy_modernizer/services/fleet_health.py`:

```python
"""Fleet-wide health metrics aggregation."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.core.paths import optional_allowed_path
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.schemas.fleet import FleetHealthResponse, QuotaSnapshot, RepoHealthRecord
from legacy_modernizer.services import orchestration
from legacy_modernizer.services.store import get_repo_store

logger = logging.getLogger(__name__)


def _error_rate_7d(runs_path: Path) -> float:
    if not runs_path.exists():
        return 0.0
    cutoff = datetime.now(UTC) - timedelta(days=7)
    total = done = 0
    try:
        text = runs_path.read_text(encoding="utf-8")
    except OSError:
        return 0.0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        # Skip non-worker-run lines (e.g. NodeRunLog with type="node_run")
        if obj.get("type") not in (None, "worker_run"):
            continue
        started = obj.get("started_at", "")
        try:
            ts = datetime.fromisoformat(started.replace("Z", "+00:00"))
        except Exception:
            continue
        if ts < cutoff:
            continue
        total += 1
        if obj.get("outcome") == "done":
            done += 1
    return 0.0 if total == 0 else round(1.0 - done / total, 4)


def _open_pr_count(backlog_path: Path, runs_path: Path) -> int:
    try:
        env = JsonBacklogStore(backlog_path, runs_path).load()
    except Exception:
        return 0
    return sum(1 for t in env.tasks if t.pr_url and t.status != "done")


def _derive_status(
    record: RepoHealthRecord,
    quota: QuotaSnapshot,
) -> Literal["healthy", "degraded", "failing"]:
    if record.last_failed_at and (
        record.last_run_at is None or record.last_failed_at >= record.last_run_at
    ):
        if record.error_rate_7d >= 0.5:
            return "failing"
    if record.error_rate_7d >= 0.5:
        return "failing"
    if record.error_rate_7d >= 0.2:
        return "degraded"
    if quota.worker_tasks_limit and quota.worker_tasks_limit > 0:
        usage_pct = quota.worker_tasks / quota.worker_tasks_limit
        if usage_pct > 0.8:
            return "degraded"
    return "healthy"


def get_fleet_health() -> FleetHealthResponse:
    store = get_repo_store()
    store.load()
    repos = store.list()
    records: list[RepoHealthRecord] = []

    for repo in repos:
        try:
            orchestration.sync_quota_periods(repo.id)
            store.load()
            current = store.get(repo.id)
            if current is None:
                continue

            # Load profile to get effective limits
            profile: RepoProfile | None = None
            try:
                from legacy_modernizer.core.paths import resolve_allowed_path
                prof_path = resolve_allowed_path(
                    current.profile_path, must_exist=True, is_dir=False
                )
                profile = RepoProfile.load(prof_path)
            except Exception:
                pass

            lim = orchestration.effective_limits(current, profile) if profile else None

            quota = QuotaSnapshot(
                discover_runs=current.agent_quota_discover_day or 0,
                worker_tasks=current.agent_quota_worker_tasks_day or 0,
                pr_review_cycles=current.agent_quota_pr_review_day or 0,
                discover_limit=lim.max_discover_runs_per_day if lim else None,
                worker_tasks_limit=lim.max_worker_tasks_per_day if lim else None,
            )

            # Resolve backlog / runs paths
            bp = optional_allowed_path(current.backlog_path)
            if bp:
                bp = bp.resolve()
                rp_str = current.runs_log_path
                rp = optional_allowed_path(rp_str)
                runs_path = rp.resolve() if rp else bp.with_suffix(".runs.jsonl")
                open_prs = _open_pr_count(bp, runs_path) if bp.exists() else 0
                error_rate = _error_rate_7d(runs_path)
            else:
                open_prs = 0
                error_rate = 0.0
                runs_path = Path("/dev/null")

            rec = RepoHealthRecord(
                repo_id=repo.id,
                repo_name=current.name,
                last_run_at=current.agent_last_cycle_at or None,
                last_failed_at=current.agent_last_failed_at or None,
                quota_used_today=quota,
                open_prs=open_prs,
                error_rate_7d=error_rate,
                last_error=None,
            )
            rec.status = _derive_status(rec, quota)
            records.append(rec)
        except Exception:
            logger.warning("fleet_health: error processing repo %s", repo.id, exc_info=True)
            continue

    return FleetHealthResponse(
        repos=records,
        generated_at=datetime.now(UTC).isoformat(),
    )
```

---

## Step 3 — New route file (`api/routes/fleet.py`)

Create `src/legacy_modernizer/api/routes/fleet.py`:

```python
"""HTTP routes: fleet health dashboard."""

from __future__ import annotations

from fastapi import APIRouter

from legacy_modernizer.schemas.fleet import FleetHealthResponse
from legacy_modernizer.services import fleet_health as fleet_health_service

router = APIRouter()


@router.get("/fleet/health")
def get_fleet_health() -> FleetHealthResponse:
    return fleet_health_service.get_fleet_health()
```

---

## Step 4 — Register router (`api/router.py`)

```python
from legacy_modernizer.api.routes import fleet

api_router.include_router(fleet.router)
```

---

## Step 5 — Frontend TypeScript types (`web/src/api/schemas.ts`)

```typescript
export interface QuotaSnapshot {
  discover_runs: number
  worker_tasks: number
  pr_review_cycles: number
  discover_limit: number | null
  worker_tasks_limit: number | null
}

export interface RepoHealthRecord {
  repo_id: string
  repo_name: string
  last_run_at: string | null
  last_failed_at: string | null
  quota_used_today: QuotaSnapshot
  open_prs: number
  error_rate_7d: number
  last_error: string | null
  status: 'healthy' | 'degraded' | 'failing'
}

export interface FleetHealthResponse {
  repos: RepoHealthRecord[]
  generated_at: string
}
```

---

## Step 6 — Fetch helper (`web/src/api/client.ts`)

```typescript
export async function fetchFleetHealth(): Promise<FleetHealthResponse> {
  const res = await fetch('/api/fleet/health')
  if (!res.ok) throw new Error(`fleet health fetch failed: ${res.status}`)
  return res.json()
}
```

---

## Step 7 — `FleetTab.tsx` (`web/src/features/fleet/FleetTab.tsx`)

```tsx
import { useQuery } from '@tanstack/react-query'
import { ExternalLink } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { fetchFleetHealth } from '@/api/client'
import type { RepoHealthRecord } from '@/api/schemas'

function statusBadge(status: RepoHealthRecord['status']) {
  const variants = {
    healthy: 'bg-green-100 text-green-800',
    degraded: 'bg-amber-100 text-amber-800',
    failing: 'bg-red-100 text-red-800',
  }
  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${variants[status]}`}>
      {status}
    </span>
  )
}

function relativeTime(iso: string | null): string {
  if (!iso) return '—'
  const sec = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (sec < 60) return 'just now'
  const min = Math.floor(sec / 60)
  if (min < 60) return `${min}m ago`
  const hr = Math.floor(min / 60)
  if (hr < 24) return `${hr}h ago`
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

function quotaLabel(snap: RepoHealthRecord['quota_used_today']): string {
  const tasks = snap.worker_tasks_limit != null
    ? `${snap.worker_tasks} / ${snap.worker_tasks_limit} tasks`
    : `${snap.worker_tasks} tasks`
  return tasks
}

export function FleetTab({ onSelectRepo }: { onSelectRepo: (repoId: string) => void }) {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['fleet-health'],
    queryFn: fetchFleetHealth,
    staleTime: 30_000,
    refetchInterval: 60_000,
  })

  if (isLoading) return <p className="p-4 text-sm text-gray-500">Loading fleet health…</p>
  if (isError) return <p className="p-4 text-sm text-red-600">Failed to load fleet health.</p>

  return (
    <div className="p-4">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Repository</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Last Run</TableHead>
            <TableHead>Quota (Today)</TableHead>
            <TableHead>Open PRs</TableHead>
            <TableHead>Error Rate 7d</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data?.repos.map((r) => (
            <TableRow
              key={r.repo_id}
              className="cursor-pointer hover:bg-gray-50"
              onClick={() => onSelectRepo(r.repo_id)}
            >
              <TableCell className="font-medium">{r.repo_name}</TableCell>
              <TableCell>{statusBadge(r.status)}</TableCell>
              <TableCell className="text-sm text-gray-600">{relativeTime(r.last_run_at)}</TableCell>
              <TableCell className="text-sm">{quotaLabel(r.quota_used_today)}</TableCell>
              <TableCell className="text-sm">
                {r.open_prs > 0 ? (
                  <span className="inline-flex items-center gap-1">
                    {r.open_prs}
                    <ExternalLink className="h-3 w-3 text-gray-400" />
                  </span>
                ) : (
                  r.open_prs
                )}
              </TableCell>
              <TableCell className="text-sm">
                {(r.error_rate_7d * 100).toFixed(0)}%
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}
```

---

## Step 8 — Register Fleet tab in navigation

In the main tab bar component (likely `web/src/App.tsx` or a layout component),
add a "Fleet" tab entry that renders `<FleetTab onSelectRepo={...} />`.
The `onSelectRepo` callback should update the selected repo id so clicking a row
navigates to that repo's detail view.

---

## Implementation Order Summary

1. `schemas/fleet.py` — Pydantic schemas
2. `services/fleet_health.py` — `get_fleet_health()`, helpers
3. `api/routes/fleet.py` — new route file
4. `api/router.py` — include fleet router
5. `web/src/api/schemas.ts` — TS types
6. `web/src/api/client.ts` — `fetchFleetHealth()`
7. `web/src/features/fleet/FleetTab.tsx` — new component
8. Navigation — register Fleet tab

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/schemas/fleet.py` | New |
| `src/legacy_modernizer/services/fleet_health.py` | New |
| `src/legacy_modernizer/api/routes/fleet.py` | New |
| `src/legacy_modernizer/api/router.py` | Modify |
| `web/src/api/schemas.ts` | Modify |
| `web/src/api/client.ts` | Modify |
| `web/src/features/fleet/FleetTab.tsx` | New |
| `web/src/App.tsx` (or layout component) | Modify |
| `tests/test_fleet_health.py` | New |

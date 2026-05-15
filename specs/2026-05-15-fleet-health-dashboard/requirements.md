# Fleet Health Dashboard

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

When operating a fleet of repositories, operators have no single view to answer:

- Which repo last ran, and when?
- Which repos are consuming their daily Bedrock quota?
- How many PRs are open (worker output waiting for human review)?
- Which repos have been failing consistently?

The existing Overview tab (`web/src/features/overview/OverviewTab.tsx`) shows a
single-repo journey checklist. There is no fleet-wide health signal. Operators must
click into each repo individually and read logs to answer the above questions.

---

## Goal

Add `GET /api/fleet/health` returning per-repo health metrics, and render them as a
new Fleet tab (or an extension of the Overview tab) showing a table with: repo name,
last run timestamp, today's quota usage, open PR count, and 7-day error rate.

---

## Scope

### In scope

- New FastAPI route `GET /api/fleet/health` returning:
  ```json
  {
    "repos": [
      {
        "repo_id": "acme-php",
        "repo_name": "Acme PHP Monolith",
        "last_run_at": "2026-05-15T08:30:00Z",
        "quota_used_today": {
          "discover_runs": 1,
          "worker_tasks": 3,
          "pr_review_cycles": 0,
          "discover_limit": 5,
          "worker_tasks_limit": 10
        },
        "open_prs": 2,
        "error_rate_7d": 0.25,
        "last_error": "Quota exceeded (discover_day_quota)",
        "status": "healthy"   // "healthy" | "degraded" | "failing"
      }
    ],
    "generated_at": "2026-05-15T09:00:00Z"
  }
  ```
- `open_prs`: count of `BacklogTask` records with `pr_url != null` and
  `status != "done"` from the repo's backlog file
- `error_rate_7d`: fraction of `WorkerRunRecord` entries in the last 7 days where
  `outcome != "done"`, read from `worker_runs.jsonl`
- `status` derived from heuristics:
  - `"healthy"` — last run succeeded and error_rate_7d < 0.2
  - `"degraded"` — error_rate_7d >= 0.2 or quota > 80% consumed
  - `"failing"` — last run failed or error_rate_7d >= 0.5
- New `FleetHealthService` in `services/fleet_health.py`
- New React component `web/src/features/fleet/FleetTab.tsx` rendering a shadcn/ui
  `<Table>` with sortable columns and status badge
- New "Fleet" tab entry in the main navigation / tab bar alongside Overview, Board,
  Agent, etc.

### Out of scope

- Historical trending beyond 7-day error rate
- Alerting / webhook dispatch on fleet health degradation
- Per-node or per-subagent error breakdown
- GitHub API calls to retrieve PR status (use backlog data only)
- Auto-remediation or self-healing actions

---

## Architecture Overview

### `FleetHealthService` (`services/fleet_health.py`)

```python
@dataclass
class RepoHealthRecord:
    repo_id: str
    repo_name: str
    last_run_at: str | None           # ISO-8601 UTC from StoredRepo.agent_last_cycle_at
    last_failed_at: str | None        # StoredRepo.agent_last_failed_at
    quota_used_today: QuotaSnapshot
    open_prs: int
    error_rate_7d: float
    last_error: str | None
    status: Literal["healthy", "degraded", "failing"]

@dataclass
class QuotaSnapshot:
    discover_runs: int
    worker_tasks: int
    pr_review_cycles: int
    discover_limit: int | None
    worker_tasks_limit: int | None
```

The service function `get_fleet_health() -> list[RepoHealthRecord]`:
1. Calls `get_repo_store().list()` for all repos
2. For each repo, calls `orchestration.sync_quota_periods(repo_id)` to ensure
   daily counters are current
3. Reads `agent_quota_discover_day`, `agent_quota_worker_tasks_day`,
   `agent_quota_pr_review_day` from `StoredRepo`
4. Loads `BacklogEnvelope` (if backlog file exists) to count open PRs
5. Reads the last 7 days of `worker_runs.jsonl` to compute `error_rate_7d`
6. Derives `status` via the heuristics in scope

### `error_rate_7d` calculation

```python
from datetime import UTC, datetime, timedelta

def _error_rate_7d(runs_path: Path) -> float:
    if not runs_path.exists():
        return 0.0
    cutoff = datetime.now(UTC) - timedelta(days=7)
    total = done = 0
    for line in runs_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if obj.get("type") not in (None, "worker_run"):
            continue    # skip NodeRunLog lines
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
```

### New API route

```python
# src/legacy_modernizer/api/routes/fleet.py

@router.get("/fleet/health")
def get_fleet_health_endpoint() -> FleetHealthResponse:
    records = fleet_health_service.get_fleet_health()
    return FleetHealthResponse(
        repos=records,
        generated_at=datetime.now(UTC).isoformat(),
    )
```

### Frontend: `FleetTab.tsx`

A new component in `web/src/features/fleet/FleetTab.tsx`:
- Fetches `GET /api/fleet/health` via `useQuery` (react-query, 30-second stale time)
- Renders a shadcn/ui `<Table>` with columns:
  - Repo name
  - Status badge (green/amber/red using Tailwind colour tokens from existing design)
  - Last run (relative time, e.g. "2h ago")
  - Quota (e.g. "3 / 10 tasks")
  - Open PRs (count with external link icon if > 0)
  - Error rate 7d (percentage)
- Clicking a row navigates to that repo's individual dashboard

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/services/fleet_health.py` | New — `FleetHealthService`, `get_fleet_health()`, `_error_rate_7d()` |
| `src/legacy_modernizer/schemas/fleet.py` | New — `QuotaSnapshot`, `RepoHealthRecord`, `FleetHealthResponse` Pydantic schemas |
| `src/legacy_modernizer/api/routes/fleet.py` | New — `GET /fleet/health` route |
| `src/legacy_modernizer/api/router.py` | Include `fleet.router` |
| `web/src/api/schemas.ts` | Add `QuotaSnapshot`, `RepoHealthRecord`, `FleetHealthResponse` TS types |
| `web/src/api/client.ts` | Add `fetchFleetHealth()` |
| `web/src/features/fleet/FleetTab.tsx` | New component |
| `tests/test_fleet_health.py` | New test file |

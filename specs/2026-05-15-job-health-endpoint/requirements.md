# Job Health Endpoint

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

The existing `GET /api/health` response (`api/routes/health.py`) reports server
and scheduler state but has no visibility into the in-memory job registry managed
by `services/agent_jobs.py`. A job whose thread crashes silently or whose SSE
consumer disconnects can remain in `status == "running"` indefinitely.

Operators have no way to detect stuck jobs without manual inspection of logs or
source code, making on-call triage slow and error-prone.

---

## Goal

Surface stuck `running` jobs (jobs whose `status` has been `"running"` for longer
than a configurable threshold) in the `/api/health` response as a `stuck_jobs`
list, and flag the overall `ok` field as `False` when any stuck job is detected.

---

## Scope

### In scope

- A `stuck_threshold_minutes` config knob (default 30) in `core/config.py`
  via `pydantic-settings`
- A `get_stuck_jobs(threshold_minutes: int)` helper in `services/agent_jobs.py`
  that iterates `_jobs` and returns jobs where
  `status == "running"` and elapsed time exceeds the threshold
- Updating `/api/health` to call `get_stuck_jobs` and include a `stuck_jobs`
  list in the response
- Setting `ok: False` in the health response when `len(stuck_jobs) > 0`

### Out of scope

- Auto-cancellation of stuck jobs (separate policy decision)
- Persistent health history or alerting integrations
- Discovery or PR-review job stuck detection (same mechanism, can be added later)

---

## Architecture Overview

### Stuck job detection

`AgentJob.created_at` is a `float` (Unix timestamp, set at construction time).
There is no separate `started_at` timestamp for when the thread transitioned to
`running`. To keep the implementation simple, use `created_at` as the reference
time. Jobs that have been queued or running for longer than the threshold are
candidates — filter additionally on `status == "running"`.

```python
def get_stuck_jobs(threshold_minutes: int = 30) -> list[dict[str, Any]]:
    now = time.time()
    cutoff = threshold_minutes * 60
    with _registry_lock:
        jobs = list(_jobs.values())
    return [
        {
            "job_id": j.id,
            "repo_id": j.repo_id,
            "kind": j.kind,
            "running_for_minutes": round((now - j.created_at) / 60, 1),
        }
        for j in jobs
        if j.status == "running" and (now - j.created_at) > cutoff
    ]
```

### Health response change

```json
{
  "ok": false,
  "workspace_root": "/data/workspace",
  "workspace_enforced": true,
  "dashboard_catalog": "/data/repos.json",
  "stuck_jobs": [
    {
      "job_id": "a1b2c3",
      "repo_id": "my-repo",
      "kind": "worker",
      "running_for_minutes": 47.3
    }
  ]
}
```

When no stuck jobs exist, `stuck_jobs` is an empty list and `ok` remains `True`
(assuming no other health check fails).

### Config

Add to `Settings` in `core/config.py`:

```python
modernizer_stuck_job_threshold_minutes: int = 30
```

This allows operators to adjust the threshold via the `.env` file without
redeploying.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/core/config.py` | Add `modernizer_stuck_job_threshold_minutes: int = 30` |
| `src/legacy_modernizer/services/agent_jobs.py` | Add `get_stuck_jobs(threshold_minutes)` |
| `src/legacy_modernizer/api/routes/health.py` | Call `get_stuck_jobs`; merge into response; set `ok=False` if any |

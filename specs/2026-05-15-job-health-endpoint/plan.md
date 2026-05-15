# Job Health Endpoint — Implementation Plan

**Reference:** `specs/2026-05-15-job-health-endpoint/requirements.md`

---

## Step 1 — Add config knob (`core/config.py`)

**Before:**
```python
class Settings(BaseSettings):
    ...
    bedrock_model_id: str = ""
    aws_region: str = ""
```

**After:**
```python
class Settings(BaseSettings):
    ...
    bedrock_model_id: str = ""
    aws_region: str = ""
    modernizer_stuck_job_threshold_minutes: int = 30
```

No migration needed; `pydantic-settings` uses the default when the env var is
absent.

---

## Step 2 — Add `get_stuck_jobs` to `services/agent_jobs.py`

Add after the `list_all_agent_jobs` function:

```python
def get_stuck_jobs(threshold_minutes: int | None = None) -> list[dict[str, Any]]:
    """Return metadata for jobs that have been in 'running' status beyond the threshold."""
    from legacy_modernizer.core.config import settings  # local import to avoid circular

    minutes = threshold_minutes if threshold_minutes is not None else settings.modernizer_stuck_job_threshold_minutes
    cutoff_secs = minutes * 60
    now = time.time()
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
        if j.status == "running" and (now - j.created_at) > cutoff_secs
    ]
```

Notes:
- Uses the same `_registry_lock` pattern already in the module.
- `created_at` is a `float` Unix timestamp (set in `AgentJob.__post_init__` via
  `time.time()`).
- Returns a plain `list[dict]` to avoid introducing a new Pydantic model just for
  health output.

---

## Step 3 — Update `/api/health` (`api/routes/health.py`)

**Before:**
```python
from legacy_modernizer.core.paths import workspace_root
from legacy_modernizer.services.autonomous_scheduler import scheduler_status_for_health
from legacy_modernizer.services.store import web_repos_catalog_path

@router.get("/health")
def health() -> dict[str, Any]:
    base = workspace_root()
    out: dict[str, Any] = {
        "ok": True,
        ...
    }
    try:
        out.update(scheduler_status_for_health())
    except Exception:
        logger.exception("health_scheduler_snapshot_failed")
    return out
```

**After:**
```python
from legacy_modernizer.core.paths import workspace_root
from legacy_modernizer.services.agent_jobs import get_stuck_jobs
from legacy_modernizer.services.autonomous_scheduler import scheduler_status_for_health
from legacy_modernizer.services.store import web_repos_catalog_path

@router.get("/health")
def health() -> dict[str, Any]:
    base = workspace_root()
    out: dict[str, Any] = {
        "ok": True,
        "workspace_root": str(base) if base else None,
        "workspace_enforced": base is not None,
        "dashboard_catalog": str(web_repos_catalog_path()),
    }
    try:
        out.update(scheduler_status_for_health())
    except Exception:
        logger.exception("health_scheduler_snapshot_failed")
    try:
        stuck = get_stuck_jobs()
        out["stuck_jobs"] = stuck
        if stuck:
            out["ok"] = False
    except Exception:
        logger.exception("health_stuck_jobs_check_failed")
        out["stuck_jobs"] = []
    return out
```

Key decisions:
- Wrap in `try/except` to match the existing pattern for `scheduler_status_for_health`.
- Only set `ok=False`; never upgrade `ok` from `False` to `True` (other checks
  may have already set it false).

---

## Implementation Order Summary

1. `core/config.py` — add `modernizer_stuck_job_threshold_minutes`
2. `services/agent_jobs.py` — add `get_stuck_jobs`
3. `api/routes/health.py` — integrate `get_stuck_jobs` into response

This is a pure-backend change; no frontend modifications are required. The
dashboard frontend already polls `/api/health` to show server status.

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/core/config.py` | Modify |
| `src/legacy_modernizer/services/agent_jobs.py` | Modify |
| `src/legacy_modernizer/api/routes/health.py` | Modify |

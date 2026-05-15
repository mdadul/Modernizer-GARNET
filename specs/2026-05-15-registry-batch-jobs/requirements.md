# Registry Batch Jobs

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

Today, a discover+worker cycle must be triggered individually for each registered
repository. When the registry contains many repos, operators must fire N separate
`POST /api/dashboard/agent` requests and track N separate job streams. There is
no single command to sweep all enabled registry entries in one operation.

Concurrency is managed today by `_job_slot` (a `threading.Semaphore` limited to
`MODERNIZER_MAX_CONCURRENT_JOBS`), but that semaphore only guards against
individual repo endpoints being hammered. Nothing enforces a fleet-wide concurrency
budget or prevents every repo from queueing simultaneously.

As fleet size grows beyond ~5 repos, the lack of a batch endpoint becomes a
significant operational pain point for scheduled CI triggers and cron-based
automation.

---

## Goal

Add `POST /api/registry/run-cycle` that iterates every enabled `RegistryRepoEntry`,
starts a discover+worker job for each one in sequence (subject to the existing
`_job_slot` semaphore), emits per-repo SSE events on a single stream, and handles
individual repo failures without aborting the entire batch.

---

## Scope

### In scope

- New FastAPI route `POST /api/registry/run-cycle` accepting a JSON body:
  ```json
  { "dry_run": false, "skip_discover": false, "registry_path": "/path/to/registry.yaml" }
  ```
- Background thread that iterates `RegistryFile.repos` in order, skipping
  `enabled: false` entries
- Per-repo job creation via the existing `start_agent_job` machinery so that quota
  accounting, SSE buffering, and `_running_repo_ids` guard all apply unchanged
- SSE event envelope that tags every event with `{ "repo_id": "...", ...event }`
- A new `BatchCycleJob` dataclass (similar to `AgentJob`) tracking overall batch
  state: `total`, `completed`, `failed`, `skipped`
- Respect `MODERNIZER_MAX_CONCURRENT_JOBS` by acquiring `_job_slot` before
  launching each repo's sub-job and releasing after it finishes (serial-by-default;
  true parallel dispatch is out of scope)
- Per-repo error isolation: if `start_agent_job` raises (quota exceeded, repo not
  found, already running), emit an `{ "type": "repo_skipped", "reason": "..." }`
  event and continue to the next repo
- New `GET /api/registry/batch-jobs/{id}` for polling batch status without SSE

### Out of scope

- Parallel per-repo execution (concurrency > 1 across repos in a single batch)
- Scheduling / cron trigger (separate feature)
- Cross-repo quota aggregation
- Registry CRUD operations

---

## Architecture Overview

### New dataclass `BatchCycleJob`

```python
# src/legacy_modernizer/services/agent_jobs.py

@dataclass
class BatchCycleJob:
    id: str
    registry_path: str
    dry_run: bool
    skip_discover: bool
    created_at: float = field(default_factory=time.time)
    status: Literal["running", "completed", "failed"] = "running"
    total: int = 0
    completed: int = 0
    failed: int = 0
    skipped: int = 0
    _buffer: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=_MAX_BUFFER))
    _lock: threading.Lock = field(default_factory=threading.Lock)
```

### Registry path resolution

The `registry_path` in the request body is validated with `resolve_allowed_path`
(same pattern as `profile_path`). The `RegistryFile.load(registry_path)` call
is wrapped in a try/except to emit a top-level `{ "type": "error" }` event and
abort the batch if the file is unreadable.

### Per-repo iteration loop

```python
for entry in registry.repos:
    if not entry.enabled:
        emit({"type": "repo_skipped", "repo_id": entry.id, "reason": "disabled"})
        batch.skipped += 1
        continue
    try:
        job = start_agent_job(entry.id, AgentJobStartBody(
            kind="run_cycle",
            dry_run=batch.dry_run,
            skip_discover=batch.skip_discover,
        ))
        # Block until job thread completes
        job._thread.join()
        if job.status == "completed":
            batch.completed += 1
        else:
            batch.failed += 1
            emit({"type": "repo_failed", "repo_id": entry.id, "error": job.error})
    except (RuntimeError, ValueError) as exc:
        batch.skipped += 1
        emit({"type": "repo_skipped", "repo_id": entry.id, "reason": str(exc)})
```

All events emitted into the batch buffer are tagged with `repo_id` so the
frontend (or CI log) can demux them.

### SSE streaming

`GET /api/registry/batch-jobs/{id}/stream` returns a `StreamingResponse` that
polls `BatchCycleJob._buffer` with the same `read_events_after` pattern used by
`AgentJob`. The stream closes when `batch.status` leaves `"running"` and the
buffer is drained.

### Router wiring

```python
# src/legacy_modernizer/api/router.py
from legacy_modernizer.api.routes import registry_batch
api_router.include_router(registry_batch.router, prefix="/registry")
```

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/services/agent_jobs.py` | Add `BatchCycleJob`, `start_batch_cycle_job`, `get_batch_cycle_job` |
| `src/legacy_modernizer/api/routes/registry_batch.py` | New file — `POST /run-cycle`, `GET /batch-jobs/{id}`, `GET /batch-jobs/{id}/stream` |
| `src/legacy_modernizer/api/router.py` | Include `registry_batch.router` under `/registry` prefix |
| `src/legacy_modernizer/schemas/agent.py` | Add `BatchCycleStartBody`, `BatchCycleStatusResponse` Pydantic schemas |
| `tests/test_registry_batch_jobs.py` | New test file |

# Registry Batch Jobs — Implementation Plan

**Reference:** `specs/2026-05-15-registry-batch-jobs/requirements.md`

---

## Step 1 — Add Pydantic schemas (`schemas/agent.py`)

Add request and response models alongside the existing `AgentJobStartBody`.

```python
class BatchCycleStartBody(BaseModel):
    dry_run: bool = False
    skip_discover: bool = False
    registry_path: str = Field(..., description="Absolute path to registry YAML file.")

class BatchCycleStatusResponse(BaseModel):
    id: str
    status: str          # "running" | "completed" | "failed"
    total: int
    completed: int
    failed: int
    skipped: int
    created_at: float
    stream_url: str
```

---

## Step 2 — Add `BatchCycleJob` and service functions (`services/agent_jobs.py`)

### 2a. New dataclass

Insert after the `AgentJob` dataclass definition.

```python
_batch_jobs: dict[str, "BatchCycleJob"] = {}

@dataclass
class BatchCycleJob:
    id: str
    registry_path: str
    dry_run: bool
    skip_discover: bool
    created_at: float = field(default_factory=lambda: time.time())
    status: Literal["running", "completed", "failed"] = "running"
    total: int = 0
    completed: int = 0
    failed: int = 0
    skipped: int = 0
    _buffer: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=_MAX_BUFFER))
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _thread: threading.Thread | None = None

    def append_event(self, payload: dict[str, Any]) -> None:
        with self._lock:
            self._buffer.append(payload)

    def read_events_after(self, start_index: int) -> tuple[list[dict[str, Any]], int, str]:
        with self._lock:
            buf = list(self._buffer)
            st = self.status
        n = len(buf)
        return buf[start_index:n], n, st
```

### 2b. `start_batch_cycle_job` function

```python
def start_batch_cycle_job(body: "BatchCycleStartBody") -> BatchCycleJob:
    from legacy_modernizer.registry.models import RegistryFile
    from legacy_modernizer.core.paths import resolve_allowed_path
    from legacy_modernizer.schemas.agent import AgentJobStartBody, BatchCycleStartBody

    reg_path = resolve_allowed_path(body.registry_path, must_exist=True, is_dir=False)

    batch = BatchCycleJob(
        id=uuid.uuid4().hex,
        registry_path=str(reg_path),
        dry_run=body.dry_run,
        skip_discover=body.skip_discover,
    )

    def _run() -> None:
        try:
            registry = RegistryFile.load(batch.registry_path)
        except Exception as exc:
            batch.append_event({"type": "error", "message": f"Cannot load registry: {exc}"})
            batch.append_event({"type": "done"})
            batch.status = "failed"
            return

        enabled = registry.repos
        batch.total = sum(1 for e in enabled if e.enabled)
        batch.append_event({
            "type": "thought",
            "agent": "BatchOrchestrator",
            "message": f"Registry loaded. {batch.total} enabled repo(s) to process.",
        })

        for entry in enabled:
            if not entry.enabled:
                batch.skipped += 1
                batch.append_event({
                    "type": "repo_skipped",
                    "repo_id": entry.id,
                    "reason": "disabled",
                })
                continue
            batch.append_event({
                "type": "repo_start",
                "repo_id": entry.id,
                "message": f"Starting run-cycle for {entry.id}",
            })
            try:
                sub_body = AgentJobStartBody(
                    kind="run_cycle",
                    dry_run=batch.dry_run,
                    skip_discover=batch.skip_discover,
                )
                job = start_agent_job(entry.id, sub_body)
                if job._thread:
                    job._thread.join()
                # Forward all sub-job events tagged with repo_id
                for ev in job.snapshot_events():
                    batch.append_event({**ev, "repo_id": entry.id})
                if job.status == "completed":
                    batch.completed += 1
                    batch.append_event({
                        "type": "repo_done",
                        "repo_id": entry.id,
                        "status": "completed",
                    })
                else:
                    batch.failed += 1
                    batch.append_event({
                        "type": "repo_done",
                        "repo_id": entry.id,
                        "status": "failed",
                        "error": job.error,
                    })
            except (RuntimeError, ValueError) as exc:
                batch.skipped += 1
                batch.append_event({
                    "type": "repo_skipped",
                    "repo_id": entry.id,
                    "reason": str(exc),
                })

        batch.append_event({
            "type": "summary",
            "message": "Batch cycle finished.",
            "data": {
                "total": batch.total,
                "completed": batch.completed,
                "failed": batch.failed,
                "skipped": batch.skipped,
            },
        })
        batch.append_event({"type": "done"})
        batch.status = "failed" if batch.failed > 0 and batch.completed == 0 else "completed"

    t = threading.Thread(target=_run, name=f"batch-{batch.id}", daemon=True)
    batch._thread = t
    with _registry_lock:
        _batch_jobs[batch.id] = batch
    t.start()
    return batch


def get_batch_cycle_job(batch_id: str) -> "BatchCycleJob | None":
    with _registry_lock:
        return _batch_jobs.get(batch_id)
```

---

## Step 3 — New route file (`api/routes/registry_batch.py`)

Create `src/legacy_modernizer/api/routes/registry_batch.py`:

```python
"""HTTP routes: registry-wide batch run-cycle."""

from __future__ import annotations

import json
import time
from collections.abc import Generator
from typing import Any

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRouter

from legacy_modernizer.schemas.agent import BatchCycleStartBody, BatchCycleStatusResponse
from legacy_modernizer.services.agent_jobs import get_batch_cycle_job, start_batch_cycle_job

router = APIRouter()

_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.post("/run-cycle")
def start_batch_run_cycle(body: BatchCycleStartBody) -> dict[str, Any]:
    try:
        batch = start_batch_cycle_job(body)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "id": batch.id,
        "status": batch.status,
        "stream_url": f"/api/registry/batch-jobs/{batch.id}/stream",
        "poll_url": f"/api/registry/batch-jobs/{batch.id}",
    }


@router.get("/batch-jobs/{batch_id}")
def get_batch_status(batch_id: str) -> BatchCycleStatusResponse:
    batch = get_batch_cycle_job(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch job not found")
    return BatchCycleStatusResponse(
        id=batch.id,
        status=batch.status,
        total=batch.total,
        completed=batch.completed,
        failed=batch.failed,
        skipped=batch.skipped,
        created_at=batch.created_at,
        stream_url=f"/api/registry/batch-jobs/{batch.id}/stream",
    )


@router.get("/batch-jobs/{batch_id}/stream")
def stream_batch_job(batch_id: str) -> StreamingResponse:
    batch = get_batch_cycle_job(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch job not found")

    def _generate() -> Generator[str, None, None]:
        cursor = 0
        while True:
            events, new_cursor, status = batch.read_events_after(cursor)
            for ev in events:
                yield f"data: {json.dumps(ev, default=str)}\n\n"
            cursor = new_cursor
            if status != "running" and new_cursor == cursor:
                break
            time.sleep(0.25)

    return StreamingResponse(_generate(), media_type="text/event-stream", headers=_SSE_HEADERS)
```

---

## Step 4 — Register router (`api/router.py`)

```python
# Add import
from legacy_modernizer.api.routes import registry_batch

# Add inside api_router setup
api_router.include_router(registry_batch.router, prefix="/registry")
```

---

## Step 5 — Tests (`tests/test_registry_batch_jobs.py`)

Key test cases (with Bedrock and `start_agent_job` mocked):

1. `test_batch_start_returns_job_id` — POST body with valid registry path returns `id` and `stream_url`
2. `test_batch_skips_disabled_entries` — registry with `enabled: false` entries emits `repo_skipped`
3. `test_batch_continues_after_repo_failure` — mocked `start_agent_job` raises `RuntimeError` for one
   repo; batch `skipped` increments, remaining repos still processed
4. `test_batch_status_poll` — `GET /batch-jobs/{id}` reflects counters after completion
5. `test_batch_invalid_registry_path` — non-existent path returns HTTP 400

---

## Implementation Order Summary

1. `schemas/agent.py` — `BatchCycleStartBody`, `BatchCycleStatusResponse`
2. `services/agent_jobs.py` — `BatchCycleJob`, `start_batch_cycle_job`, `get_batch_cycle_job`
3. `api/routes/registry_batch.py` — new route file
4. `api/router.py` — include new router
5. `tests/test_registry_batch_jobs.py` — test suite

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/schemas/agent.py` | Modify |
| `src/legacy_modernizer/services/agent_jobs.py` | Modify |
| `src/legacy_modernizer/api/routes/registry_batch.py` | New |
| `src/legacy_modernizer/api/router.py` | Modify |
| `tests/test_registry_batch_jobs.py` | New |

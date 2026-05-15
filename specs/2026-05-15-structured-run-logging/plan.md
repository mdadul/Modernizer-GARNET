# Structured Run Logging — Implementation Plan

**Reference:** `specs/2026-05-15-structured-run-logging/requirements.md`

---

## Step 1 — Extend the `NodeRunLog` model (`backlog/models.py`)

Add `NodeRunLog` to the existing models file below `WorkerRunRecord`.
Also add a `type` literal to `WorkerRunRecord` to allow discriminated reads.

**Before (`WorkerRunRecord`):**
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
```

**After:**
```python
class WorkerRunRecord(BaseModel):
    type: Literal["worker_run"] = "worker_run"
    run_id: str
    task_id: str
    started_at: str
    outcome: str
    pr_url: str | None = None
    log_ref: str | None = None
    failure_stage: str | None = None
    detail: str | None = None


class NodeRunLog(BaseModel):
    type: Literal["node_run"] = "node_run"
    run_id: str
    task_id: str
    node: str
    started_at: str   # ISO-8601 UTC
    finished_at: str  # ISO-8601 UTC
    tokens_in: int = 0
    tokens_out: int = 0
    error: str | None = None
```

---

## Step 2 — Update `JsonBacklogStore` (`backlog/json_store.py`)

### 2a. Generalise `append_run` to accept either record type

```python
from legacy_modernizer.backlog.models import BacklogEnvelope, BacklogTask, NodeRunLog, WorkerRunRecord

RunRecord = WorkerRunRecord | NodeRunLog

def append_run(self, record: RunRecord) -> None:
    if self.runs_path is None:
        return
    self.runs_path.parent.mkdir(parents=True, exist_ok=True)
    line = record.model_dump_json() + "\n"
    with self.runs_path.open("a", encoding="utf-8") as f:
        f.write(line)
```

### 2b. Add `read_node_runs(run_id)` reader

```python
def read_node_runs(self, run_id: str) -> list[NodeRunLog]:
    if self.runs_path is None or not self.runs_path.exists():
        return []
    records: list[NodeRunLog] = []
    for line in self.runs_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if obj.get("type") == "node_run" and obj.get("run_id") == run_id:
                records.append(NodeRunLog.model_validate(obj))
        except Exception:  # noqa: BLE001
            continue
    return records
```

---

## Step 3 — Add `_timed_node` wrapper in `graphs/worker.py`

```python
import contextlib
from datetime import UTC, datetime
from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import NodeRunLog

@contextlib.contextmanager
def _timed_node(store: JsonBacklogStore, run_id: str, task_id: str, node_name: str):
    started = datetime.now(UTC).isoformat()
    tokens_in = tokens_out = 0
    error_str: str | None = None
    try:
        yield
    except Exception as exc:
        error_str = str(exc)
        raise
    finally:
        finished = datetime.now(UTC).isoformat()
        store.append_run(NodeRunLog(
            run_id=run_id,
            task_id=task_id,
            node=node_name,
            started_at=started,
            finished_at=finished,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            error=error_str,
        ))
```

Wrap each public node call in `build_worker_graph` with the context manager.
The `run_id` is already generated at the top of `run_worker`; pass it through
state as `state["run_id"]`.

Token counts: after each `invoke_llm_json_with_middleware` call the response dict
may carry `usage` metadata. Extract with:
```python
usage = result.get("_usage", {})
tokens_in = usage.get("input_tokens", 0)
tokens_out = usage.get("output_tokens", 0)
```
Return `_usage` from each subagent alongside their normal payload (additive change
to the returned `dict`).

Nodes to wrap: `_pick_task`, `_impact_gate`, `_supervisor_node`,
`_engineer_node`, `_code_review_node`, `_apply_and_pr`, `_validate_node`,
`_validation_policy_node`, `_notify_slack_node`, `_finalize`.

---

## Step 4 — New API route (`api/routes/jobs.py`)

Add to the existing `jobs.py` router:

```python
from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import NodeRunLog
from legacy_modernizer.services.agent_jobs import get_agent_job

@router.get("/jobs/{job_id}/runs", response_model=list[NodeRunLog])
def get_job_runs(job_id: str) -> list[NodeRunLog]:
    job = get_agent_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    # Resolve runs path from job's repo profile
    store = _store_for_job(job)   # helper that builds JsonBacklogStore
    run_id = job.summary.get("run_id") if job.summary else None
    if not run_id:
        return []
    return store.read_node_runs(run_id)
```

---

## Step 5 — Frontend (`web/src/`)

### 5a. `web/src/api/schemas.ts`
```typescript
export interface NodeRunLog {
  type: "node_run";
  run_id: string;
  task_id: string;
  node: string;
  started_at: string;
  finished_at: string;
  tokens_in: number;
  tokens_out: number;
  error: string | null;
}
```

### 5b. `web/src/api/client.ts`
```typescript
export async function fetchJobRuns(jobId: string): Promise<NodeRunLog[]> {
  const res = await fetch(`/api/jobs/${jobId}/runs`);
  if (!res.ok) return [];
  return res.json();
}
```

### 5c. `web/src/features/board/BoardTab.tsx`
Add a "Last Run" `<TableHead>` column. On row expand, call `fetchJobRuns` and
display a mini table: node | duration (ms) | tokens.

---

## Implementation Order Summary

1. `backlog/models.py` — add `NodeRunLog`, update `WorkerRunRecord`
2. `backlog/json_store.py` — generalise `append_run`, add `read_node_runs`
3. `graphs/worker.py` — add `_timed_node`, wrap nodes, thread `run_id` through state
4. `api/routes/jobs.py` — add `GET /jobs/{id}/runs`
5. `web/src/api/schemas.ts` + `client.ts` — types and fetch helper
6. `web/src/features/board/BoardTab.tsx` — "Last Run" column

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Modify |
| `src/legacy_modernizer/backlog/json_store.py` | Modify |
| `src/legacy_modernizer/graphs/worker.py` | Modify |
| `src/legacy_modernizer/api/routes/jobs.py` | Modify |
| `web/src/api/schemas.ts` | Modify |
| `web/src/api/client.ts` | Modify |
| `web/src/features/board/BoardTab.tsx` | Modify |

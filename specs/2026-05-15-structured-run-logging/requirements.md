# Structured Run Logging

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

The worker pipeline executes up to 10 LangGraph nodes per task, but there is no
per-node timing or token-usage record. `worker_runs.jsonl` (appended by
`JsonBacklogStore.append_run`) only stores a single `WorkerRunRecord` per task,
recording high-level outcome (`done`/`error`). Operators cannot answer:

- Which node is slowest for a given task type?
- How many tokens did the supervisor consume vs. the engineer?
- Did a run unexpectedly exceed the Bedrock token budget?

Without structured per-node telemetry, diagnosing latency regressions and cost
anomalies requires manual log scraping.

---

## Goal

Persist a structured `NodeRunLog` record (node name, wall-clock start/end, input
and output token counts) for every worker graph node execution. Expose these
records via a new `/api/jobs/{id}/runs` endpoint and surface aggregated timing in
the Board tab of the React frontend.

---

## Scope

### In scope

- `NodeRunLog` Pydantic model with fields: `run_id`, `task_id`, `node`,
  `started_at` (ISO-8601 UTC), `finished_at` (ISO-8601 UTC),
  `tokens_in: int`, `tokens_out: int`, `error: str | None`
- Appending `NodeRunLog` records to `worker_runs.jsonl` alongside the existing
  `WorkerRunRecord` entries (same file, different `"type"` discriminator field)
- New FastAPI route `GET /api/jobs/{id}/runs` that reads and returns records for a
  specific job
- Board tab UI column showing total wall-clock time and total tokens for the last
  run of each task

### Out of scope

- Discovery pipeline node logging (separate feature)
- Token counting for tools (tool-call token attribution is complex; track LLM
  invocations only)
- Persistent storage beyond `worker_runs.jsonl` (no database)
- Per-node streaming progress events

---

## Architecture Overview

### NodeRunLog record format

```json
{
  "type": "node_run",
  "run_id": "abc123",
  "task_id": "task-456",
  "node": "_supervisor_node",
  "started_at": "2026-05-15T10:00:00.000Z",
  "finished_at": "2026-05-15T10:00:08.412Z",
  "tokens_in": 4210,
  "tokens_out": 512,
  "error": null
}
```

The `type` discriminator allows `append_run` to stay generic and a future reader
to distinguish `WorkerRunRecord` (`"type": "worker_run"`) from `NodeRunLog`
(`"type": "node_run"`).

### Timing wrapper

A context-manager `_timed_node(store, run_id, task_id, node_name)` wraps each
node call in `worker.py`. It records `started_at` before delegation and
`finished_at` + token counts after. Token counts come from the
`usage_metadata` dict returned by `ChatBedrockConverse` response objects (fields
`input_tokens` and `output_tokens`) already threaded through the state.

### New API endpoint

`GET /api/jobs/{id}/runs` reads `worker_runs.jsonl` for the repo associated with
the job (looked up via `agent_jobs._jobs`) and returns all `node_run` records for
the matching `run_id`.

### Frontend integration

`web/src/features/board/BoardTab.tsx` gains a "Last Run" column showing total
duration (seconds) and total output tokens. Data is fetched from
`/api/jobs/{id}/runs` when a job transitions to `completed`.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `NodeRunLog` model with `type` discriminator |
| `src/legacy_modernizer/backlog/json_store.py` | `append_run` accepts `NodeRunLog`; add `read_node_runs(run_id)` |
| `src/legacy_modernizer/graphs/worker.py` | Wrap each `_*_node` with `_timed_node` context manager |
| `src/legacy_modernizer/api/routes/jobs.py` | Add `GET /jobs/{id}/runs` route |
| `src/legacy_modernizer/schemas/agent.py` | Add `NodeRunLogResponse` schema |
| `web/src/api/client.ts` | Add `fetchJobRuns(jobId)` helper |
| `web/src/api/schemas.ts` | Add `NodeRunLog` TypeScript type |
| `web/src/features/board/BoardTab.tsx` | Add "Last Run" column |

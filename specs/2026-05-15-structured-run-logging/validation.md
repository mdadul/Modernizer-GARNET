# Structured Run Logging — Validation

**Reference:**
- `specs/2026-05-15-structured-run-logging/requirements.md`
- `specs/2026-05-15-structured-run-logging/plan.md`

---

## Unit Tests

| Test name | File | Setup | Expected |
|---|---|---|---|
| `test_node_run_log_model_defaults` | `tests/test_structured_run_logging.py` | Construct `NodeRunLog(run_id="r1", task_id="t1", node="_pick_task", started_at="...", finished_at="...")` | `type == "node_run"`, `tokens_in == 0`, `error is None` |
| `test_worker_run_record_type_discriminator` | `tests/test_structured_run_logging.py` | Construct `WorkerRunRecord(run_id="r", task_id="t", started_at="...", outcome="done")` | `type == "worker_run"` |
| `test_append_run_writes_node_run_log` | `tests/test_structured_run_logging.py` | `tmp_path`, create `JsonBacklogStore`, call `append_run(NodeRunLog(...))` | `runs_path` file contains a line with `"type": "node_run"` |
| `test_read_node_runs_filters_by_run_id` | `tests/test_structured_run_logging.py` | Write 3 `NodeRunLog` lines to a JSONL file — 2 with `run_id="r1"`, 1 with `run_id="r2"` | `read_node_runs("r1")` returns exactly 2 records |
| `test_read_node_runs_skips_worker_run_lines` | `tests/test_structured_run_logging.py` | Mix `WorkerRunRecord` and `NodeRunLog` lines in same JSONL | `read_node_runs("r1")` returns only `NodeRunLog` entries |
| `test_read_node_runs_empty_when_no_file` | `tests/test_structured_run_logging.py` | `runs_path` does not exist | Returns `[]` without raising |
| `test_timed_node_records_on_success` | `tests/test_structured_run_logging.py` | Call `_timed_node` with a mock store, no exception raised inside the block | `store.append_run` called once with `error=None` |
| `test_timed_node_records_on_exception` | `tests/test_structured_run_logging.py` | Call `_timed_node`, raise `RuntimeError("boom")` inside | `store.append_run` called with `error="boom"`, exception re-raised |

---

## Integration Tests

| Test name | File | Setup | Expected |
|---|---|---|---|
| `test_get_job_runs_404_unknown_job` | `tests/test_dashboard_api.py` | `GET /api/jobs/unknown/runs` | HTTP 404 |
| `test_get_job_runs_returns_empty_before_run` | `tests/test_dashboard_api.py` | Create job via `start_agent_job`, `GET /api/jobs/{id}/runs` before worker completes | HTTP 200, body `[]` |
| `test_get_job_runs_returns_logs_after_dry_run` | `tests/test_dashboard_api.py` | Run dry-run worker job; `GET /api/jobs/{id}/runs` | HTTP 200, list of `NodeRunLog` dicts, each with `"type": "node_run"` |

---

## Manual Acceptance Tests

**AT-01 — Worker job produces run logs**

1. Configure a repo with at least one queued task.
2. Start a worker job via the API (`POST /api/repos/{id}/agent/start`).
3. After the job completes, `GET /api/jobs/{id}/runs`.
4. Verify the response contains one `node_run` record per executed node
   (e.g., `_pick_task`, `_supervisor_node`, `_finalize`).
5. Verify each record has non-empty `started_at`, `finished_at`, and
   `tokens_in >= 0`.

**AT-02 — Logs persisted to `worker_runs.jsonl`**

1. Open `worker_runs.jsonl` after step AT-01.
2. Verify the file contains both `"type": "worker_run"` lines (existing) and
   `"type": "node_run"` lines (new), one per node execution.
3. Verify no existing `worker_run` records are corrupted.

**AT-03 — Board tab "Last Run" column**

1. Open the dashboard board view for the repo.
2. For a task that has been worked, verify a "Last Run" column shows total
   elapsed seconds and total output tokens.
3. For a task that has never been worked, verify the column shows "—".

**AT-04 — Dry-run produces no actual Bedrock calls but still logs timing**

1. Start a dry-run worker job.
2. Verify `worker_runs.jsonl` contains `node_run` records with `tokens_in == 0`
   and `tokens_out == 0` (no real Bedrock calls) but valid `started_at` /
   `finished_at`.

---

## Regression Checks

- Existing `WorkerRunRecord` entries in `worker_runs.jsonl` from before this
  change must remain parseable (`test_recovery.py` should pass unchanged).
- `JsonBacklogStore.append_run` accepting the old `WorkerRunRecord` type must not
  break existing call sites in `_finalize` and `_finalize_no_pr`.
- All 18 existing pytest tests continue to pass (`make test-python`).

---

## Definition of Done

- [ ] `NodeRunLog` model present in `backlog/models.py` with correct defaults
- [ ] `JsonBacklogStore.append_run` accepts both `WorkerRunRecord` and `NodeRunLog`
- [ ] `read_node_runs(run_id)` returns only matching `node_run` records
- [ ] Every worker node wrapped with `_timed_node`
- [ ] `GET /api/jobs/{id}/runs` returns HTTP 200 with list of `NodeRunLog`
- [ ] Board tab "Last Run" column renders duration and tokens
- [ ] All 8 new unit tests pass
- [ ] All 3 new integration tests pass
- [ ] All existing tests pass (no regression)
- [ ] `ruff check src tests` passes (line length 100, rules E/F/I/UP)

---

## Production Readiness Checklist

- [ ] `worker_runs.jsonl` append is file-locked or atomic (parent dir created via
  `mkdir parents=True`)
- [ ] `read_node_runs` handles malformed JSON lines gracefully (skip, do not raise)
- [ ] `GET /api/jobs/{id}/runs` does not read unbounded files — add a max-line
  guard (e.g., last 10 000 lines)
- [ ] Board tab fetch is triggered only once per job completion, not on every poll
- [ ] `NodeRunLog` is excluded from `BacklogEnvelope` serialisation (it is
  JSONL-only, never in `backlog.json`)

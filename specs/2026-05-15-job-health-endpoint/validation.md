# Job Health Endpoint — Validation

**Reference:**
- `specs/2026-05-15-job-health-endpoint/requirements.md`
- `specs/2026-05-15-job-health-endpoint/plan.md`

---

## Unit Tests

| Test name | File | Setup | Expected |
|---|---|---|---|
| `test_get_stuck_jobs_empty_when_no_jobs` | `tests/test_job_health_endpoint.py` | `_jobs` dict is empty | Returns `[]` |
| `test_get_stuck_jobs_excludes_completed` | `tests/test_job_health_endpoint.py` | Add a job with `status="completed"` and `created_at = time.time() - 3600` | Returns `[]` |
| `test_get_stuck_jobs_excludes_fresh_running` | `tests/test_job_health_endpoint.py` | Add a job with `status="running"` and `created_at = time.time() - 60` | Returns `[]` (below 30-minute threshold) |
| `test_get_stuck_jobs_detects_old_running` | `tests/test_job_health_endpoint.py` | Add a job with `status="running"` and `created_at = time.time() - 3600` | Returns list with 1 entry containing `job_id`, `repo_id`, `kind`, `running_for_minutes >= 60.0` |
| `test_get_stuck_jobs_custom_threshold` | `tests/test_job_health_endpoint.py` | Job running for 10 minutes; call `get_stuck_jobs(threshold_minutes=5)` | Job appears in results |
| `test_get_stuck_jobs_respects_default_threshold` | `tests/test_job_health_endpoint.py` | Monkeypatch `settings.modernizer_stuck_job_threshold_minutes = 60`; job running for 30 minutes | Returns `[]` |
| `test_health_ok_true_no_stuck_jobs` | `tests/test_job_health_endpoint.py` | Mock `get_stuck_jobs` to return `[]` | `GET /api/health` returns `{"ok": True, "stuck_jobs": []}` |
| `test_health_ok_false_with_stuck_job` | `tests/test_job_health_endpoint.py` | Mock `get_stuck_jobs` to return one entry | `GET /api/health` returns `{"ok": False, "stuck_jobs": [...]}` |
| `test_health_stuck_jobs_error_does_not_break` | `tests/test_job_health_endpoint.py` | Mock `get_stuck_jobs` to raise `RuntimeError` | `GET /api/health` still returns HTTP 200 with `"stuck_jobs": []` |

---

## Integration Tests

| Test name | File | Setup | Expected |
|---|---|---|---|
| `test_health_endpoint_structure` | `tests/test_web_server.py` | `GET /api/health` with no running jobs | HTTP 200; body contains `ok`, `workspace_root`, `stuck_jobs` keys |
| `test_health_stuck_jobs_key_always_present` | `tests/test_web_server.py` | Fresh test client with no jobs | `"stuck_jobs"` key is present and is a list |

---

## Manual Acceptance Tests

**AT-01 — Health endpoint reports no stuck jobs on startup**

1. Start the server with `make dev`.
2. `curl http://127.0.0.1:8765/api/health | jq .`
3. Verify `"ok": true` and `"stuck_jobs": []`.

**AT-02 — Stuck job detected after threshold**

1. Monkey-patch `MODERNIZER_STUCK_JOB_THRESHOLD_MINUTES=0` in `.env` and restart.
2. Trigger a worker job via the API.
3. `curl http://127.0.0.1:8765/api/health | jq .`
4. While the job is running, verify `"ok": false` and `stuck_jobs` contains
   the running job's `job_id`, `repo_id`, `kind`, and `running_for_minutes`.
5. After job completes, verify `"stuck_jobs"` is empty again.

**AT-03 — Threshold configurable via `.env`**

1. Set `MODERNIZER_STUCK_JOB_THRESHOLD_MINUTES=120` in `.env` and restart.
2. Start a job. Wait 5 minutes.
3. Verify `"stuck_jobs": []` (job has not exceeded 120-minute threshold).

---

## Regression Checks

- `test_web_server.py` `GET /api/health` tests must still pass (no removed keys).
- Adding `stuck_jobs` must not break any consumer that reads the health response
  (additive change only).
- The `ok` field must remain `True` on a clean server with no running jobs.
- All 18 existing pytest tests pass (`make test-python`).

---

## Definition of Done

- [ ] `modernizer_stuck_job_threshold_minutes` present in `Settings` with default 30
- [ ] `get_stuck_jobs()` function in `services/agent_jobs.py`, uses `_registry_lock`
- [ ] `/api/health` includes `stuck_jobs` list in all responses
- [ ] `/api/health` sets `ok: False` when `stuck_jobs` is non-empty
- [ ] All 9 new unit tests pass
- [ ] Both integration tests pass
- [ ] All existing tests pass (no regression)
- [ ] `ruff check src tests` passes

---

## Production Readiness Checklist

- [ ] `get_stuck_jobs` never raises unhandled exceptions (wrapped in health handler)
- [ ] `_registry_lock` acquisition in `get_stuck_jobs` is non-blocking and brief
- [ ] Threshold default (30 min) is documented in `.env.example` as a comment
- [ ] Health endpoint latency remains under 50 ms (no file I/O, no network calls)

# Registry Batch Jobs — Validation

**Reference:** `specs/2026-05-15-registry-batch-jobs/requirements.md`
**Plan:** `specs/2026-05-15-registry-batch-jobs/plan.md`

---

## Unit Tests

| ID | Test | File | Assertion |
|---|---|---|---|
| UT-01 | `test_batch_start_returns_job_id` | `tests/test_registry_batch_jobs.py` | POST returns `id`, `stream_url`, `poll_url` with HTTP 200 |
| UT-02 | `test_batch_skips_disabled_entries` | `tests/test_registry_batch_jobs.py` | Registry with 2 entries (1 disabled) → `batch.skipped == 1`, `batch.total == 1` |
| UT-03 | `test_batch_continues_after_repo_failure` | `tests/test_registry_batch_jobs.py` | `start_agent_job` raises `RuntimeError` for repo-1; repo-2 still processed; `batch.skipped == 1`, `batch.completed == 1` |
| UT-04 | `test_batch_status_poll` | `tests/test_registry_batch_jobs.py` | After `_thread.join()`, `GET /batch-jobs/{id}` returns `status: "completed"` and correct counters |
| UT-05 | `test_batch_invalid_registry_path` | `tests/test_registry_batch_jobs.py` | Non-existent registry path returns HTTP 400 |
| UT-06 | `test_batch_unreadable_registry_yaml` | `tests/test_registry_batch_jobs.py` | Malformed YAML emits `type: error` event and sets `batch.status == "failed"` |
| UT-07 | `test_batch_dry_run_propagated` | `tests/test_registry_batch_jobs.py` | `dry_run=True` in body is forwarded to every `AgentJobStartBody` passed to `start_agent_job` |
| UT-08 | `test_repo_events_tagged_with_repo_id` | `tests/test_registry_batch_jobs.py` | Every event forwarded from sub-job contains `"repo_id"` key matching the entry id |
| UT-09 | `test_batch_cycle_job_dataclass_defaults` | `tests/test_registry_batch_jobs.py` | `BatchCycleJob` initialises with `status="running"`, zero counters |
| UT-10 | `test_get_batch_cycle_job_returns_none_for_unknown` | `tests/test_registry_batch_jobs.py` | `get_batch_cycle_job("nonexistent")` returns `None` |

---

## Integration Tests

| ID | Test | Description |
|---|---|---|
| IT-01 | `test_full_batch_two_repos_mock_bedrock` | Create a temp registry YAML with two repos backed by stub profiles; start batch; join thread; assert both repos reach `completed` status without real Bedrock calls |
| IT-02 | `test_sse_stream_closes_on_completion` | Open SSE stream generator; drain all events; verify last event is `type: done` and generator terminates |
| IT-03 | `test_batch_already_running_repo_skipped` | Manually add repo-id to `_running_repo_ids`; start batch that includes that repo; verify it is skipped with `reason` containing "already running" |

---

## Manual Acceptance Tests

### AT-01 — Happy path: all repos succeed

1. Register two repos in the repo store and ensure both have valid profile YAML paths.
2. Create a `registry.yaml` referencing both repo ids.
3. `POST /api/registry/run-cycle` with `dry_run: true, registry_path: "/path/registry.yaml"`.
4. Open the SSE stream URL from the response.
5. Verify events arrive tagged with each `repo_id`.
6. Verify final `summary` event contains `total: 2, completed: 2, failed: 0, skipped: 0`.
7. Verify `GET /api/registry/batch-jobs/{id}` returns `status: "completed"`.

### AT-02 — One disabled repo

1. Set `enabled: false` for one entry in the registry YAML.
2. Start batch cycle.
3. Verify `repo_skipped` event with `reason: "disabled"` appears in stream.
4. Verify `skipped: 1` in final summary.

### AT-03 — Quota exceeded mid-batch

1. Exhaust the discover quota for repo-1 via `orchestration.record_job_quota_usage`.
2. Start batch cycle including repo-1 and repo-2.
3. Verify repo-1 emits `repo_skipped` with quota-exceeded reason.
4. Verify repo-2 still completes successfully.

### AT-04 — Concurrent batch prevention

1. Start a batch cycle (do not await completion).
2. Immediately start a second batch with the same registry.
3. Verify the second batch does not interleave events with the first (each repo slot
   is held sequentially via `_job_slot`).

### AT-05 — Invalid registry path

1. `POST /api/registry/run-cycle` with a path that does not exist.
2. Verify HTTP 400 is returned with a descriptive error message.

---

## Definition of Done

- [ ] All 10 unit tests pass (`make test-python`)
- [ ] All 3 integration tests pass
- [ ] `ruff check` reports zero violations (`make lint-python`)
- [ ] `POST /api/registry/run-cycle` route appears in FastAPI `/docs`
- [ ] `BatchCycleJob` forwards all sub-job SSE events with `repo_id` tag
- [ ] Disabled registry entries are skipped without aborting the batch
- [ ] Individual repo failures increment `failed` counter and do not abort remaining repos
- [ ] `GET /api/registry/batch-jobs/{id}` returns correct counters after completion

---

## Production Readiness Checklist

- [ ] `resolve_allowed_path` is called on `registry_path` before file I/O
- [ ] `BatchCycleJob` buffer uses `deque(maxlen=_MAX_BUFFER)` to bound memory
- [ ] Background thread is daemon (`daemon=True`) so it does not block server shutdown
- [ ] No live AWS credentials required for unit/integration tests (Bedrock mocked)
- [ ] Error events include enough context to identify the failing repo by `repo_id`
- [ ] `_batch_jobs` dict is bounded (pruning strategy documented or implemented
      mirroring `_prune_jobs_unlocked`)
- [ ] SSE stream generator handles `status != "running"` cleanly and terminates
      without busy-looping (sleep interval 0.25 s documented in plan)
- [ ] New route is covered by existing auth middleware (if auth is later added to
      the API layer)

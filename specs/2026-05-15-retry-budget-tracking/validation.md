# Retry Budget Tracking — Validation

**Reference:**
- `specs/2026-05-15-retry-budget-tracking/requirements.md`
- `specs/2026-05-15-retry-budget-tracking/plan.md`

---

## Unit Tests

| Test name | File | Setup | Expected |
|---|---|---|---|
| `test_backlog_task_retry_defaults` | `tests/test_retry_budget_tracking.py` | Construct `BacklogTask(task_id="t1", ...)` with no retry fields | `retry_count == 0`, `retry_exhausted == False` |
| `test_backlog_task_parses_missing_retry_fields` | `tests/test_retry_budget_tracking.py` | `BacklogTask.model_validate({"task_id": "t1", "status": "queued"})` | Parses without error; `retry_count == 0` |
| `test_increment_retry_increments_count` | `tests/test_retry_budget_tracking.py` | `JsonBacklogStore` with 1 task; call `increment_retry(task_id, max_retries=5)` | Returns task with `retry_count == 1`, `retry_exhausted == False` |
| `test_increment_retry_sets_exhausted_at_limit` | `tests/test_retry_budget_tracking.py` | Task with `retry_count=4`; call `increment_retry(task_id, max_retries=5)` | `retry_count == 5`, `retry_exhausted == True` |
| `test_increment_retry_noop_on_unknown_task` | `tests/test_retry_budget_tracking.py` | Call `increment_retry("unknown", 5)` on empty backlog | Returns `None`, no file written |
| `test_increment_retry_persists_to_disk` | `tests/test_retry_budget_tracking.py` | Call `increment_retry`; reload store | Reloaded task has updated `retry_count` |
| `test_pick_task_skips_exhausted` | `tests/test_retry_budget_tracking.py` | Backlog with 2 queued tasks — one `retry_exhausted=True`, one `retry_exhausted=False` | `_pick_task` via graph invocation picks only the non-exhausted task |
| `test_pick_task_picks_when_none_exhausted` | `tests/test_retry_budget_tracking.py` | Backlog with 2 queued tasks, both `retry_exhausted=False` | `_pick_task` picks the lower-priority task first |
| `test_max_task_retries_profile_default` | `tests/test_retry_budget_tracking.py` | Load a minimal `RepoProfile` with no `max_task_retries` in YAML | `profile.policies.max_task_retries == 5` |

---

## Integration Tests

| Test name | File | Setup | Expected |
|---|---|---|---|
| `test_worker_dry_run_increments_retry_on_error` | `tests/test_retry_budget_tracking.py` | Stub LLM to raise; run dry-run worker on a queued task | After run, task `retry_count == 1` in persisted backlog |
| `test_worker_exhausted_task_not_picked` | `tests/test_retry_budget_tracking.py` | Backlog with 1 task `retry_exhausted=True`; run worker | Worker returns `stop=True` (no task picked), `retry_count` unchanged |

---

## Manual Acceptance Tests

**AT-01 — Retry count increments on repeated failure**

1. Add a task to the backlog manually (set `status: "queued"`).
2. Configure the LLM to fail (e.g., invalid AWS credentials with `dry_run=False`).
3. Run the worker 3 times via the API.
4. Open `backlog.json` and verify `retry_count == 3`, `retry_exhausted == False`
   (assuming `max_task_retries` >= 4).

**AT-02 — Task marked exhausted at budget limit**

1. Set `max_task_retries: 3` in the repo profile YAML.
2. Force 3 worker failures on the same task (e.g., bad credentials).
3. Verify `retry_exhausted: true` in `backlog.json` after the third failure.
4. Run the worker a fourth time; verify the task is skipped and `retry_count`
   remains 3.

**AT-03 — Board UI shows retry badge**

1. Open the Board tab in the dashboard.
2. For a task with `retry_count > 0`, verify an orange `↺ N` badge is visible.
3. For a task with `retry_exhausted=True`, verify a red "Exhausted" badge.
4. For a task with `retry_count == 0`, verify no badge is shown.

**AT-04 — Task detail sheet shows retry information**

1. Click a task with `retry_count=2` in the Board tab.
2. In the `TaskDetailSheet`, verify "Retries: 2" is shown.
3. For an exhausted task, verify the "Exhausted" destructive badge is present.

---

## Regression Checks

- Existing `backlog.json` files without `retry_count`/`retry_exhausted` parse
  correctly via `BacklogTask.model_validate` (default values apply).
- `test_scanner_and_backlog.py` must pass unchanged.
- `test_recovery.py` must pass unchanged.
- The `_pick_task` filter change must not break the `stop=True` path when there
  are no queued tasks at all.
- All 18 existing pytest tests pass (`make test-python`).

---

## Definition of Done

- [ ] `BacklogTask` has `retry_count: int = 0` and `retry_exhausted: bool = False`
- [ ] `PoliciesConfig` has `max_task_retries: int = 5`
- [ ] `JsonBacklogStore.increment_retry` atomically updates and saves
- [ ] `_pick_task` filters tasks where `retry_exhausted=True`
- [ ] Both `_finalize` and `_finalize_no_pr` call `increment_retry` on error
- [ ] Board UI shows retry badge
- [ ] `TaskDetailSheet` shows retry count and exhausted label
- [ ] All 9 unit tests pass
- [ ] Both integration tests pass
- [ ] All existing tests pass
- [ ] `ruff check src tests` passes

---

## Production Readiness Checklist

- [ ] `increment_retry` is idempotent if called twice for the same task in the
  same run (does not over-increment) — the worker pipeline calls it at most once
  per node execution
- [ ] `retry_exhausted` tasks are never picked but remain in `backlog.json` for
  audit purposes (not deleted)
- [ ] `max_task_retries` is documented in `data/profiles/example-php.yaml` under
  `policies:`
- [ ] Board badge colour meets WCAG AA contrast ratio (orange/red on white)

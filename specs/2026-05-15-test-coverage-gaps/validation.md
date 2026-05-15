# Test Coverage Gaps — Validation

**Reference:**
- `specs/2026-05-15-test-coverage-gaps/requirements.md`
- `specs/2026-05-15-test-coverage-gaps/plan.md`

---

## Unit Tests Added

### Worker node tests (`tests/test_worker_nodes.py`)

| Test name | Node / router tested | Setup | Expected |
|---|---|---|---|
| `test_pick_task_selects_lowest_priority_number` | `_pick_task` | Two queued tasks with priorities 50 and 10 | Picks task with priority 10 |
| `test_pick_task_returns_stop_when_no_queued` | `_pick_task` | Empty backlog | `state["stop"] is True`, `state["task"] is None` |
| `test_pick_task_skips_done_tasks` | `_pick_task` | One `done` task, no `queued` tasks | `stop=True` |
| `test_pick_task_skips_in_progress_tasks` | `_pick_task` | One `in_progress` task | `stop=True` |
| `test_route_after_pick_stop_true` | `_route_after_pick` | `state["stop"] = True` | Returns the end-routing string |
| `test_route_after_pick_stop_false` | `_route_after_pick` | `state["stop"] = False`, task present | Returns the impact-gate node name |
| `test_impact_gate_passes_high_score` | `_impact_gate` | `impact_for_task` stubbed to return `score=90` | `gate_result == "pass"` |
| `test_impact_gate_blocks_low_score` | `_impact_gate` | `impact_for_task` stubbed to return `score=5` | `gate_result == "block"` |
| `test_route_after_gate_pass` | `_route_after_gate` | `gate_result="pass"` | Routes to supervisor or next node |
| `test_route_after_gate_block` | `_route_after_gate` | `gate_result="block"` | Routes to a finalize node |
| `test_route_after_supervisor_done` | `_route_after_supervisor` | `supervisor_outcome="done"` | Routes to code-review node |
| `test_route_after_supervisor_abort` | `_route_after_supervisor` | `supervisor_outcome="abort"` | Routes to a finalize node |
| `test_route_after_supervisor_error` | `_route_after_supervisor` | `supervisor_outcome="error"` | Routes to a finalize node |
| `test_route_after_code_review_approved` | `_route_after_code_review` | `code_review_result="approved"` | Routes to `apply_and_pr` node |
| `test_route_after_code_review_rejected` | `_route_after_code_review` | `code_review_result="rejected"` | Routes to a finalize node |
| `test_finalize_writes_done_status` | `_finalize` | State with `pr_url` set; task `in_progress` | Task in reloaded backlog has `status="done"` |
| `test_finalize_writes_error_status` | `_finalize` | State with `supervisor_outcome="error"` | Task has `status="error"`, `last_error` populated |

### Guardrails additions (`tests/test_guardrails.py`)

| Test name | Setup | Expected |
|---|---|---|
| `test_assert_write_blocks_env_variants[config/.ENV]` | `assert_write_path_allowed("config/.ENV", GuardrailsConfig())` | Raises `GuardrailError` |
| `test_assert_write_blocks_env_variants[secrets/.Key]` | Same pattern | Raises `GuardrailError` |
| `test_assert_write_blocks_env_variants[.env.production]` | Same pattern | Raises `GuardrailError` |
| `test_assert_write_allows_normal_paths[src/main.py]` | `assert_write_path_allowed("src/main.py", GuardrailsConfig())` | No exception |
| `test_assert_write_blocks_custom_substring` | `GuardrailsConfig(blocked_path_substrings=["credentials"])` | Raises `GuardrailError` for `config/credentials.json` |
| `test_redact_secrets_asia_key` | `"key=ASIA0123456789ABCDEF"` | `"[REDACTED]"` present in output |
| `test_redact_secrets_private_key_header` | `"-----BEGIN RSA PRIVATE KEY-----"` | `"[REDACTED]"` present |
| `test_redact_secrets_clean_text` | `"normal text without secrets"` | Output unchanged |
| `test_read_repo_file_bounded_rejects_escape` | `read_repo_file_bounded(tmp_path, "../etc/passwd", cfg)` | Raises exception |

### Recovery additions (`tests/test_recovery.py`)

| Test name | Setup | Expected |
|---|---|---|
| `test_append_run_creates_parent_dir` | `runs_path` in non-existent nested dir | File created; valid JSON line written |
| `test_fail_stuck_noop_when_no_in_progress_tasks` | Backlog has only `queued` task | Returns `[]`; no file modification |
| `test_recover_stale_future_claimed_at_not_recovered` | `claimed_at` is 1 hour in future | `n == 0`; task stays `in_progress` |
| `test_concurrent_save_produces_valid_json` | Two threads call `store.save` simultaneously via `threading.Barrier` | Final file is valid JSON with `"tasks"` key |

---

## Integration Tests

These are not new — the new unit tests replace the need for additional integration
tests. The existing `test_worker_dry_run_go_path` in `test_scanner_and_backlog.py`
serves as the integration smoke test for the worker pipeline end-to-end.

Confirm these existing tests still pass after the new tests are added:
- `test_scanner_and_backlog.py::test_worker_dry_run_go_path`
- `test_scanner_and_backlog.py::test_worker_dry_run_subagents_disabled_engineer_only`
- `test_recovery.py::test_fail_stuck_marks_in_progress_as_error`
- `test_recovery.py::test_recover_stale_requeues_old_claim`
- `test_recovery.py::test_recover_stale_keeps_recent_claim`

---

## Manual Acceptance Tests

**AT-01 — All tests pass with `make test-python`**

1. Run `make test-python`.
2. Verify exit code 0.
3. Verify pytest output shows all new tests collected and passing.

**AT-02 — No ruff violations**

1. Run `make lint-python`.
2. Verify zero errors. New test files follow the same import ordering and line
   length conventions as existing tests.

**AT-03 — Coverage report shows improvement**

1. Run `pytest tests/ --cov=src/legacy_modernizer --cov-report=term-missing`.
2. Verify coverage for `graphs/worker.py` increases (target: branch coverage of
   routing functions ≥ 80%).
3. Verify coverage for `services/guardrails.py` increases (target: ≥ 90%
   line coverage).
4. Verify coverage for `backlog/recovery.py` increases (target: ≥ 90%
   line coverage).

**AT-04 — New tests are deterministic**

1. Run `make test-python` 3 times consecutively.
2. Verify same pass/fail result each time (concurrent-save test must not flake).

---

## Regression Checks

- All 18 existing test files pass without modification.
- New tests in `test_worker_nodes.py` do not import modules in ways that trigger
  module-level side effects (e.g., loading profiles from disk at import time).
- Parametrised guardrails tests do not overlap with existing test cases.
- `test_concurrent_save_produces_valid_json` uses a `threading.Barrier` to
  force simultaneity; verify it does not time out on slow CI machines (default
  Barrier timeout: 10 seconds is sufficient).

---

## Definition of Done

- [ ] `tests/test_worker_nodes.py` created with 17 tests
- [ ] 9 new assertions added to `tests/test_guardrails.py`
- [ ] 4 new tests added to `tests/test_recovery.py`
- [ ] All new tests pass with `make test-python`
- [ ] `ruff check src tests` passes (no unused imports in new test files)
- [ ] Coverage for `graphs/worker.py` routing functions measurably increased
- [ ] Coverage for `backlog/recovery.py` reaches ≥ 90% line coverage
- [ ] No existing tests broken

---

## Production Readiness Checklist

- [ ] New tests are marked with appropriate pytest markers if they are slow
  (none should be, since all Bedrock calls are mocked)
- [ ] `test_concurrent_save_produces_valid_json` uses `threading.Barrier`
  with a finite timeout to avoid hanging CI
- [ ] Worker node tests use the `fixtures/profile_minimal.yaml` fixture
  (already used by other tests) to avoid duplicating profile setup code
- [ ] Test file imports are kept minimal — no importing of production modules
  that require optional dependencies (e.g., `langsmith`) unless guarded

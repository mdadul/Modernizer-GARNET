# Test Coverage Gaps

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

The current pytest suite (18 files) covers discovery integration, guardrails,
recovery, orchestration, and the dashboard API, but has significant gaps:

1. **Worker graph nodes** — `_pick_task`, `_impact_gate`, `_supervisor_node`,
   `_code_review_node`, `_apply_and_pr`, `_validate_node`,
   `_validation_policy_node`, `_notify_slack_node`, `_finalize`, and
   `_finalize_no_pr` are exercised only by the single dry-run integration path
   in `test_scanner_and_backlog.py`. No tests cover individual node logic in
   isolation (e.g., priority ordering in `_pick_task`, score thresholds in
   `_impact_gate`, routing decisions in `_route_after_*`).

2. **Guardrails path-checking** — `test_guardrails.py` covers traversal blocking
   and `.env` blocking but does not test:
   - Paths with uppercase extensions (`.ENV`, `.Key`)
   - Paths blocked by a custom `blocked_path_substrings` list in the profile
   - `read_repo_file_bounded` rejecting files outside the repo root
   - `redact_secrets_in_text` for `ASIA*` key patterns and private-key headers

3. **Backlog file locking / recovery** — `test_recovery.py` has 3 tests but
   misses:
   - Concurrent `JsonBacklogStore.save` calls from two threads (data integrity)
   - `recover_stale_in_progress_tasks` where `claimed_at` is a future timestamp
   - `fail_stuck_in_progress_tasks` with zero stuck tasks (no-op path)
   - `append_run` writing to a directory that does not yet exist (auto-mkdir)

---

## Goal

Add pytest coverage for worker graph node routing logic, extended guardrails
edge cases, and backlog locking/recovery edge cases. Raise branch coverage for
`graphs/worker.py`, `services/guardrails.py`, and `backlog/` to make regressions
detectable at CI time.

---

## Scope

### In scope

- New file `tests/test_worker_nodes.py` covering individual worker node functions
  and routing conditionals
- Additions to `tests/test_guardrails.py` for the missing path-check cases
- Additions to `tests/test_recovery.py` for file-locking and edge-case recovery
- All tests must run without live AWS credentials (mock all Bedrock calls)
- Tests must use `tmp_path` pytest fixture for file I/O

### Out of scope

- End-to-end worker integration tests with real Bedrock
- Frontend component tests
- Performance benchmarks

---

## Architecture Overview

### Testing worker nodes in isolation

Worker node functions (`_pick_task`, `_impact_gate`, etc.) are private
module-level functions in `graphs/worker.py`. They accept a `state: dict` and
return a partial state `dict`. They can be tested by importing them directly:

```python
from legacy_modernizer.graphs.worker import _pick_task, _impact_gate
```

State construction uses the same `tmp_path`-based fixtures already used in
`test_scanner_and_backlog.py`. Bedrock calls are patched via
`unittest.mock.patch` at the `invoke_llm_json_with_middleware` level.

### Routing conditionals

Conditional edge routers (`_route_after_pick`, `_route_after_gate`,
`_route_after_supervisor`, `_route_after_code_review`) return string node names.
They can be tested by constructing the state dict with the relevant key set
(`stop`, `final_outcome`, `gate_result`, etc.) and asserting the return value.

### Guardrails additions

New parameterised test cases with `@pytest.mark.parametrize` cover edge paths
not currently tested.

### Backlog locking

`threading.Thread` + `threading.Barrier` pattern to force concurrent writes to
the same `backlog.json` and verify the final file is valid JSON.

---

## Key Files Affected

| File | Change |
|---|---|
| `tests/test_worker_nodes.py` | New file — worker node and router unit tests |
| `tests/test_guardrails.py` | Add parametrised path cases + redaction cases |
| `tests/test_recovery.py` | Add concurrent save, future-timestamp, no-op, and auto-mkdir tests |

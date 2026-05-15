# multi-round-engineer — Validation

**Reference:** [requirements.md](./requirements.md) | [plan.md](./plan.md)

---

## Unit Tests

| Test ID | File | Scenario | Expected |
|---|---|---|---|
| `test_route_skips_loop_when_disabled` | `tests/test_worker_subtask_loop.py` | `subtask_loop=False`, 3 subtasks | `_route_after_supervisor` returns `"code_review"` |
| `test_route_skips_loop_one_subtask` | `tests/test_worker_subtask_loop.py` | `subtask_loop=True`, `subtasks=["only one"]` | Returns `"code_review"` |
| `test_route_skips_loop_rounds_one` | `tests/test_worker_subtask_loop.py` | `subtask_loop=True`, 3 subtasks, `max_engineer_rounds=1` | Returns `"code_review"` |
| `test_route_enters_loop` | `tests/test_worker_subtask_loop.py` | `subtask_loop=True`, 3 subtasks, `max_engineer_rounds=3` | Returns `"subtask_loop"` |
| `test_loop_merges_last_write_wins` | `tests/test_worker_subtask_loop.py` | Round 1 writes `foo.py="v1"`, round 2 writes `foo.py="v2"` | Merged `file_changes` has `foo.py="v2"` |
| `test_loop_cap_enforced` | `tests/test_worker_subtask_loop.py` | 5 subtasks, `max_engineer_rounds=2` | `run_engineer` called exactly 2 times; `engineer_rounds=2` |
| `test_loop_preserves_seed` | `tests/test_worker_subtask_loop.py` | Supervisor produced `bar.py`; loop adds `baz.py` | Both files in final `file_changes` |
| `test_loop_survives_failed_round` | `tests/test_worker_subtask_loop.py` | `run_engineer` raises on round 2 | `engineer_rounds=1`; state still has file_changes from round 1 |
| `test_subtask_loop_field_default` | `tests/test_profile.py` | `SubagentConfig()` | `subtask_loop == False` |
| `test_subtask_loop_yaml_parse` | `tests/test_profile.py` | Load YAML with `subtask_loop: true` | `profile.subagents.subtask_loop == True` |

---

## Integration Tests

| Scenario | How to Run | Expected |
|---|---|---|
| Worker dry_run with `subtask_loop=True`, Architect returns 2 subtasks | `make test-python` with fixture | `_subtask_loop_node` called; `engineer_rounds >= 1` in state |
| Worker dry_run with `subtask_loop=False` (default) | `make test-python` | Graph path never enters `subtask_loop` node |
| Full graph build compiles with new node | `build_worker_graph()` called in test | No `ValueError` from LangGraph (all edges resolved) |

---

## Manual Acceptance Tests

1. Configure a profile with:
   ```yaml
   subagents:
     subtask_loop: true
     max_engineer_rounds: 3
   ```
2. Trigger a `worker` job for a task whose Architect output contains 3 subtasks.
3. Observe SSE stream: confirm multiple "thought" events referencing `subtask_loop round N`.
4. Confirm `total_engineer_rounds` appears in the `summary` SSE event.
5. Confirm the final PR diff contains changes from multiple rounds (not just the first).
6. Set `max_engineer_rounds: 1` — confirm only one Engineer call despite 3 subtasks.
7. Disable `subtask_loop` — confirm single-round behaviour restored.

---

## Definition of Done

- [ ] `subtask_loop: bool = False` added to `SubagentConfig` with docstring.
- [ ] `_subtask_loop_node` implemented in `worker.py`; correctly merges changes last-write-wins.
- [ ] `_route_after_supervisor` routes to `"subtask_loop"` only when `subtask_loop=True`, `len(subtasks) > 1`, and `max_engineer_rounds > 1`.
- [ ] `subtask_loop` registered as a node in `build_worker_graph()`; edge to `code_review` added.
- [ ] `engineer_rounds` present in worker state after subtask_loop runs.
- [ ] `total_engineer_rounds` included in worker SSE summary event.
- [ ] All unit tests pass (`make test-python`).
- [ ] `ruff check src tests` passes with no new violations.
- [ ] `subtask_loop=False` (default) produces identical behaviour to the current pipeline.

---

## Production Readiness Checklist

- [ ] Round cap (`max_engineer_rounds`) enforced; no unbounded loops possible.
- [ ] `run_engineer` exceptions inside loop are caught and logged; loop degrades gracefully.
- [ ] Bedrock token costs scale linearly with rounds; operators must understand this when opting in (note in example YAML comment).
- [ ] Final `file_changes` passes through `sanitize_engineer_file_changes` in `code_review` node unchanged (code_review already sanitizes).
- [ ] No new global state or shared mutable objects introduced; state dict is immutable per LangGraph conventions.
- [ ] Dry-run mode respected in each `run_engineer` call inside the loop.

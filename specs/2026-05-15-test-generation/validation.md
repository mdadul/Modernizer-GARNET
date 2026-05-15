# test-generation — Validation

**Reference:** [requirements.md](./requirements.md) | [plan.md](./plan.md)

---

## Unit Tests

| Test ID | File | Scenario | Expected |
|---|---|---|---|
| `test_empty_changes_returns_empty` | `tests/test_test_generator.py` | `file_changes=[]` | Returns `{"file_changes": [], ...}`; no LLM call |
| `test_non_test_paths_filtered` | `tests/test_test_generator.py` | LLM stub returns `src/Foo.php` (non-test path) | `test_changes` is empty; WARNING logged |
| `test_test_paths_pass_filter` | `tests/test_test_generator.py` | LLM stub returns `tests/test_foo.py` | Returned in `file_changes` |
| `test_test_node_disabled_passthrough` | `tests/test_test_generator.py` | `engineer_generate_tests=False` | State returned unchanged; `test_gen_files=0`; no LLM call |
| `test_test_node_empty_changes_passthrough` | `tests/test_test_generator.py` | `engineer_generate_tests=True`, `file_changes=[]` | `test_gen_files=0` |
| `test_test_node_adds_test_files` | `tests/test_test_generator.py` | Mock `run_test_generator` returns 2 test files | `len(state["file_changes"]) == len(original) + 2` |
| `test_test_node_no_source_overwrite` | `tests/test_test_generator.py` | Test generator returns path already in `file_changes` | Deduplication — no duplicate entries; original content preserved |
| `test_test_node_llm_failure_passthrough` | `tests/test_test_generator.py` | `run_test_generator` raises | `test_gen_files=0`; WARNING logged; no exception propagated |
| `test_route_after_code_review_to_test_gen` | `tests/test_test_generator.py` | `code_review_approved=True`, `dry_run=False` | `_route_after_code_review` returns `"test_gen"` |
| `test_route_after_code_review_dry_run` | `tests/test_test_generator.py` | `dry_run=True` | Returns `"finalize_dry"` (unchanged) |
| `test_graph_builds_with_test_gen` | `tests/test_test_generator.py` | Call `build_worker_graph()` | No exception; `test_gen` node in compiled graph |
| `test_subagents_init_exports_run_test_generator` | `tests/test_test_generator.py` | `from legacy_modernizer.graphs.subagents import run_test_generator` | No `ImportError` |

---

## Integration Tests

| Scenario | How to Run | Expected |
|---|---|---|
| Worker dry_run with `engineer_generate_tests=True` | `make test-python` with fixture | `test_gen_files` key in worker result state |
| Worker dry_run with `engineer_generate_tests=False` (default) | `make test-python` | `test_gen_files == 0` or key absent; graph runs without test_gen LLM call |
| Full graph execution: `test_gen` node appears in state trace | LangGraph debug run | `test_gen` node in execution trace between `code_review` and `pr` |
| `iter_agent_job_events` emits `test_gen_result` when files added | Unit test | Event `{"type": "test_gen_result", "test_files_added": N}` in stream |

---

## Manual Acceptance Tests

1. Configure a profile with `subagents.engineer_generate_tests: true`.
2. Trigger a `worker` job via the UI with a Python repo.
3. In the SSE stream, confirm a `test_gen_result` event appears.
4. Inspect the opened PR: confirm at least one `tests/test_*.py` file is in the diff.
5. Confirm source files are not modified by the test-gen step.
6. Set `engineer_generate_tests: false` and re-run: confirm no test files added beyond what
   the Engineer itself produces.
7. Confirm `code_review` rejection still routes to `finalize_no_pr` (test_gen is bypassed).

---

## Definition of Done

- [ ] `subagents/test_generator.py` exists; has module-level `SYSTEM` string constant; exposes `run_test_generator` function; returns plain `dict`.
- [ ] `run_test_generator` uses `invoke_llm_json_with_middleware` with role `"engineer"`.
- [ ] Output validated via `parse_engineer_output` from `subagent_schemas.py`.
- [ ] Non-test paths in LLM output are filtered out with a WARNING log.
- [ ] `run_test_generator` exported from `subagents/__init__.py`.
- [ ] `_test_gen_node` in `worker.py`: pass-through when `engineer_generate_tests=False`; additive-only merge (no source overwrite).
- [ ] `_route_after_code_review` routes to `"test_gen"` instead of `"pr"`; `"test_gen" → "pr"` direct edge added.
- [ ] `test_gen_files` state key set after node.
- [ ] `test_gen_result` SSE event emitted when `test_gen_files > 0`.
- [ ] All unit tests pass (`make test-python`).
- [ ] `ruff check src tests` passes.
- [ ] `engineer_generate_tests=False` (default) produces no observable behaviour change.

---

## Production Readiness Checklist

- [ ] One additional Bedrock call per task when enabled; cost should be documented in example profile comment.
- [ ] LLM failure in `_test_gen_node` is caught and logged; task is not failed.
- [ ] Test files pass through `sanitize_engineer_file_changes` in `_apply_and_pr` (write path validation applies to test files too).
- [ ] `dry_run=True` respected in `run_test_generator` (no Bedrock call when `run_llm_in_dry_run=False`).
- [ ] SYSTEM prompt does not instruct the LLM to read credentials or environment files.
- [ ] The inline test-gen code inside `engineer.py` can co-exist with this node without double-generating tests — the `_test_gen_node` uses additive merge, so duplicates are skipped.

# PR Comment Task Context — Validation

**References:**
- `specs/2026-05-15-pr-comment-task-context/requirements.md`
- `specs/2026-05-15-pr-comment-task-context/plan.md`

---

## Unit Tests

| ID | File | Test name | What it verifies |
|---|---|---|---|
| UT-01 | `tests/test_engineer_review_context.py` | `test_format_includes_must_fix_only` | Only `must_fix` entries appear in the formatted block; `suggestion` entries are excluded |
| UT-02 | `tests/test_engineer_review_context.py` | `test_format_empty_returns_empty_string` | Empty `review_context` list returns `""` |
| UT-03 | `tests/test_engineer_review_context.py` | `test_format_suggestion_only_returns_empty_string` | List containing only `suggestion` items returns `""` |
| UT-04 | `tests/test_engineer_review_context.py` | `test_format_includes_reasoning_when_set` | Non-empty `reasoning` field appears in the output block |
| UT-05 | `tests/test_engineer_review_context.py` | `test_format_omits_reasoning_line_when_empty` | Empty `reasoning` does not produce a stray `_Triage note:_` line |
| UT-06 | `tests/test_engineer_review_context.py` | `test_worker_state_propagates_review_context` | Pick-node state update sets `state["review_context"]` equal to `task.review_context` |
| UT-07 | `tests/test_engineer_review_context.py` | `test_format_clamp_applied_to_large_input` | A list with 200 must_fix items produces a block that is ≤ 8000 chars after clamping |

---

## Integration Tests

| ID | Scenario | Setup | Expected outcome |
|---|---|---|---|
| IT-01 | Engineer prompt contains review block when `review_context` is set | Patch `invoke_llm_json_with_middleware` to capture `user_prompt`; run `run_engineer` with a task that has `review_context=[{classification: "must_fix", body: "Fix null check"}]` | Captured `user_prompt` contains the string "Reviewer feedback" and "Fix null check" |
| IT-02 | Engineer prompt has no review block when `review_context` is empty or None | Same setup but `task.review_context = None` | Captured `user_prompt` does NOT contain "Reviewer feedback" |
| IT-03 | Supervisor includes review block in tool description | Patch Supervisor LLM; run the supervisor node with `state["review_context"]` set | The Supervisor's input message contains the formatted review block |
| IT-04 | Worker dry-run with review_context does not raise | Full worker graph dry-run (`dry_run=True, run_llm_in_dry_run=False`) with a task containing `review_context` | Run completes without `AttributeError` or `KeyError`; outcome is `dry_run` |

---

## Manual Acceptance Tests

**AT-01 — Review context appears in LangSmith trace**

Pre-condition: `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` are set. A
follow-up task was created by the auto-requeue service with `review_context`
populated.

Steps:
1. Trigger a worker run for the follow-up task via the Board UI
2. Open the LangSmith trace for the run
3. Navigate to the Engineer subagent invocation

Expected: The Engineer's `HumanMessage` input contains a "Reviewer feedback"
section listing the `must_fix` comment bodies from `review_context`.

**AT-02 — Engineer addresses reviewer comment in generated code**

Pre-condition: Same as AT-01; the `must_fix` comment says "Add a null check for
`$user` before calling `->getName()`".

Steps:
1. Trigger the worker run
2. Examine the resulting PR diff

Expected: The PR diff includes a null check matching the reviewer's instruction.
The `summary` field in the Engineer's JSON output mentions the reviewer's
concern.

**AT-03 — Review context absent for non-requeued tasks**

Pre-condition: A fresh `BacklogTask` created by the discovery pipeline (not a
requeue) has `review_context=None`.

Steps:
1. Trigger a worker run for the fresh task
2. Examine the LangSmith trace Engineer input

Expected: No "Reviewer feedback" section appears in the Engineer's user message.

---

## Definition of Done

- [ ] `format_review_context_block` filters to `must_fix` only and returns `""` for
      empty or all-suggestion inputs
- [ ] Worker state carries `"review_context"` key from pick node onward
- [ ] Engineer user prompt contains the formatted block when `review_context` is set
- [ ] Output is clamped to 8000 chars before appending to prevent context overflow
- [ ] Supervisor passes review context through to Engineer tool description
- [ ] All 7 unit tests pass (`make test-python`)
- [ ] `make lint` passes with zero ruff errors
- [ ] AT-01, AT-02, AT-03 verified manually

---

## Production Readiness Checklist

- [ ] `format_review_context_block` is a pure function with no side effects; safe to
      call multiple times
- [ ] `clamp_text` is applied before appending so the block can never overflow
      `max_llm_user_chars`
- [ ] `state.get("review_context") or []` pattern is used everywhere to handle `None`
      gracefully without raising `TypeError`
- [ ] The helper is importable from `graphs.subagents.engineer` for use by Supervisor
      without circular imports (confirm import order)
- [ ] No PII from review comments is written to application logs (bodies are only
      included in LLM prompts, not log lines)
- [ ] Feature is backward-compatible: tasks without `review_context` produce identical
      prompts to the pre-feature baseline

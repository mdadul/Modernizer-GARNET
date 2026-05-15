# Review Comment Triage — Validation

**References:**
- `specs/2026-05-15-review-comment-triage/requirements.md`
- `specs/2026-05-15-review-comment-triage/plan.md`

---

## Unit Tests

| ID | File | Test name | What it verifies |
|---|---|---|---|
| UT-01 | `tests/test_pr_triage.py` | `test_triage_classifies_correctly` | LLM response correctly mapped to `TriageResult` list; one `must_fix`, one `suggestion`, one `informational` |
| UT-02 | `tests/test_pr_triage.py` | `test_triage_empty_comments_returns_empty` | Empty raw comment list returns `[]` without calling the LLM |
| UT-03 | `tests/test_pr_triage.py` | `test_triage_skips_reply_comments` | Comments with `in_reply_to` set are excluded from the LLM prompt |
| UT-04 | `tests/test_pr_triage.py` | `test_triage_unknown_classification_falls_back_to_informational` | LLM returns an unknown label; result falls back to `"informational"` |
| UT-05 | `tests/test_pr_triage.py` | `test_triage_no_auth_returns_empty` | When no GH token and `gh` not on PATH, function returns `[]` with a warning log, no exception |
| UT-06 | `tests/test_json_store_update_task_meta.py` | `test_update_task_meta_merges_fields` | `update_task_meta` merges new key into existing `meta`; existing keys preserved |
| UT-07 | `tests/test_json_store_update_task_meta.py` | `test_update_task_meta_unknown_task_returns_false` | Task ID not in backlog returns `False`; file not modified |

---

## Integration Tests

| ID | Scenario | Setup | Expected outcome |
|---|---|---|---|
| IT-01 | `iter_pr_review_events` with triage enabled | Stub `triage_pr_comments` to return one `must_fix` result; call `iter_pr_review_events` with `dry_run=False` | Yielded events include a `thought` event containing "must_fix"; `BacklogTask.meta["triage"]` is persisted via `update_task_meta` |
| IT-02 | Triage failure is non-fatal | Stub `triage_pr_comments` to raise `RuntimeError`; call `iter_pr_review_events` | Review sweep completes normally; `done` event is still yielded; no unhandled exception |
| IT-03 | End-to-end with stubbed Bedrock | Real `triage_pr_comments` call with `invoke_llm_json` patched to return valid JSON array | `TriageResult` list is valid; classifications are one of the three allowed literals |

---

## Manual Acceptance Tests

**AT-01 — Basic classification via dry-run mode**

Pre-condition: A live PR exists with at least one inline review comment
requesting a code change, one suggestion, and one FYI comment. `GH_TOKEN` or
`gh auth login` is configured.

Steps:
1. Start the backend: `make dev`
2. Trigger a `pr_review` agent job for the relevant repo via the UI or
   `POST /api/agent/{repo_id}/start` with `{"kind": "pr_review", "dry_run": true}`
3. Observe the SSE stream in the terminal pane

Expected: The stream includes a thought event listing `must_fix`, `suggestion`,
and `informational` counts matching the actual comments. No replies are posted
(dry run).

**AT-02 — Meta persistence**

Pre-condition: Same as AT-01 but `dry_run=false`.

Steps:
1. Trigger a live `pr_review` job
2. After job completion, inspect the backlog file:
   `cat data/<repo>/backlog.json | python -m json.tool | grep -A 20 '"triage"'`

Expected: The matching task's `meta.triage` field is a JSON array with one
object per classified comment, each containing `comment_id`, `classification`,
`body`, and `reasoning`.

**AT-03 — Graceful degradation without credentials**

Pre-condition: No `GH_TOKEN`, no `gh` on PATH.

Steps:
1. Trigger a `pr_review` job
2. Observe the SSE stream

Expected: A warning log line "no GitHub auth available, returning empty" appears;
the review sweep continues and completes without raising an exception; no triage
meta is written.

---

## Definition of Done

- [ ] `triage_pr_comments` returns correctly typed `list[TriageResult]` for all three
      classification buckets
- [ ] `update_task_meta` merges without overwriting unrelated `meta` keys
- [ ] `iter_pr_review_events` persists triage results and emits a summary thought event
- [ ] Triage failure is caught and logged; the sweep continues
- [ ] All 7 unit tests pass (`make test-python`)
- [ ] `make lint` passes with zero ruff errors
- [ ] AT-01, AT-02, AT-03 verified manually

---

## Production Readiness Checklist

- [ ] LLM prompt is clamped via `clamp_text` before sending to Bedrock
- [ ] `in_reply_to` comments are excluded to avoid classifying thread replies
- [ ] No secrets or token values are included in the LLM prompt
- [ ] `triage_pr_comments` is safe to call with `raw_comments=[]` (returns `[]`)
- [ ] `update_task_meta` uses the same atomic write pattern as `JsonBacklogStore.save`
- [ ] New module added to `src/legacy_modernizer/services/__init__.py` if that file is
      used as a public surface (check for explicit `__all__`)
- [ ] Default model for triage documented in `CLAUDE.md` model table

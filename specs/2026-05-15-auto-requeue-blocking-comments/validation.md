# Auto-Requeue Blocking Comments — Validation

**References:**
- `specs/2026-05-15-auto-requeue-blocking-comments/requirements.md`
- `specs/2026-05-15-auto-requeue-blocking-comments/plan.md`

---

## Unit Tests

| ID | File | Test name | What it verifies |
|---|---|---|---|
| UT-01 | `tests/test_requeue.py` | `test_requeue_creates_task_for_stale_pr_with_must_fix` | PR open, >stale_days old, has `must_fix` triage → `add_task` called once; returned list has one new task ID |
| UT-02 | `tests/test_requeue.py` | `test_requeue_skips_recently_updated_pr` | PR open but updated within `stale_days` → no new task |
| UT-03 | `tests/test_requeue.py` | `test_requeue_skips_closed_pr` | PR `state == "closed"` → no new task |
| UT-04 | `tests/test_requeue.py` | `test_requeue_skips_merged_pr` | PR `state == "closed"`, `merged_at` set → no new task |
| UT-05 | `tests/test_requeue.py` | `test_requeue_respects_max_requeue_count` | `task.requeue_count >= max_requeue_per_task` → no new task |
| UT-06 | `tests/test_requeue.py` | `test_requeue_skips_suggestion_only_triage` | Only `suggestion` and `informational` triage entries → no new task |
| UT-07 | `tests/test_requeue.py` | `test_requeue_skips_no_triage_meta` | `task.meta` has no `"triage"` key → no new task |
| UT-08 | `tests/test_requeue.py` | `test_requeue_disabled_by_profile_flag` | `enable_auto_requeue=False` → returns `[]` without any GitHub calls |
| UT-09 | `tests/test_requeue.py` | `test_requeue_new_task_carries_review_context` | New task has `review_context` equal to the `must_fix` subset of the triage list |
| UT-10 | `tests/test_requeue.py` | `test_requeue_new_task_id_includes_counter` | New task ID follows the pattern `{original_id}-requeue-1` |
| UT-11 | `tests/test_json_store_add_task.py` | `test_add_task_deduplicates_by_task_id` | Calling `add_task` twice with the same `task_id` returns `False` on second call; backlog has exactly one entry |

---

## Integration Tests

| ID | Scenario | Setup | Expected outcome |
|---|---|---|---|
| IT-01 | Scheduler tick triggers requeue | Stub `check_and_requeue_stale_prs` to return `["task-1-requeue-1"]`; run one scheduler tick | Log line "requeued 1 stale PR task(s)" appears; no exception raised |
| IT-02 | `get_pull` 404 is handled gracefully | `GitHubClient.get_pull` raises `httpx.HTTPStatusError` (404) | Warning logged; loop continues to next task; no crash |
| IT-03 | Full flow with mocked GitHub | Real `check_and_requeue_stale_prs` with `GitHubClient` patched; backlog contains two tasks: one stale open with must_fix, one closed | Only one new task created; `backlog.json` updated correctly |

---

## Manual Acceptance Tests

**AT-01 — End-to-end requeue via scheduler**

Pre-condition: A modernizer-generated PR is open for more than
`requeue_stale_pr_after_days` (default 3) days, has at least one inline review
comment previously classified as `must_fix` (visible in `BacklogTask.meta.triage`
after running the triage feature). `GH_TOKEN` is set.

Steps:
1. Temporarily set `requeue_stale_pr_after_days: 0` in the profile to bypass the
   time gate
2. Start the backend: `make dev`
3. Allow the autonomous scheduler to run (or trigger it directly via
   `POST /api/agent/{repo_id}/start` with `kind="worker"`)
4. Inspect `data/<repo>/backlog.json`

Expected: A new `BacklogTask` appears with `task_id` ending in `-requeue-1`,
`status="queued"`, `review_context` containing the `must_fix` comment(s), and
`meta.requeued_from_pr` set to the original PR URL.

**AT-02 — Max requeue guard**

Pre-condition: A task already has `requeue_count=2` and `max_requeue_per_task=2`.

Steps:
1. Run the scheduler tick
2. Inspect the backlog

Expected: No new `-requeue-3` task is created; a warning log line "max requeue
reached for task ..." is emitted.

**AT-03 — Recently-updated PR is not requeued**

Pre-condition: An open modernizer PR was pushed to within the last 24 hours.

Steps:
1. Set `requeue_stale_pr_after_days: 3`
2. Run the scheduler tick

Expected: No requeue task is created for this PR.

---

## Definition of Done

- [ ] `BacklogTask.review_context` and `requeue_count` fields exist and are
      round-trippable through `backlog.json` (Pydantic serialization)
- [ ] `OrchestrationConfig` has `requeue_stale_pr_after_days`, `max_requeue_per_task`,
      and `enable_auto_requeue` with documented defaults
- [ ] `GitHubClient.get_pull` returns the expected dict structure
- [ ] `JsonBacklogStore.add_task` deduplicates by `task_id`
- [ ] `check_and_requeue_stale_prs` skips tasks correctly under all guard conditions
- [ ] Scheduler integration is guarded by `enable_auto_requeue`
- [ ] All 11 unit tests pass (`make test-python`)
- [ ] `make lint` passes with zero ruff errors
- [ ] AT-01, AT-02, AT-03 verified manually

---

## Production Readiness Checklist

- [ ] `check_and_requeue_stale_prs` is wrapped in try/except in the scheduler so
      one failure does not abort subsequent repos
- [ ] GitHub API errors (401, 404, 429) are caught and logged as warnings, not crashes
- [ ] New profile config keys have sensible defaults so existing profiles require no
      changes
- [ ] `requeue_count` is propagated to the new task (not reset to 0) to prevent
      infinite requeue chains
- [ ] No new background threads are created; requeue runs synchronously in the
      scheduler tick
- [ ] Profile YAML docs updated (`data/profiles/example-php.yaml`) with the new
      orchestration keys and their defaults

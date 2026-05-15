# Cross-Repo Backlog View — Validation

**Reference:** `specs/2026-05-15-cross-repo-backlog-view/requirements.md`
**Plan:** `specs/2026-05-15-cross-repo-backlog-view/plan.md`

---

## Unit Tests

| ID | Test | File | Assertion |
|---|---|---|---|
| UT-01 | `test_aggregate_all_repos` | `tests/test_cross_repo_backlog.py` | Two repos with 3 and 2 tasks respectively → response has 5 tasks, `repo_count=2` |
| UT-02 | `test_aggregate_filter_by_status` | `tests/test_cross_repo_backlog.py` | `status="queued"` returns only tasks where `BacklogTask.status == "queued"` |
| UT-03 | `test_aggregate_filter_by_pattern` | `tests/test_cross_repo_backlog.py` | `pattern="mysqli"` returns only tasks where `pattern_id` contains `"mysqli"` (case-insensitive) |
| UT-04 | `test_aggregate_missing_backlog_file_silently_omitted` | `tests/test_cross_repo_backlog.py` | Repo whose `backlog_path` does not exist contributes 0 tasks; no exception raised |
| UT-05 | `test_aggregate_specific_repo_ids` | `tests/test_cross_repo_backlog.py` | `repos="repo-a"` includes only repo-a tasks even when repo-b is registered |
| UT-06 | `test_aggregated_task_has_repo_id_annotation` | `tests/test_cross_repo_backlog.py` | Every task in response has `repo_id` and `repo_name` matching source repo |
| UT-07 | `test_aggregate_tasks_sorted_by_priority` | `tests/test_cross_repo_backlog.py` | Tasks ordered ascending by `priority` (lower value = higher priority first) |
| UT-08 | `test_get_backlog_endpoint_returns_200` | `tests/test_cross_repo_backlog.py` | `GET /api/backlog` with test client returns HTTP 200 and valid JSON |
| UT-09 | `test_get_backlog_repos_all_param` | `tests/test_cross_repo_backlog.py` | `?repos=all` includes tasks from every registered repo |
| UT-10 | `test_get_backlog_comma_separated_repos` | `tests/test_cross_repo_backlog.py` | `?repos=repo-a,repo-b` includes tasks from exactly those two repos |

---

## Integration Tests

| ID | Test | Description |
|---|---|---|
| IT-01 | `test_aggregate_two_repos_full_stack` | Create two temp backlog JSON files; register repos in store; call `GET /api/backlog?repos=all`; assert tasks from both files are present with correct annotations |
| IT-02 | `test_filter_combined_pattern_and_status` | Register two repos with tasks; call `GET /api/backlog?pattern=mysqli&status=queued`; assert only matching tasks returned across both repos |
| IT-03 | `test_cross_repo_board_renders_all_repos` | (Frontend Vitest) Render `BoardTab` with mock `AggregatedBacklogResponse`; assert tasks grouped under repo name headers |

---

## Manual Acceptance Tests

### AT-01 — All Repos view shows tasks from every repo

1. Register two or more repos, run discovery on each so each has a non-empty backlog.
2. Open the Board tab in the UI.
3. Select "All Repos" from the repo selector.
4. Verify tasks from all registered repos appear on the board.
5. Verify each task card shows the originating `repo_name`.

### AT-02 — Pattern filter narrows results

1. In "All Repos" mode, type a known `pattern_id` substring into the pattern filter.
2. Verify only tasks matching that pattern remain visible.
3. Clear the filter; verify all tasks reappear.

### AT-03 — Status filter

1. In "All Repos" mode, select `status=queued` from the status dropdown.
2. Verify only queued tasks appear.
3. Select `status=done`; verify only completed tasks appear.

### AT-04 — Repo with no backlog file

1. Register a repo that has never had discovery run (no backlog JSON file on disk).
2. Open "All Repos" view.
3. Verify the page loads without error and simply shows 0 tasks for that repo.

### AT-05 — Read-only constraint

1. In "All Repos" mode, click on a task.
2. Verify `TaskDetailSheet` does not open (or is visually disabled/hidden).

---

## Definition of Done

- [ ] All 10 unit tests pass (`make test-python`)
- [ ] All 3 integration tests pass
- [ ] `ruff check` reports zero violations (`make lint-python`)
- [ ] `GET /api/backlog` appears in FastAPI `/docs` with correct query param docs
- [ ] Response includes `repo_id` and `repo_name` on every task
- [ ] Repos with missing backlog files are silently omitted (no 500 errors)
- [ ] "All Repos" selector renders in Board tab and fetches from new endpoint
- [ ] Cross-repo view is read-only (no mutation actions visible in UI)

---

## Production Readiness Checklist

- [ ] `resolve_allowed_path` / `optional_allowed_path` used for every backlog file path
- [ ] Endpoint returns 200 with empty task list when no repos have backlogs (not 500)
- [ ] Response size bounded: practical limit ~500 tasks documented; consider adding
      `limit` query param in a follow-up if fleet grows large
- [ ] `updated_at` in response set to UTC ISO-8601 at query time (not cached)
- [ ] TypeScript types match the Pydantic schema field-for-field (no optional/required mismatches)
- [ ] Filter inputs debounced in the frontend to avoid excessive API calls during typing
- [ ] No N+1 file I/O issues: one `JsonBacklogStore.load()` call per repo, not per task

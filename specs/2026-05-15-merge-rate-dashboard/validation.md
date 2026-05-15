# Merge Rate Dashboard — Validation

**References:**
- `specs/2026-05-15-merge-rate-dashboard/requirements.md`
- `specs/2026-05-15-merge-rate-dashboard/plan.md`

---

## Unit Tests

| ID | File | Test name | What it verifies |
|---|---|---|---|
| UT-01 | `tests/test_metrics.py` | `test_compute_metrics_all_merged` | All tasks have merged PRs → `merged_prs == N`, `avg_time_to_merge_days` computed correctly |
| UT-02 | `tests/test_metrics.py` | `test_compute_metrics_mixed_states` | Mix of open, merged, and closed-unmerged PRs → each counter is correct |
| UT-03 | `tests/test_metrics.py` | `test_compute_metrics_no_token_returns_empty` | `GH_TOKEN` not set → returns `[]`, emits warning log, no exception |
| UT-04 | `tests/test_metrics.py` | `test_compute_metrics_get_pull_error_skips_task` | `GitHubClient.get_pull` raises `httpx.HTTPStatusError` for one PR → that PR is skipped; remaining PRs are counted |
| UT-05 | `tests/test_metrics.py` | `test_compute_metrics_empty_backlog_returns_empty` | Backlog has no tasks with `pr_url` → returns `[]` |
| UT-06 | `tests/test_metrics.py` | `test_compute_metrics_groups_by_pattern_id` | Tasks from two different patterns → result contains two `PatternMetrics` objects with correct `pattern_id` values |
| UT-07 | `tests/test_metrics.py` | `test_compute_metrics_avg_days_none_when_no_merges` | Pattern with zero merged PRs → `avg_time_to_merge_days` is `None` |
| UT-08 | `tests/test_metrics.py` | `test_compute_metrics_result_sorted_by_pattern_id` | Result list is sorted alphabetically by `pattern_id` |
| UT-09 | `tests/test_metrics.py` | `test_pattern_metrics_schema_serialises` | `PatternMetrics(pattern_id="x", ...).model_dump()` round-trips through JSON without error |

---

## Integration Tests

| ID | Scenario | Setup | Expected outcome |
|---|---|---|---|
| IT-01 | `GET /api/repos/{repo_id}/metrics` returns 200 | Start FastAPI test client; insert a repo with valid `profile_path` and `local_path`; stub `compute_pr_metrics` | Response status 200; body is a JSON array matching `PatternMetrics` schema |
| IT-02 | `GET /api/repos/{repo_id}/metrics` returns 404 for unknown repo | Request with non-existent `repo_id` | Response status 404 |
| IT-03 | `GET /api/repos/{repo_id}/metrics` returns 422 when no profile_path | Insert repo with `profile_path=None` | Response status 422 |
| IT-04 | Frontend metrics table renders | Mount `BoardTab` with a mocked `fetchRepoMetrics` returning two `PatternMetrics` entries | Table renders two rows; correct values appear in each cell |
| IT-05 | Frontend shows loading state | Mock `fetchRepoMetrics` to delay 500ms | "Loading metrics…" text appears during fetch; disappears after resolution |

---

## Manual Acceptance Tests

**AT-01 — Metrics endpoint smoke test**

Pre-condition: Backend is running (`make dev`). At least one repo is registered
with a valid `profile_path`. That repo's backlog has tasks with `pr_url` set.
`GH_TOKEN` is set.

Steps:
1. `curl http://127.0.0.1:8765/api/repos/{repo_id}/metrics | python -m json.tool`

Expected: JSON array with one or more objects containing `pattern_id`,
`open_prs`, `merged_prs`, `closed_unmerged`, `avg_time_to_merge_days`, and
`total_tasks`. All numeric values are non-negative integers or floats.

**AT-02 — Metrics table in Board UI**

Pre-condition: Same as AT-01. Frontend is running (`make dev-web`).

Steps:
1. Open `http://localhost:5173`
2. Select a repo
3. Navigate to the Board tab
4. Scroll below the kanban columns

Expected: A "PR Metrics by Pattern" section appears with a table. Columns match
the schema. Rows correspond to the distinct `pattern_id` values in the backlog.
"Avg days to merge" shows "—" for patterns with no merged PRs.

**AT-03 — No-token graceful degradation**

Pre-condition: `GH_TOKEN` and `GITHUB_TOKEN` are both unset.

Steps:
1. `curl http://127.0.0.1:8765/api/repos/{repo_id}/metrics`

Expected: Response is an empty JSON array `[]` with status 200. Backend log
shows "GH_TOKEN not set" warning. No 500 error.

**AT-04 — Board tab loads without metrics when endpoint returns empty**

Pre-condition: Backlog has no tasks with `pr_url` (fresh repo).

Steps:
1. Navigate to Board tab in the frontend

Expected: The PR Metrics panel is not rendered (conditional on
`metrics.length > 0`). No error toast or console error.

---

## Definition of Done

- [ ] `PatternMetrics` Pydantic schema is in `schemas/metrics.py` and importable
- [ ] `compute_pr_metrics` groups by `pattern_id`, classifies PR states correctly,
      computes `avg_time_to_merge_days` from `created_at` to `merged_at`
- [ ] `GET /api/repos/{repo_id}/metrics` returns 200 with correct schema
- [ ] Zod schema `PatternMetricsSchema` matches the FastAPI response shape
- [ ] `fetchRepoMetrics` helper uses `fetchJsonParsed` with the Zod schema
- [ ] Board tab shows the metrics table when data is available; hides it when empty
- [ ] All 9 unit tests pass (`make test-python`)
- [ ] TypeScript types compile cleanly (`make lint` / ESLint passes)
- [ ] AT-01, AT-02, AT-03, AT-04 verified manually

---

## Production Readiness Checklist

- [ ] `compute_pr_metrics` caps input at 100 PRs to avoid GitHub rate-limit exhaustion
- [ ] GitHub API errors per-PR are caught and logged as warnings; the whole call
      does not fail on one bad PR
- [ ] Endpoint response is uncached (no `Cache-Control` header) so the data is
      always fresh on page load
- [ ] The `PatternMetrics` Pydantic model uses `float | None` for
      `avg_time_to_merge_days`; FastAPI serialises `None` as JSON `null` which the
      frontend Zod schema accepts as `.nullable()`
- [ ] No GitHub token is logged or included in any error response body
- [ ] New route is registered in `main.py` (or wherever `repos` router is included)
      if `repos.py` is not auto-discovered
- [ ] `schemas/metrics.py` is added to the `src/` package so ruff can lint it

# Fleet Health Dashboard — Validation

**Reference:** `specs/2026-05-15-fleet-health-dashboard/requirements.md`
**Plan:** `specs/2026-05-15-fleet-health-dashboard/plan.md`

---

## Unit Tests

| ID | Test | File | Assertion |
|---|---|---|---|
| UT-01 | `test_error_rate_7d_all_success` | `tests/test_fleet_health.py` | `worker_runs.jsonl` with 4 `outcome=done` entries → `_error_rate_7d() == 0.0` |
| UT-02 | `test_error_rate_7d_partial_failure` | `tests/test_fleet_health.py` | 3 done + 1 error in last 7 days → `_error_rate_7d() == 0.25` |
| UT-03 | `test_error_rate_7d_excludes_old_entries` | `tests/test_fleet_health.py` | Entries older than 7 days are excluded from the rate calculation |
| UT-04 | `test_error_rate_7d_missing_file` | `tests/test_fleet_health.py` | Non-existent `runs_path` → `_error_rate_7d() == 0.0` (no exception) |
| UT-05 | `test_error_rate_7d_skips_node_run_lines` | `tests/test_fleet_health.py` | Lines with `type=node_run` are not counted in error rate calculation |
| UT-06 | `test_open_pr_count` | `tests/test_fleet_health.py` | Backlog with 3 tasks: 2 with `pr_url` set and `status=in_progress`, 1 with `pr_url=None` → `_open_pr_count() == 2` |
| UT-07 | `test_open_pr_count_excludes_done` | `tests/test_fleet_health.py` | Task with `pr_url` set but `status=done` is excluded from open PR count |
| UT-08 | `test_derive_status_healthy` | `tests/test_fleet_health.py` | `error_rate_7d=0.1`, quota < 80% → `status="healthy"` |
| UT-09 | `test_derive_status_degraded_by_error_rate` | `tests/test_fleet_health.py` | `error_rate_7d=0.3` → `status="degraded"` |
| UT-10 | `test_derive_status_failing` | `tests/test_fleet_health.py` | `error_rate_7d=0.6` → `status="failing"` |
| UT-11 | `test_derive_status_degraded_by_quota` | `tests/test_fleet_health.py` | `worker_tasks=9`, `worker_tasks_limit=10` (90% usage) → `status="degraded"` |
| UT-12 | `test_fleet_health_endpoint_returns_200` | `tests/test_fleet_health.py` | `GET /api/fleet/health` with test client returns HTTP 200 and valid `FleetHealthResponse` JSON |
| UT-13 | `test_fleet_health_repo_with_no_backlog` | `tests/test_fleet_health.py` | Registered repo with no backlog path contributes `open_prs=0`, `error_rate_7d=0.0` without raising |
| UT-14 | `test_fleet_health_quota_snapshot_populated` | `tests/test_fleet_health.py` | `StoredRepo` with `agent_quota_worker_tasks_day=3` produces `quota_used_today.worker_tasks=3` |

---

## Integration Tests

| ID | Test | Description |
|---|---|---|
| IT-01 | `test_fleet_health_two_repos_full_stack` | Register two repos in store; write backlog JSON and runs JSONL for each; call `GET /api/fleet/health`; verify both repos appear with correct `open_prs` and `error_rate_7d` |
| IT-02 | `test_fleet_health_bad_profile_path_skipped` | Register a repo with an invalid `profile_path`; call endpoint; verify that repo is silently skipped and other repos still appear |
| IT-03 | `test_fleet_tab_renders_table` | (Frontend Vitest) Render `<FleetTab>` with mock `FleetHealthResponse`; assert table contains correct repo name, status badge colour class, and quota string |

---

## Manual Acceptance Tests

### AT-01 — Fleet tab shows all registered repos

1. Register three repos and ensure each has a profile YAML.
2. Open the Fleet tab in the UI.
3. Verify all three repos appear in the table with their names.
4. Verify `Last Run` shows "—" for repos that have never run.

### AT-02 — Status badge colours

1. Ensure repo-A has no errors in the last 7 days (`error_rate_7d=0`).
2. Ensure repo-B has 3 out of 5 worker runs failing (`error_rate_7d=0.6`).
3. Verify repo-A shows a green "healthy" badge.
4. Verify repo-B shows a red "failing" badge.

### AT-03 — Open PRs count

1. Run the worker on a repo; verify it creates a task with a `pr_url` set and
   `status=in_progress` in the backlog.
2. Open the Fleet tab.
3. Verify the "Open PRs" cell for that repo shows `1`.
4. Merge the PR and update the task `status=done` in the backlog.
5. Refresh the Fleet tab; verify the count returns to `0`.

### AT-04 — Quota column reflects today's usage

1. After running a discover+worker cycle, open the Fleet tab.
2. Verify the "Quota (Today)" column shows a non-zero task count matching
   `agent_quota_worker_tasks_day` from the repo store.
3. Verify the limit is shown if `max_worker_tasks_per_day` is set in the profile.

### AT-05 — Clicking a repo row navigates to detail

1. Click any row in the Fleet table.
2. Verify the UI navigates to that repo's individual dashboard (Overview/Agent tab).

### AT-06 — Data refreshes automatically

1. Open the Fleet tab and note the values.
2. Trigger a discover+worker job on one repo.
3. Wait up to 60 seconds (auto-refresh interval).
4. Verify the "Last Run" and "Quota" columns update without a manual page reload.

---

## Definition of Done

- [ ] All 14 unit tests pass (`make test-python`)
- [ ] All 3 integration tests pass
- [ ] `ruff check` reports zero violations (`make lint-python`)
- [ ] `GET /api/fleet/health` appears in FastAPI `/docs` with correct response schema
- [ ] `FleetTab.tsx` renders without TypeScript errors (`tsc --noEmit`)
- [ ] Status badge uses correct colour: green=healthy, amber=degraded, red=failing
- [ ] `error_rate_7d` excludes runs older than 7 days and excludes `node_run` log entries
- [ ] Fleet tab auto-refreshes every 60 seconds
- [ ] Clicking a repo row navigates to that repo's detail view

---

## Production Readiness Checklist

- [ ] `get_fleet_health()` wraps each per-repo computation in try/except so one
      bad repo does not block the entire response
- [ ] `optional_allowed_path` used for backlog and runs path resolution
- [ ] No Bedrock / AWS calls made by the health endpoint (read-only, fast)
- [ ] Response time bounded: file I/O only; no subprocess or network calls
- [ ] `worker_runs.jsonl` reads limited to line-by-line streaming to avoid loading
      large files into memory at once (current `read_text` approach acceptable for
      files up to ~100 MB; document limit)
- [ ] `generated_at` field set to server UTC time at response generation (not cached)
- [ ] React `useQuery` stale time (30 s) and refetch interval (60 s) are documented
      and configurable via component props if needed
- [ ] Fleet tab does not make N individual repo API calls — single `GET /api/fleet/health`
      aggregates all data server-side

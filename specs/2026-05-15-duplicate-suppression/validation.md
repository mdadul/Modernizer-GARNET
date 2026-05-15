# Duplicate Suppression — Validation

**Ref:** `requirements.md` (2026-05-15), `plan.md` (2026-05-15)

---

## Unit Tests

| Test name | Setup | Expected |
|---|---|---|
| `test_merge_suppresses_duplicate_queued_hash` | Current backlog has task T1 (`status=queued`, `findings[0].snippet_hash="abc"`). Incoming has task T2 (different `task_id`, same `snippet_hash="abc"`). Call `merge_tasks` | T2 absent from merged envelope; no crash |
| `test_merge_marks_already_fixed_when_done` | Current backlog has T1 (`status=done`, `snippet_hash="abc"`). Incoming has T2 (`snippet_hash="abc"`). Call `merge_tasks` | T2 present in merged envelope with `status="already_fixed"` |
| `test_merge_marks_already_fixed_when_blocked` | Same as above but T1 `status=blocked` | T2 `status="already_fixed"` |
| `test_merge_passes_through_unmatched_hash` | No existing task with incoming hash | T2 written as `status="queued"` |
| `test_merge_prefers_primary_key_for_in_progress` | Existing task with same `task_id` and `status=in_progress` | Incoming task skipped (existing preserved) |
| `test_bulk_suppress_by_hash_updates_queued` | Backlog has three queued tasks; call `bulk_suppress_by_hash({hash_of_task_1, hash_of_task_2})` | 2 tasks set to `suppressed`; task_3 unchanged; file written once |
| `test_bulk_suppress_skips_non_queued` | Backlog has `done` and `in_progress` tasks with matching hashes | Neither updated; returns 0 |
| `test_status_literal_serialises` | `BacklogTask(task_id="x", status="already_fixed")` | `model_dump_json()` contains `"already_fixed"` without validation error |
| `test_status_literal_rejects_unknown` | `BacklogTask(task_id="x", status="phantom")` | `ValidationError` raised |
| `test_fixed_findings_endpoint` | Backlog with one `already_fixed` task, one `queued` task; call `GET /repos/{id}/fixed-findings` via TestClient | Response `tasks` length 1; `total` == 1; queued task absent |

---

## Integration Tests (`tests/test_duplicate_suppression.py`)

| Test name | Description |
|---|---|
| `test_two_discovery_runs_dedup` | Write a `backlog.json` with a `done` task; call `merge_tasks` with an incoming task sharing `snippet_hash`; assert the merged envelope has the task as `already_fixed` and no new `queued` copy |
| `test_findings_to_tasks_then_merge` | Call `findings_to_tasks` from `prioritizer.py` to produce tasks; call `merge_tasks` twice with same findings; assert second merge produces zero new `queued` tasks |
| `test_fixed_findings_roundtrip` | Full round-trip via FastAPI `TestClient`: create a repo entry, seed `backlog.json` with an `already_fixed` task, call `GET /repos/{id}/fixed-findings`, verify response |

---

## Manual Acceptance Tests

### AT-01 — Second scan does not re-queue a completed finding

1. Run a discovery job on a test repo until the backlog has at least one `done` task.
2. Run discovery again on the same repo.
3. Open the Board tab.
4. **Expected:** The completed task does not reappear as `queued`. The Analysis tab shows it
   in the "Already fixed" panel.

### AT-02 — "Already fixed" panel renders in Analysis tab

1. Seed `data/processed/backlog.json` with one task at `status="already_fixed"`.
2. Open the Analysis tab in the UI.
3. **Expected:** "Already fixed (1)" collapsible section appears; expanding it shows the
   file path and pattern ID of the task.

### AT-03 — Hash collision between pattern renames

1. Rename a `PatternSpec.id` in the profile YAML (so the finding gets a new `task_id`).
2. Run discovery.
3. **Expected:** If the underlying code snippet is unchanged (`snippet_hash` matches), the
   new finding is suppressed rather than added as a fresh `queued` task.

### AT-04 — `bulk_suppress_by_hash` via shell

```bash
python - <<'EOF'
from pathlib import Path
from legacy_modernizer.backlog.json_store import JsonBacklogStore
store = JsonBacklogStore(Path("data/processed/backlog.json"))
n = store.bulk_suppress_by_hash({"<some_hash>"})
print(f"suppressed {n}")
EOF
```
**Expected:** Prints count; reloading backlog shows affected tasks as `suppressed`.

---

## Definition of Done

- [ ] `BacklogTask.status` Literal includes `"already_fixed"` and `"suppressed"`
- [ ] `merge_tasks` builds `hash_status` index and applies dedup pre-pass
- [ ] Duplicate `queued`/`in_progress` findings suppressed (not written) with log line
- [ ] Findings matching `done`/`blocked` task written as `already_fixed`
- [ ] `bulk_suppress_by_hash` helper implemented and tested
- [ ] `GET /repos/{repo_id}/fixed-findings` endpoint returns only `already_fixed` tasks
- [ ] `FixedFindingsPanel` renders in Analysis tab (collapsible, read-only)
- [ ] TypeScript `BacklogTask.status` union updated in `schemas.ts`
- [ ] All 10 unit tests pass
- [ ] All 3 integration tests pass
- [ ] AT-01 through AT-04 signed off manually
- [ ] Existing backlog files with old status values continue to load without error
- [ ] `ruff check src tests` passes with no new violations
- [ ] `make lint` (ESLint) passes on the frontend changes

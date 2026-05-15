# Batch Accept / Reject — Validation

**Ref:** `requirements.md` (2026-05-15), `plan.md` (2026-05-15)

---

## Unit Tests

### `JsonBacklogStore.bulk_update_status`

| Test name | Setup | Expected |
|---|---|---|
| `test_bulk_reject_queued_tasks` | Backlog with 3 `queued` tasks; call `bulk_update_status(["id1","id2"], "rejected", guard_statuses={"queued"})` | 2 tasks set to `rejected`; id3 unchanged; file written; return value 2 |
| `test_bulk_reject_skips_in_progress` | Backlog has 1 `queued` and 1 `in_progress` with ids in the call set | Only `queued` task updated; `in_progress` unchanged |
| `test_bulk_accept_re_queues_rejected` | Backlog with 2 `rejected` tasks; call `bulk_update_status([...], "queued", guard_statuses={"rejected"})` | Both tasks set to `queued` |
| `test_bulk_update_no_matching_ids` | Backlog has tasks with different IDs; call `bulk_update_status(["nonexistent"], "rejected")` | Returns 0; file not written |
| `test_bulk_update_without_guard_skips_no_status` | No `guard_statuses`; any status task in the ID set | All matching tasks updated regardless of current status |
| `test_rejected_status_literal_valid` | `BacklogTask(task_id="x", status="rejected")` | No `ValidationError` |

### Schema

| Test name | Setup | Expected |
|---|---|---|
| `test_batch_findings_action_schema_accept` | `BatchFindingsAction(action="accept", task_ids=["a"])` | Parses without error |
| `test_batch_findings_action_schema_reject` | `BatchFindingsAction(action="reject", task_ids=["a","b"])` | Parses without error |
| `test_batch_findings_action_empty_task_ids` | `BatchFindingsAction(action="reject", task_ids=[])` | `ValidationError` (min_length=1) |
| `test_batch_findings_action_invalid_action` | `BatchFindingsAction(action="approve", task_ids=["a"])` | `ValidationError` |

---

## Integration Tests (`tests/test_batch_accept_reject.py`)

| Test name | Description |
|---|---|
| `test_post_batch_reject_via_api` | Seed backlog with 3 `queued` tasks; call `POST /api/repos/{id}/findings/batch` with `action=reject` and 2 IDs via FastAPI `TestClient`; assert response `{"updated": 2, "action": "reject"}`; reload backlog and confirm statuses |
| `test_post_batch_accept_via_api` | Seed backlog with 2 `rejected` tasks; call `POST` with `action=accept`; assert both re-queued |
| `test_post_batch_404_unknown_repo` | Call endpoint with unknown repo ID | Response 404 |
| `test_post_batch_rejects_in_progress_guard` | Seed 1 `queued` + 1 `in_progress`; `POST` `action=reject` both IDs | `updated == 1`; `in_progress` task unchanged |
| `test_worker_does_not_pick_rejected` | Seed backlog with 1 `rejected` and 1 `queued` task; call the worker pick logic (mocked graph); assert only `queued` task is picked |

---

## Manual Acceptance Tests

### AT-01 — Reject a group of findings from the Analysis tab

1. Run discovery on a test repo until findings appear on the Analysis tab.
2. Check 3 finding cards using the new checkboxes.
3. Click **Reject**.
4. **Expected:**
   - The action toolbar disappears.
   - The 3 selected tasks disappear from the Board tab (status `rejected`).
   - `backlog.json` shows those tasks with `"status": "rejected"`.

### AT-02 — Accept re-queues rejected findings

1. From the same test as AT-01, navigate to the Board tab.
2. If the Board has a "Rejected" filter, switch to it (or look at raw JSON).
3. Return to Analysis tab; select the same 3 tasks.
4. Click **Accept**.
5. **Expected:** Tasks return to `queued` on the Board; `backlog.json` updated.

### AT-03 — In-progress tasks are protected

1. Manually set a task status to `in_progress` in `backlog.json`.
2. Select that task in the Analysis tab alongside a `queued` task.
3. Click **Reject**.
4. **Expected:** Only the `queued` task is rejected; the `in_progress` task is unchanged.
   API response shows `updated: 1`.

### AT-04 — Select-all checkbox

1. Open the Analysis tab with at least 5 selectable findings.
2. Click the select-all checkbox at the top.
3. **Expected:** All selectable task checkboxes become checked; count in toolbar shows
   correct total.
4. Click select-all again.
5. **Expected:** All checkboxes unchecked; toolbar disappears.

### AT-05 — Worker does not process rejected tasks

1. Reject several tasks.
2. Trigger a Worker run (via the UI or `POST /api/repos/{id}/worker`).
3. **Expected:** Worker log shows no `rejected` tasks picked; only `queued` tasks processed.

---

## Definition of Done

- [ ] `"rejected"` added to `BacklogTask.status` Literal
- [ ] `bulk_update_status(task_ids, new_status, guard_statuses)` implemented and tested
- [ ] `BatchFindingsAction` Pydantic schema with `action` and `task_ids` validation
- [ ] `POST /api/repos/{repo_id}/findings/batch` returns `{"updated": n, "action": ...}`
- [ ] Endpoint guards `in_progress`/`done` tasks from being overwritten by `reject`
- [ ] Worker pick node confirmed to exclude `rejected` tasks (comment added)
- [ ] `batchFindingsAction` fetch helper in `client.ts`
- [ ] `"rejected"` added to TypeScript `BacklogTask.status` union
- [ ] Multi-select checkboxes render on finding cards in Analysis tab
- [ ] Sticky action toolbar with Accept/Reject/Clear shown when items selected
- [ ] Select-all checkbox at list header works bidirectionally
- [ ] Successful action invalidates `backlog-board` query (Board tab refreshes)
- [ ] All 10 unit tests pass (`pytest tests/ -v`)
- [ ] All 5 integration tests pass
- [ ] AT-01 through AT-05 signed off manually
- [ ] `ruff check src tests` passes with no new violations
- [ ] `make lint` (ESLint) passes; no new TypeScript errors

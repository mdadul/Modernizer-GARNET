# Priority Scoring UI — Validation

**Ref:** `requirements.md` (2026-05-15), `plan.md` (2026-05-15)

---

## Unit Tests

| Test name | Setup | Expected |
|---|---|---|
| `test_findings_to_tasks_populates_priority_components` | Call `findings_to_tasks` with one `Finding(severity="error")` and a matching `PatternSpec(priority=30)` | Task `priority_components` is `{"severity": "error", "blast_radius": None, "pattern_weight": 30}` |
| `test_priority_components_severity_matches_finding` | `Finding(severity="info")`, any pattern | `priority_components["severity"] == "info"` |
| `test_priority_components_blast_radius_default_none` | Same as above | `priority_components["blast_radius"] is None` |
| `test_priority_components_pattern_weight_from_spec` | `PatternSpec(priority=55)` | `priority_components["pattern_weight"] == 55` |
| `test_priority_components_default_weight_no_spec` | `Finding` whose `pattern_id` has no matching `PatternSpec` in profile | `priority_components["pattern_weight"] == 100` (default from `pmap.get(f.pattern_id, 100)`) |
| `test_priority_components_preserved_after_model_dump` | Construct `BacklogTask(priority_components={"severity":"warning",...})`, call `model_dump(mode="json")`, deserialise back | Round-trip produces identical `priority_components` dict |
| `test_backlog_task_default_empty_components` | `BacklogTask(task_id="x")` | `priority_components == {}` |
| `test_worker_impact_gate_backfills_blast_radius` | Build a minimal worker state dict with a task that has `priority_components={"blast_radius": None}`; call `_node_impact_gate` (or the equivalent node function) with a mocked `impact_for_task` returning `blast_radius=7` | Returned state has `task.priority_components["blast_radius"] == 7` |

---

## Integration Tests

| Test name | Description |
|---|---|
| `test_backlog_board_api_includes_priority_components` | Seed `backlog.json` with a task that has `priority_components` set; call `GET /repos/{id}/backlog-board` via FastAPI `TestClient`; assert the response task includes `priority_components` with expected keys |
| `test_findings_to_tasks_then_merge_preserves_components` | `findings_to_tasks` → `merge_tasks` → reload from file → assert `priority_components` persisted on disk |

---

## Manual Acceptance Tests

### AT-01 — Tooltip appears on Board task cards

1. Open the Board tab with at least one task in `queued` or `done` status.
2. Hover over the priority badge (`high`, `medium`, or `low`).
3. **Expected:** A tooltip appears showing three rows: Severity, Blast radius, Pattern weight.
   Values are not all `—` for tasks created after this feature ships.

### AT-02 — Old tasks show `—` gracefully

1. Retain a `backlog.json` that was created before this feature (no `priority_components`
   key on tasks).
2. Open the Board tab.
3. **Expected:** Priority badge still renders; tooltip shows `—` for all three rows without
   a JavaScript error.

### AT-03 — Blast radius updated after worker run

1. Select a task with `blast_radius: null` in the raw JSON.
2. Trigger a Worker run for that task (or inspect the in-memory state via LangSmith).
3. **Expected:** After the impact gate node runs, `priority_components.blast_radius` is set
   to a non-null integer and persisted to `backlog.json`.

### AT-04 — Pattern weight reflects profile YAML

1. Change a `PatternSpec.priority` in the profile YAML (e.g. from `60` to `25`).
2. Run a new discovery cycle.
3. **Expected:** New tasks for that pattern have `priority_components.pattern_weight == 25`.

---

## Definition of Done

- [ ] `priority_components: dict` field added to `BacklogTask` with `default_factory=dict`
- [ ] `findings_to_tasks` populates `severity`, `blast_radius=None`, `pattern_weight`
- [ ] Worker `_node_impact_gate` back-fills `blast_radius` via `model_copy`
- [ ] `BacklogTask.model_dump(mode="json")` includes `priority_components`
- [ ] TypeScript `BacklogTask` type in `schemas.ts` includes `priority_components?`
- [ ] `PriorityBadge` component renders shadcn `Tooltip` with 3-row breakdown
- [ ] Tooltip renders `—` gracefully when keys are absent (old backlog tasks)
- [ ] All 8 unit tests pass (`pytest tests/ -v`)
- [ ] All 2 integration tests pass
- [ ] AT-01 through AT-04 signed off manually
- [ ] `ruff check src tests` passes
- [ ] `make lint` (ESLint) passes
- [ ] No new TypeScript `any` casts introduced

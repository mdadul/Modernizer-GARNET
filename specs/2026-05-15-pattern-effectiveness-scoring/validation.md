# Validation Plan: Pattern Effectiveness Scoring

See feature spec: `requirements.md`
See implementation plan: `plan.md`

---

## Unit Tests

### `tests/test_effectiveness.py`

All tests use in-memory `tmp_path` JSONL fixtures; no Bedrock calls.

#### Score computation

| Test | Setup | Expected |
|---|---|---|
| `test_empty_file_returns_empty` | `runs_path` does not exist | `{}` returned, no error |
| `test_single_go_run` | 1 `WorkerRunRecord` with `outcome="done"`, `pr_url="https://..."`, `pattern_id="p1"` | `go_rate=1.0`, `badge="grey"` (below `min_runs=5`) |
| `test_below_min_runs_is_grey` | 4 GO runs for `"p1"` | `badge="grey"` |
| `test_at_min_runs_gets_colour` | 5 GO runs for `"p1"` | `badge="green"`, `go_rate=1.0` |
| `test_no_go_outcomes` | 5 runs: `outcome="no_go"` | `go_rate=0.0`, `badge="red"` |
| `test_mixed_rates_badge_green` | 8 GO + 2 NO-GO | `go_rate=0.8`, `badge="green"` |
| `test_mixed_rates_badge_yellow` | 6 GO + 4 NO-GO out of 10 | `go_rate=0.6`, `badge="yellow"` |
| `test_mixed_rates_badge_red` | 3 GO + 7 NO-GO out of 10 | `go_rate=0.3`, `badge="red"` |
| `test_records_without_pattern_id_ignored` | 5 runs with `pattern_id=None` | `{}` returned |
| `test_multiple_patterns_independently_scored` | 5 runs for `"p1"` (all GO) + 5 runs for `"p2"` (all NO-GO) | Two entries; `"p1"` green, `"p2"` red |
| `test_last_run_at_is_most_recent` | 3 runs for `"p1"` with `started_at` values spread over 3 days | `last_run_at` equals latest timestamp |
| `test_malformed_json_line_skipped` | JSONL with one corrupted line between valid lines | Corrupted line silently skipped; valid counts intact |
| `test_empty_pattern_id_string_treated_as_none` | `pattern_id=""` on `WorkerRunRecord` | Record excluded from scoring |

#### `_outcome_is_go` helper

| Test | Input | Expected return |
|---|---|---|
| `test_outcome_done_with_pr` | `outcome="done"`, `pr_url="https://..."` | `True` |
| `test_outcome_done_without_pr` | `outcome="done"`, `pr_url=None` | `True` |
| `test_outcome_no_go` | `outcome="no_go"` | `False` |
| `test_outcome_error` | `outcome="error"` | `False` |
| `test_outcome_blocked` | `outcome="blocked"` | `False` |
| `test_outcome_unknown` | `outcome="unknown_future_value"` | `None` |

---

### `tests/test_worker_run_record.py` (additions)

| Test | Expected |
|---|---|
| `test_worker_run_record_pattern_id_defaults_none` | `WorkerRunRecord(run_id="r", task_id="t", started_at="...", outcome="done").pattern_id is None` |
| `test_old_jsonl_line_loads_without_pattern_id` | JSON string without `pattern_id` key validates to `WorkerRunRecord` with `pattern_id=None` |

---

### `tests/test_repos_api.py` (additions)

| Test | Setup | Expected |
|---|---|---|
| `test_effectiveness_endpoint_empty_file` | Repo exists; `runs_log_path` points to non-existent file | `GET /api/dashboard/repos/{id}/patterns/effectiveness` → `200 []` |
| `test_effectiveness_endpoint_returns_sorted` | JSONL with 2 patterns; `"p2"` has lower `go_rate` | Response list has `"p2"` first |
| `test_effectiveness_endpoint_404_unknown_repo` | `repo_id` not in store | `404` |

---

## Integration Tests

| Test | Steps | Expected |
|---|---|---|
| `test_full_worker_run_stores_pattern_id` | Run `run_worker()` with a fixture task where `task.pattern_id = "test_pattern"`; mock Bedrock | `worker_runs.jsonl` line has `"pattern_id": "test_pattern"` |
| `test_effectiveness_reflects_real_run` | Write 5 GO run records for `"p1"` to JSONL; call `compute_effectiveness` | `PatternEffectivenessRecord` with `badge="green"` returned |

---

## Manual Acceptance Tests

### AT-01: Badge renders for a pattern with sufficient runs
1. Ensure `worker_runs.jsonl` has ≥ 5 completed runs for at least one `pattern_id`.
2. Open the Patterns tab in the React UI.
3. **Pass:** `PatternEffectivenessPanel` table appears; the pattern row shows a coloured
   badge matching the computed `go_rate` (Green ≥ 75 %, Yellow 40–74 %, Red < 40 %).

### AT-02: Grey badge when insufficient runs
1. Use a pattern with < 5 runs in `worker_runs.jsonl`.
2. Open the Patterns tab.
3. **Pass:** Badge is grey; tooltip or column shows `total_runs` < `min_runs`.

### AT-03: Table sorts lowest-scoring first
1. Ensure 2+ patterns exist with different GO rates.
2. Open the Patterns tab.
3. **Pass:** The pattern with the lowest `go_rate` appears at the top of the
   effectiveness table.

### AT-04: Panel refreshes after a job completes
1. Open the Patterns tab; note current counts.
2. Run a worker job; wait for `type: "done"` SSE event.
3. **Pass:** Panel re-fetches automatically; updated counts appear without page reload.

### AT-05: New repo with no run history shows empty panel
1. Register a fresh repo with no `worker_runs.jsonl`.
2. Open the Patterns tab.
3. **Pass:** Panel renders with an empty state message ("No run history yet"); no errors
   in browser console.

### AT-06: `min_runs` config respected
1. Set `subagents.pattern_effectiveness_min_runs: 10` in `profile.yaml`.
2. Ensure a pattern has 7 GO runs.
3. Open the Patterns tab.
4. **Pass:** Badge is grey despite having > 5 runs (threshold is now 10).

---

## Definition of Done

- [ ] All unit tests in `tests/test_effectiveness.py` pass (`pytest tests/test_effectiveness.py -v`)
- [ ] Full test suite passes (`pytest tests/`)
- [ ] `WorkerRunRecord.pattern_id` is present in JSONL output after a real (or dry-run) worker pass
- [ ] `GET /api/dashboard/repos/{repo_id}/patterns/effectiveness` returns correct JSON
- [ ] AT-01 through AT-06 pass manually
- [ ] `PatternEffectivenessPanel` renders without console errors on an empty repo
- [ ] `SubagentConfig.pattern_effectiveness_min_runs` is documented in `data/profiles/example-php.yaml`

---

## Production Readiness Checklist

### Backward compatibility
- `WorkerRunRecord` with no `pattern_id` field in existing JSONL must deserialise without
  error — covered by `test_old_jsonl_line_loads_without_pattern_id`.
- Repos with no `worker_runs.jsonl` must return `[]` from the endpoint — covered by
  `test_effectiveness_endpoint_empty_file`.

### Performance
- `compute_effectiveness` reads the entire JSONL on each request. Verify that for a file
  with 10 000 lines the endpoint returns within 500 ms on the CI host:
  ```bash
  python -c "
  from pathlib import Path
  from legacy_modernizer.services.effectiveness import compute_effectiveness
  import time; t=time.time()
  compute_effectiveness(Path('data/processed/worker_runs.jsonl'))
  print(f'{(time.time()-t)*1000:.0f}ms')
  "
  ```
  If over 500 ms, add an in-memory LRU cache keyed on `(runs_path, mtime)`.

### Type safety
```bash
mypy src/legacy_modernizer/services/effectiveness.py
mypy src/legacy_modernizer/api/routes/repos.py
```

### Dead code / leakage
```bash
grep -r "PatternEffectivenessRecord" src/   # must appear only in models.py + effectiveness.py + routes/repos.py
grep -r "compute_effectiveness" src/         # must appear only in effectiveness.py + routes/repos.py
```

### Security
- The endpoint resolves `runs_path` through `resolve_allowed_path` — confirm this path
  validation is not bypassed (same pattern as the existing `GET /api/dashboard/repos` routes).
- `worker_runs.jsonl` may contain `pr_url` values; these are returned as-is in the response.
  Confirm no PII or secrets (token fragments) appear in `pr_url` values before enabling
  public/unauthenticated access.

# Validation Plan: Profile Diff PRs

See feature spec: `requirements.md`
See implementation plan: `plan.md`

---

## Unit Tests

### `tests/test_stale_pattern_detector.py`

All tests use `tmp_path` JSONL fixtures; no Bedrock or `gh` calls.

#### `detect_stale_patterns` logic

| Test | Setup | Expected |
|---|---|---|
| `test_no_file_returns_empty` | `runs_path` does not exist | `[]` |
| `test_fewer_records_than_consecutive_returns_empty` | 2 `DiscoveryRunRecord` entries; `consecutive_runs=3` | `[]` |
| `test_exactly_consecutive_records_trigger` | 3 consecutive records all with `finding_counts={}` for `"p1"`; `consecutive_runs=3` | `["p1"]` |
| `test_pattern_not_stale_when_recent_has_findings` | 3 records; first 2 have `count=0` for `"p1"`, third has `count=5` | `[]` |
| `test_multiple_stale_patterns_returned` | 3 records; `"p1"` and `"p2"` both zero | `["p1", "p2"]` (sorted) |
| `test_partial_staleness_not_triggered` | 3 records; only 2 of 3 have `count=0` for `"p1"` | `[]` |
| `test_threshold_respected` | `threshold_count=2`; pattern has counts `[1, 2, 2]` for 3 records | `["p1"]` stale |
| `test_threshold_boundary` | Counts `[1, 2, 3]`; `threshold_count=2` | `[]` (third run has `count=3 > 2`) |
| `test_non_discovery_lines_ignored` | JSONL mix of `WorkerRunRecord` + `DiscoveryRunRecord` | Only `DiscoveryRunRecord` lines counted |
| `test_absent_pattern_treated_as_zero` | Pattern `"p1"` absent from `finding_counts` in 3 records | Treated as `count=0`; returned as stale |
| `test_records_sorted_by_started_at` | Records written out of chronological order | Detection uses chronological order (latest 3 are correct) |
| `test_malformed_jsonl_skipped` | One corrupted line | Corrupted line skipped; valid records used |
| `test_consecutive_runs_zero_raises_empty` | `consecutive_runs=0` | `[]` |

---

### `tests/test_profile_diff_pr.py`

Mock `subprocess.run` and `invoke_llm_text`; no real `gh` calls.

#### `open_profile_diff_pr` logic

| Test | Setup | Expected |
|---|---|---|
| `test_empty_profile_repo_raises` | `profile_diff_prs_profile_repo=""` | `ValueError` raised |
| `test_dry_run_returns_none` | `dry_run=True` | `None` returned; `subprocess.run` not called |
| `test_dry_run_logs_body` | `dry_run=True`; capture logger | Log contains PR title and stale pattern IDs |
| `test_gh_command_constructed_correctly` | Mock `subprocess.run` → `returncode=0`, `stdout="https://github.com/org/repo/pull/42"` | `subprocess.run` called with `["gh", "pr", "create", "--repo", "org/profiles", ...]` |
| `test_pr_url_returned` | Mock `subprocess.run` → `returncode=0`, `stdout="https://..."` | URL string returned |
| `test_gh_failure_raises_runtime_error` | Mock `subprocess.run` → `returncode=1`, `stderr="error msg"` | `RuntimeError` raised with message |
| `test_pr_body_contains_stale_ids` | `stale_ids=["p1", "p2"]`; dry_run=True | Log body contains `` `p1` `` and `` `p2` `` |
| `test_pr_title_contains_profile_name` | `profile.name="my-service"`; dry_run=True | PR title contains `"my-service"` |
| `test_llm_prose_not_called_in_dry_run` | `dry_run=True` | `invoke_llm_text` not called |
| `test_counts_per_pattern_appears_in_evidence_table` | `counts_per_pattern={"p1": [0, 0, 0]}`; dry_run=True | Log body contains `"p1"` and three `0` values |

---

### `tests/test_discovery.py` (additions)

| Test | Setup | Expected |
|---|---|---|
| `test_discovery_appends_discovery_run_record` | Run `run_discover()` with fixture repo; mock scan | `worker_runs.jsonl` contains a line with `"type": "discovery_run"` |
| `test_discovery_run_record_finding_counts` | Scan produces 3 findings for `"p1"`, 1 for `"p2"` | `DiscoveryRunRecord.finding_counts == {"p1": 3, "p2": 1}` |
| `test_profile_diff_pr_not_called_when_disabled` | `profile_diff_prs_enabled=False` | `open_profile_diff_pr` not called |
| `test_profile_diff_pr_not_called_in_dry_run` | `profile_diff_prs_enabled=True`, `dry_run=True` | `open_profile_diff_pr` not called |
| `test_profile_diff_pr_called_when_stale` | `profile_diff_prs_enabled=True`; mock detector returns `["p1"]` | `open_profile_diff_pr` called once with `stale_ids=["p1"]` |

---

## Integration Tests

| Test | Steps | Expected |
|---|---|---|
| `test_stale_detection_after_three_runs` | Write 3 `DiscoveryRunRecord` lines with `finding_counts={}` for `"p1"`; call `detect_stale_patterns(runs_path, threshold_count=0, consecutive_runs=3)` | Returns `["p1"]` |
| `test_discovery_run_record_roundtrip` | Append `DiscoveryRunRecord` via `JsonBacklogStore.append_run`; read back JSONL | Deserialises correctly; `type == "discovery_run"` |
| `test_full_discovery_writes_record_and_detects_stale` | 3 prior discovery records with zero counts; run `run_discover()`; mock `open_profile_diff_pr` | `open_profile_diff_pr` called; its return URL in summary event |

---

## Manual Acceptance Tests

### AT-01: Feature disabled by default — no PR opened
1. Run three discovery cycles on a repo where a pattern matches nothing.
2. Verify `profile.subagents.profile_diff_prs_enabled` is `false` (default).
3. **Pass:** No `gh pr create` is executed; `worker_runs.jsonl` contains 3
   `DiscoveryRunRecord` lines with zero counts; no PR URL in SSE events.

### AT-02: Feature enabled — PR opened after threshold
1. Set in `profile.yaml`:
   ```yaml
   subagents:
     profile_diff_prs_enabled: true
     profile_diff_prs_threshold: 0
     profile_diff_prs_consecutive_runs: 3
     profile_diff_prs_profile_repo: "myorg/modernizer-profiles"
   ```
2. Run three discovery cycles where pattern `"mysql_legacy"` produces 0 findings each.
3. **Pass:** On the third run, a draft PR is opened on `myorg/modernizer-profiles`; the
   PR body lists `mysql_legacy` and shows a 3-run evidence table; PR URL appears in the
   SSE `summary` event.

### AT-03: No PR when pattern recovers before threshold
1. Enable the feature with `consecutive_runs: 3`.
2. Run two discovery cycles with 0 findings for `"p1"`, then one cycle with 5 findings.
3. **Pass:** No PR opened; the pattern is not stale.

### AT-04: Dry run does not call `gh`
1. Set `policies.dry_run: true` or use the UI dry-run toggle.
2. Enable `profile_diff_prs_enabled: true` and run three zero-finding discovery cycles.
3. **Pass:** No `gh pr create` executed; server log shows "DRY RUN — would open PR" with
   the full PR body.

### AT-05: Missing `profile_diff_prs_profile_repo` raises clear error
1. Set `profile_diff_prs_enabled: true` but leave `profile_diff_prs_profile_repo: ""`.
2. Trigger a stale detection event (3 zero-finding runs).
3. **Pass:** Server log shows `ValueError: profile_diff_prs_profile_repo must be set`;
   discovery job SSE stream includes an `"error"` event with the message; no crash.

### AT-06: PR body contains correct evidence table
1. Enable the feature; run 3 discovery cycles where `"legacy_mysql"` has counts 0, 1, 0.
   (`threshold_count: 1` to ensure all counts ≤ 1).
2. After the third cycle, check the opened PR body on GitHub.
3. **Pass:** Evidence table shows the three count values for `"legacy_mysql"`.

---

## Definition of Done

- [ ] All tests in `tests/test_stale_pattern_detector.py` pass
- [ ] All tests in `tests/test_profile_diff_pr.py` pass
- [ ] Full test suite passes (`pytest tests/`)
- [ ] `DiscoveryRunRecord` written to `worker_runs.jsonl` after each discovery cycle
- [ ] AT-01 through AT-06 pass manually
- [ ] Feature is `false` by default; existing repos unaffected
- [ ] `profile_diff_prs_enabled` and sibling fields documented in `data/profiles/example-php.yaml`

---

## Production Readiness Checklist

### Backward compatibility
- `DiscoveryRunRecord` is a new JSONL record type. Existing JSONL readers (e.g.
  `read_node_runs`, `_load_runs` in prompt_improvement.py) must skip unknown `type` values
  without error. Confirm each reader has an `obj.get("type") == "<expected>"` guard.
- `SubagentConfig` new fields all have safe defaults (`False` / `0` / `3` / `""`). Existing
  profile YAML files load without error.

### Security
- `gh pr create` is called with a user-supplied `profile_diff_prs_profile_repo` value.
  Validate that the value matches `r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"` before passing
  to subprocess to prevent command injection.
- The PR body is generated by Python string formatting and a single LLM call. The LLM
  output is treated as prose and embedded verbatim in the body. Confirm the body is not
  parsed or executed anywhere.
- `gh` must already be authenticated (`gh auth login` or `GH_TOKEN`) on the host. Do not
  store tokens in the profile YAML.

### Type safety
```bash
mypy src/legacy_modernizer/services/stale_pattern_detector.py
mypy src/legacy_modernizer/services/profile_diff_pr.py
mypy src/legacy_modernizer/graphs/discovery.py
```

### Dead code / leakage
```bash
grep -r "DiscoveryRunRecord" src/  # models.py + json_store.py + discovery.py only
grep -r "detect_stale" src/        # stale_pattern_detector.py + discovery.py only
grep -r "open_profile_diff_pr" src/ # profile_diff_pr.py + discovery.py only
```

### Resilience
- If `gh pr create` fails (network error, auth failure), the `RuntimeError` propagates to
  the discovery job's `except` block and becomes an SSE `"error"` event. The discovery
  cycle itself still completes (backlog written). Confirm via `test_gh_failure_raises_runtime_error`.
- If `detect_stale_patterns` raises unexpectedly, wrap the call in `try/except` inside
  `run_discover` and log a warning; do not abort the discovery cycle.

### Guardrail values — do not change defaults without discussion
| Field | Default | Why |
|---|---|---|
| `profile_diff_prs_enabled` | `False` | Feature requires `gh auth` and a profile repo; must be opt-in |
| `profile_diff_prs_threshold` | `0` | Exact zero is the clearest staleness signal; raise only after confirming false positives |
| `profile_diff_prs_consecutive_runs` | `3` | Avoids false-positive PRs from one-off scan misses (e.g. CI outage) |

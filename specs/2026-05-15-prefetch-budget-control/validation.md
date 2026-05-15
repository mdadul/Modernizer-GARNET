# prefetch-budget-control — Validation

**Reference:** [requirements.md](./requirements.md) | [plan.md](./plan.md)

---

## Unit Tests

| Test ID | File | Scenario | Expected |
|---|---|---|---|
| `test_empty_paths_returns_empty_block` | `tests/test_repo_prefetch.py` | `architect_paths=[]`, `snippet=""` | Returns `("", {"files_read": 0, "bytes_read": 0, "files_skipped": 0})` |
| `test_file_count_cap_enforced` | `tests/test_repo_prefetch.py` | Profile has `prefetch_max_files=2`; 5 paths provided | `files_read == 2`, `files_skipped >= 3` |
| `test_byte_cap_enforced` | `tests/test_repo_prefetch.py` | Profile has `prefetch_max_bytes=1000`; 3 files each 600 bytes | Only 1 file read (`bytes_read <= 1000`), second skipped |
| `test_stats_fields_present` | `tests/test_repo_prefetch.py` | Normal call with 2 small files | Stats dict has keys `files_read`, `bytes_read`, `files_skipped` |
| `test_rg_byte_budget_clamped` | `tests/test_repo_prefetch.py` | Byte budget nearly exhausted before rg step | `run_bounded_rg` called with `max_bytes <= remaining` |
| `test_backward_compat_defaults` | `tests/test_repo_prefetch.py` | Profile uses default `GuardrailsConfig()` | At least 50 files allowed, no premature cap |
| `test_guardrails_config_fields_exist` | `tests/test_profile.py` | Instantiate `GuardrailsConfig()` | `prefetch_max_files == 50`, `prefetch_max_bytes == 500_000` |
| `test_guardrails_config_yaml_load` | `tests/test_profile.py` | Load YAML with custom `prefetch_max_files: 10` | `profile.guardrails.prefetch_max_files == 10` |

---

## Integration Tests

| Scenario | How to Run | Expected |
|---|---|---|
| `dry_run=True` worker task with large repo | `make test-python` + fixture with 20-file architect scope | `prefetch_stats` key present in worker result dict, `files_read <= 50` |
| `prefetch_max_files=3` in test profile | Pass custom profile to `run_engineer` stub | Only 3 files appear in the engineer's user prompt prefetch block |
| `prefetch_max_bytes=5000` with oversized files | Stub `read_repo_file_for_agent` to return 3 KB strings | Second file skipped, `files_skipped >= 1` |

---

## Manual Acceptance Tests

1. Start backend (`make dev`) with a real PHP repo profile.
2. Trigger a `worker` job via the UI.
3. Open the SSE stream in the Network tab or `curl /api/jobs/{id}/stream`.
4. Confirm an event `{"type": "prefetch_usage", "files_read": N, ...}` appears for the task.
5. Set `guardrails.prefetch_max_files: 2` in the profile YAML.
6. Re-run: confirm the event shows `files_read <= 2` and the engineer prompt is not empty.
7. Confirm no regression: existing tasks without the new YAML keys still run with defaults.

---

## Definition of Done

- [ ] `prefetch_max_files` and `prefetch_max_bytes` added to `GuardrailsConfig` with defaults `50` and `500_000`.
- [ ] `build_engineer_prefetch_block` returns `(str, dict)` tuple; all call sites updated.
- [ ] File loop respects both caps; `files_skipped` count is accurate.
- [ ] `run_bounded_rg` receives clamped byte budget when aggregate cap is near.
- [ ] `prefetch_stats` propagated through `run_engineer` return dict → worker state.
- [ ] `prefetch_usage` SSE event emitted for every worker task in `iter_agent_job_events`.
- [ ] All unit tests pass (`make test-python`).
- [ ] `ruff check src tests` passes with no new violations.
- [ ] Example profile YAML documents both new fields.

---

## Production Readiness Checklist

- [ ] Default values verified as non-breaking for all known profile YAMLs in `data/profiles/`.
- [ ] `prefetch_usage` event schema documented alongside other SSE event types (add to `docs/platform-overview.md`).
- [ ] No new Bedrock API calls introduced.
- [ ] No secrets or file content included in the SSE event payload (only numeric stats).
- [ ] Logging uses existing `logger = logging.getLogger(__name__)` in `repo_prefetch.py`; no new logger created.

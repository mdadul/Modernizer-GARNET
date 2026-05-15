# patch-sanitization-metrics — Validation

**Reference:** [requirements.md](./requirements.md) | [plan.md](./plan.md)

---

## Unit Tests

| Test ID | File | Scenario | Expected |
|---|---|---|---|
| `test_no_strips_zero_ratio` | `tests/test_sanitize_metrics.py` | 3 valid changes, no guardrail violations | `lines_in=3`, `lines_out=3`, `strip_ratio=0.0` |
| `test_all_strips_full_ratio` | `tests/test_sanitize_metrics.py` | All 3 changes blocked (e.g. `.env` path) | `lines_out=0`, `strip_ratio=1.0` |
| `test_partial_strips_ratio` | `tests/test_sanitize_metrics.py` | 3 in, 2 out | `strip_ratio == round(1/3, 4)` |
| `test_high_ratio_warning_logged` | `tests/test_sanitize_metrics.py` (caplog) | strip_ratio = 0.5 | Log record at WARNING with text "high strip ratio" |
| `test_low_ratio_no_warning` | `tests/test_sanitize_metrics.py` (caplog) | strip_ratio = 0.25 | No WARNING record from sanitize |
| `test_warn_reasons_capped` | `tests/test_sanitize_metrics.py` | 20 warnings produced | `len(metrics.warn_reasons) <= 12` |
| `test_empty_input_no_division_error` | `tests/test_sanitize_metrics.py` | `changes=[]` | `strip_ratio=0.0`, no exception |
| `test_return_is_three_tuple` | `tests/test_sanitize_metrics.py` | Any valid call | `len(result) == 3` |
| `test_metrics_compute_classmethod` | `tests/test_sanitize_metrics.py` | Direct `SanitizeMetrics.compute(5, 3, [...])` | `lines_stripped=2`, `strip_ratio=0.4` |
| `test_sanitize_metrics_in_run_engineer` | `tests/test_engineer.py` (existing or new) | Stub LLM; `run_engineer` returns | Return dict contains key `"sanitize_metrics"` with `"lines_in"` key |

---

## Integration Tests

| Scenario | How to Run | Expected |
|---|---|---|
| Worker dry_run: all file changes are valid | `make test-python` with fixture | `sanitize_metrics.strip_ratio == 0.0` in worker result state |
| Worker dry_run: all file changes blocked by guardrail | Inject `.env` paths in stub engineer output | `sanitize_metrics.strip_ratio == 1.0`; WARNING in log |
| `iter_agent_job_events` yields `sanitize_metrics` event | Unit test mocking `run_worker` | Event with `type == "sanitize_metrics"` present in yielded events |

---

## Manual Acceptance Tests

1. Start backend (`make dev`) and trigger a `worker` job.
2. In the SSE stream, verify an event `{"type": "sanitize_metrics", "lines_in": N, ...}` appears.
3. Inspect the server log for the absence of "high strip ratio" WARNING on a healthy task.
4. Temporarily add a bogus blocked substring to `guardrails.blocked_path_substrings` that
   matches most engineer output paths.
5. Re-run: confirm "high strip ratio" WARNING appears in the log and the SSE event shows a
   `strip_ratio > 0.3`.
6. Remove the bogus entry; confirm the warning is gone.

---

## Definition of Done

- [ ] `SanitizeMetrics` dataclass added to `engineer.py`.
- [ ] `sanitize_engineer_file_changes` returns 3-tuple `(list, list[str], SanitizeMetrics)`.
- [ ] All three call sites in `engineer.py` unpack the 3-tuple correctly (no `ValueError` on unpack).
- [ ] `WARNING` logged when `strip_ratio > 0.3`; no log when `<= 0.3`.
- [ ] `sanitize_metrics` present in `run_engineer` return dict as a plain `dict`.
- [ ] `sanitize_metrics` SSE event emitted for each worker task in `iter_agent_job_events`.
- [ ] All unit tests pass (`make test-python`).
- [ ] `ruff check src tests` passes (ensure `from dataclasses import dataclass, field` import is clean under ruff E/F rules).
- [ ] No change to filtering behaviour — only instrumentation is added.

---

## Production Readiness Checklist

- [ ] `SanitizeMetrics.__dict__` is JSON-serialisable (all fields are `int`, `float`, or `list[str]`); no `datetime` or custom objects.
- [ ] SSE event does not include file paths or content — only numeric counts and ratio.
- [ ] `strip_ratio > 0.3` threshold is not configurable in this spec; if tuning is needed, a follow-up spec should add it to `GuardrailsConfig`.
- [ ] Existing tests that call `sanitize_engineer_file_changes` and unpack 2-tuple must be updated to 3-tuple to avoid `ValueError`; check `tests/` for existing callers.
- [ ] No new Bedrock calls introduced.

# LangSmith Trace Links — Validation

**Reference:**
- `specs/2026-05-15-langsmith-trace-links/requirements.md`
- `specs/2026-05-15-langsmith-trace-links/plan.md`

---

## Unit Tests

| Test name | File | Setup | Expected |
|---|---|---|---|
| `test_get_langsmith_run_url_returns_none_when_disabled` | `tests/test_langsmith_trace_links.py` | Monkeypatch `settings.langsmith_tracing = False` | Returns `None` |
| `test_get_langsmith_run_url_returns_none_when_no_runs` | `tests/test_langsmith_trace_links.py` | `langsmith_tracing=True`; mock `LangSmithClient.list_runs` to return `[]` | Returns `None` |
| `test_get_langsmith_run_url_returns_url_with_run_id` | `tests/test_langsmith_trace_links.py` | Mock `list_runs` to return one run with `id="abc-123"` | Returns `"https://smith.langchain.com/public/abc-123/r"` |
| `test_get_langsmith_run_url_swallows_exception` | `tests/test_langsmith_trace_links.py` | Mock `LangSmithClient` constructor to raise `RuntimeError` | Returns `None` without raising |
| `test_get_langsmith_run_url_swallows_import_error` | `tests/test_langsmith_trace_links.py` | Mock `langsmith` import to raise `ImportError` | Returns `None` without raising |
| `test_worker_summary_includes_langsmith_url` | `tests/test_langsmith_trace_links.py` | Stub `run_worker` to return `{"worker_results": [], "langsmith_url": "https://smith.langchain.com/public/x/r"}`; call `iter_agent_job_events` with `kind="worker"` | The `summary` event `data` contains `langsmith_url` |
| `test_worker_summary_langsmith_url_none_when_disabled` | `tests/test_langsmith_trace_links.py` | `langsmith_tracing=False`; run mock worker | `summary.data.langsmith_url` is `None` |
| `test_discover_summary_includes_langsmith_url` | `tests/test_langsmith_trace_links.py` | Stub `run_discover` to return `{"envelope": None, "langsmith_url": "https://smith.langchain.com/public/y/r"}`; `kind="discover"` | `summary.data.langsmith_url` matches |

---

## Integration Tests

| Test name | File | Setup | Expected |
|---|---|---|---|
| `test_dry_run_worker_summary_has_langsmith_url_key` | `tests/test_dashboard_api.py` | Run dry-run worker job; collect SSE events | The `summary` event `data` dict always has a `langsmith_url` key (value may be `None`) |
| `test_dry_run_discover_summary_has_langsmith_url_key` | `tests/test_dashboard_api.py` | Run dry-run discovery job; collect SSE events | Same as above |

---

## Manual Acceptance Tests

**AT-01 — Trace link appears when tracing is enabled**

1. Set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY=<valid key>`, and
   `LANGSMITH_PROJECT=legacy-modernizer` in `.env`.
2. Trigger a worker job via the dashboard.
3. In the terminal output panel, after the job completes, verify a
   "View LangSmith trace →" link appears.
4. Click the link; verify it opens the correct trace in LangSmith.

**AT-02 — No link shown when tracing is disabled**

1. Set `LANGSMITH_TRACING=false` in `.env`.
2. Trigger a worker job.
3. Verify the terminal panel does not show a LangSmith link.

**AT-03 — Graceful degradation on LangSmith API failure**

1. Set `LANGSMITH_TRACING=true` but use an invalid `LANGSMITH_API_KEY`.
2. Trigger a worker job.
3. Verify the job completes successfully (trace URL failure does not abort the
   job).
4. Verify `langsmith_url` in the summary event is `null` and no link is rendered.

**AT-04 — Link appears for discovery job**

1. With tracing enabled, trigger a discovery-only job.
2. Verify the terminal panel shows the LangSmith trace link after summary.

---

## Regression Checks

- `run_worker` return value change (dict instead of list) must not break
  `_count_worker_done_tasks` — verify quota delta calculation still works.
- `test_orchestration.py` tests that inspect worker results must be updated or
  remain passing depending on how `run_worker` result is handled.
- `test_agents.py` must pass unchanged (no LangSmith calls in tests).
- All 18 existing pytest tests pass (`make test-python`).

---

## Definition of Done

- [ ] `get_langsmith_run_url()` in `graphs/llm_utils.py`; returns `None` safely
- [ ] `run_worker` attaches `langsmith_url` to returned dict
- [ ] `run_discover` attaches `langsmith_url` to returned state
- [ ] All three summary event paths in `agent_jobs.py` include `langsmith_url`
- [ ] Terminal panel renders clickable link when URL is present
- [ ] Terminal panel renders nothing when URL is `None`
- [ ] All 8 unit tests pass
- [ ] Both integration tests pass
- [ ] All existing tests pass
- [ ] `ruff check src tests` passes

---

## Production Readiness Checklist

- [ ] `get_langsmith_run_url` call latency is bounded (LangSmith SDK uses HTTP;
  add a short timeout via `httpx` client config if needed)
- [ ] The `langsmith` import is guarded against `ImportError` in case the package
  is not installed in a minimal deployment
- [ ] The `langsmith_url` field is never logged at INFO level (it contains a
  public run ID that could expose trace data if logs are shared)
- [ ] Frontend link uses `rel="noopener noreferrer"` (already in plan; verify in
  code review)

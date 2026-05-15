# LangSmith Trace Links

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

When `LANGSMITH_TRACING=true` is set in the environment, LangChain automatically
creates trace records on LangSmith. However, there is no mechanism to surface the
trace URL back to the operator. To investigate a failed or slow job, an operator
must manually open the LangSmith dashboard and search by project name and
approximate time — a slow, error-prone process.

The SSE `summary` event emitted by `services/agent_jobs.py` is the natural place
to include the trace URL. It is already consumed by the frontend terminal output
and stored in `AgentJob.summary`.

---

## Goal

After each worker or discovery LLM invocation, extract the LangSmith run URL from
the `langchain_core.callbacks` tracer and include it in the SSE `summary` event
payload. Render the link in the terminal output panel so operators can jump
directly to the trace from the dashboard.

---

## Scope

### In scope

- A `get_langsmith_run_url(run_id: str | None) -> str | None` helper in
  `graphs/llm_utils.py` that retrieves the public run URL from the LangSmith
  client when tracing is enabled
- Passing the trace URL through the worker graph state key `"langsmith_url"`
- Including `langsmith_url` in the `summary` event `data` dict emitted by
  `iter_agent_job_events` in `services/agent_jobs.py`
- Rendering a clickable trace link in `web/src/features/terminal/TerminalSheet.tsx`
  when `langsmith_url` is present in the `summary` event
- Guard: when `settings.langsmith_tracing=False` or the SDK is not installed, the
  field is `null` and the UI renders nothing

### Out of scope

- Capturing trace URLs for individual subagent calls (only the top-level job
  trace URL is surfaced)
- Storing trace URLs in `worker_runs.jsonl`
- LangSmith authentication or project configuration (already handled by
  `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` env vars)

---

## Architecture Overview

### How LangSmith run URLs are obtained

When LangSmith tracing is active, `langchain_core.tracers.langchain.LangChainTracer`
records a root run. The run URL takes the form:

```
https://smith.langchain.com/public/<run_id>/r
```

or, for private projects:

```
https://smith.langchain.com/o/<org_id>/projects/p/<project_id>/r/<run_id>
```

The simplest reliable approach is to use the `langsmith` SDK's
`Client().read_run(run_id).url` after execution, or capture the `run_id` from the
tracer callback's `on_chain_end` event.

A pragmatic alternative (used here to avoid complex callback plumbing) is to
construct the URL from the `LANGSMITH_PROJECT` env var and the tracer's
`latest_run` if available:

```python
from langsmith import Client as LangSmithClient
from legacy_modernizer.core.config import settings

def get_langsmith_run_url() -> str | None:
    if not settings.langsmith_tracing:
        return None
    try:
        client = LangSmithClient()
        # The most recent project run — requires langsmith >= 0.1.0
        runs = list(client.list_runs(
            project_name=settings.langsmith_project,
            limit=1,
        ))
        if runs:
            return f"https://smith.langchain.com/public/{runs[0].id}/r"
    except Exception:
        return None
    return None
```

This is intentionally best-effort. If LangSmith is unavailable or the API key is
wrong, the function returns `None` silently.

### State threading

`run_worker` and `run_discover` return a state `dict`. After the graph completes,
call `get_langsmith_run_url()` and add the result:

```python
result = graph.invoke(initial_state)
result["langsmith_url"] = get_langsmith_run_url()
return result
```

### SSE summary event

`iter_agent_job_events` already emits:

```python
yield {
    "type": "summary",
    "message": "Worker finished.",
    "data": {"worker_results": results},
}
```

Extend to:

```python
yield {
    "type": "summary",
    "message": "Worker finished.",
    "data": {
        "worker_results": results,
        "langsmith_url": results.get("langsmith_url"),
    },
}
```

### Terminal UI rendering

`web/src/features/terminal/TerminalSheet.tsx` receives the summary event. When
`data.langsmith_url` is present:

```tsx
{summary?.data?.langsmith_url && (
  <a
    href={summary.data.langsmith_url}
    target="_blank"
    rel="noopener noreferrer"
    className="text-blue-500 underline text-sm"
  >
    View LangSmith trace →
  </a>
)}
```

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/graphs/llm_utils.py` | Add `get_langsmith_run_url()` helper |
| `src/legacy_modernizer/graphs/worker.py` | Attach `langsmith_url` to returned state |
| `src/legacy_modernizer/graphs/discovery.py` | Attach `langsmith_url` to returned state |
| `src/legacy_modernizer/services/agent_jobs.py` | Include `langsmith_url` in `summary` event data |
| `web/src/features/terminal/TerminalSheet.tsx` | Render trace link from summary event |

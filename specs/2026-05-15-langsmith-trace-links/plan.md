# LangSmith Trace Links — Implementation Plan

**Reference:** `specs/2026-05-15-langsmith-trace-links/requirements.md`

---

## Step 1 — Add `get_langsmith_run_url` to `graphs/llm_utils.py`

Add at the bottom of the file, after the existing helpers:

```python
def get_langsmith_run_url() -> str | None:
    """Return the URL of the most recent LangSmith run for the configured project.

    Returns ``None`` when tracing is disabled, the langsmith package is absent,
    or the API is unreachable.  Never raises.
    """
    from legacy_modernizer.core.config import settings  # local to avoid circular import

    if not settings.langsmith_tracing:
        return None
    try:
        from langsmith import Client as LangSmithClient  # noqa: PLC0415

        client = LangSmithClient()
        project = settings.langsmith_project or "legacy-modernizer"
        runs = list(client.list_runs(project_name=project, limit=1))
        if not runs:
            return None
        run_id = str(runs[0].id)
        return f"https://smith.langchain.com/public/{run_id}/r"
    except Exception:  # noqa: BLE001
        logger.debug("get_langsmith_run_url failed", exc_info=True)
        return None
```

Notes:
- `langsmith` is already in the dependency tree (imported in `llm_utils.py` via
  the `@traceable` decorator).
- Using `list_runs(limit=1)` fetches the most recently created run, which will be
  the top-level graph run that just completed.
- The `except Exception` swallows all errors intentionally — trace links are
  best-effort.

---

## Step 2 — Attach `langsmith_url` in `run_worker` (`graphs/worker.py`)

Locate `run_worker` (bottom of `worker.py`). After the graph invoke returns:

**Before:**
```python
    final_state = app.invoke(initial_state, config=...)
    return final_state.get("results", [])
```

**After:**
```python
    from legacy_modernizer.graphs.llm_utils import get_langsmith_run_url

    final_state = app.invoke(initial_state, config=...)
    results = final_state.get("results", [])
    # Attach trace URL so the caller can surface it in SSE
    url = get_langsmith_run_url()
    if isinstance(results, list):
        # Return dict to carry the URL alongside results
        return {"worker_results": results, "langsmith_url": url}
    return results
```

Note: the return type change from `list` to `dict` requires updating the caller
in `agent_jobs.py` (see Step 4) and the `_count_worker_done_tasks` helper.

---

## Step 3 — Attach `langsmith_url` in `run_discover` (`graphs/discovery.py`)

Locate `run_discover`. After the graph invoke:

```python
    from legacy_modernizer.graphs.llm_utils import get_langsmith_run_url

    out = app.invoke(initial_state, config=...)
    out["langsmith_url"] = get_langsmith_run_url()
    return out
```

`run_discover` already returns `dict` (the full state), so this is an additive
field with no signature change.

---

## Step 4 — Include `langsmith_url` in SSE summary events (`services/agent_jobs.py`)

### 4a. Update worker result handling

The `run_worker` return is now a `dict`. Update `_count_worker_done_tasks` if
needed, and update the summary yield:

```python
# worker-only kind
results = run_worker(...)
worker_list = results.get("worker_results", results) if isinstance(results, dict) else results
yield {
    "type": "summary",
    "message": "Worker finished.",
    "data": {
        "worker_results": worker_list,
        "langsmith_url": results.get("langsmith_url") if isinstance(results, dict) else None,
    },
}
```

### 4b. Update discover-only kind

```python
d_out = run_discover(...)
yield {
    "type": "summary",
    "message": f"Discovery finished. {n_tasks} task(s) merged into backlog envelope.",
    "data": {
        "tasks": n_tasks,
        "backlog": str(backlog_path),
        "langsmith_url": d_out.get("langsmith_url"),
    },
}
```

### 4c. Update run_cycle kind

Include `langsmith_url` from the worker result dict in the final summary:

```python
yield {
    "type": "summary",
    "message": "Run cycle finished (discover + worker).",
    "data": {
        "discover_tasks": n_tasks,
        "worker_results": worker_list,
        "backlog": str(backlog_path),
        "langsmith_url": results.get("langsmith_url") if isinstance(results, dict) else None,
    },
}
```

---

## Step 5 — Frontend rendering (`web/src/features/terminal/TerminalSheet.tsx`)

Locate the section that renders the `summary` event. Add below the existing
summary message display:

```tsx
{summary?.data?.langsmith_url && (
  <div className="mt-2">
    <a
      href={summary.data.langsmith_url as string}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1 text-sm text-blue-500 hover:text-blue-700 underline"
    >
      <ExternalLinkIcon className="h-3 w-3" />
      View LangSmith trace
    </a>
  </div>
)}
```

Import `ExternalLinkIcon` from `lucide-react` (already a dependency via
`shadcn/ui`).

---

## Implementation Order Summary

1. `graphs/llm_utils.py` — add `get_langsmith_run_url`
2. `graphs/worker.py` — attach URL to returned dict
3. `graphs/discovery.py` — attach URL to returned state
4. `services/agent_jobs.py` — propagate URL into all summary events
5. `web/src/features/terminal/TerminalSheet.tsx` — render link

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/graphs/llm_utils.py` | Modify |
| `src/legacy_modernizer/graphs/worker.py` | Modify |
| `src/legacy_modernizer/graphs/discovery.py` | Modify |
| `src/legacy_modernizer/services/agent_jobs.py` | Modify |
| `web/src/features/terminal/TerminalSheet.tsx` | Modify |

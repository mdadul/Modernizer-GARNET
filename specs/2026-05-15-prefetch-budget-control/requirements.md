# prefetch-budget-control

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

`build_engineer_prefetch_block` in `graphs/repo_prefetch.py` controls how many files and how
many characters it fetches before each Engineer call, but the only knobs today live inside the
function itself:

- `max_chars` is derived from `guardrails.engineer_prefetch_max_chars` (character count).
- The file loop iterates up to a hard-coded `architect_paths[:16]` ceiling.
- `run_bounded_rg` applies an internal byte cap calculated from remaining char budget.

There is no way to cap the **number of files** prefetched or the **raw byte volume** read from
disk without touching source code. On large monorepos or PHP codebases with huge source files,
the prefetch step silently reads hundreds of kilobytes and exhausts the `max_tool_calls_per_task`
budget before the Engineer has started, leading to context-truncated or empty patches.

Additionally, operators have no visibility into how much prefetch budget was consumed per run;
the SSE job event stream carries no prefetch telemetry.

---

## Goal

1. Expose two new fields in `GuardrailsConfig`:
   - `prefetch_max_files: int` — maximum distinct files read during one prefetch call.
   - `prefetch_max_bytes: int` — maximum aggregate UTF-8 bytes read during one prefetch call.
2. Enforce both limits inside `build_engineer_prefetch_block` (and transitively
   `run_bounded_rg`).
3. Emit a `prefetch_usage` SSE event after each prefetch call so the frontend and log consumers
   can observe budget consumption without grepping server logs.

---

## Scope

### In Scope

- Adding `prefetch_max_files` and `prefetch_max_bytes` to `GuardrailsConfig` in `profile.py`.
- Enforcing both limits in `build_engineer_prefetch_block` in `graphs/repo_prefetch.py`.
- Passing `prefetch_stats` out of `run_engineer` in `graphs/subagents/engineer.py` so that
  callers can surface it.
- Adding a `prefetch_usage` event type to the SSE stream in `services/agent_jobs.py` (emitted
  once per worker task via `AgentJob.append_event`).
- Unit tests for limit enforcement.
- Updating `data/profiles/example-php.yaml` with the new fields commented out.

### Out of Scope

- Changing how the character-based budget (`engineer_prefetch_max_chars`) works; it stays as-is.
- Prefetch for subagents other than Engineer (Planner/Analyst/Architect use different context
  paths).
- Persistent storage of per-run prefetch stats.
- Dashboard UI changes beyond the existing SSE event display.

---

## Architecture Overview

### New Profile Fields

```python
# src/legacy_modernizer/profile.py — GuardrailsConfig
prefetch_max_files: int = 50
"""Max distinct files read during one Engineer prefetch call."""
prefetch_max_bytes: int = 500_000
"""Max aggregate UTF-8 bytes read across all prefetch file reads."""
```

Both defaults are generous enough to be backward-compatible (current hard-coded ceiling is 16
files via `architect_paths[:16]`, so `50` is clearly larger and will not silently tighten
existing configs unless operators set it lower intentionally).

### Enforcement in `repo_prefetch.py`

`build_engineer_prefetch_block` already accumulates `used` (chars) and `calls` (tool-budget
slots). A parallel `bytes_read` accumulator is added:

```python
bytes_read = 0
max_pf_files = max(1, profile.guardrails.prefetch_max_files)
max_pf_bytes = max(4096, profile.guardrails.prefetch_max_bytes)

for rel in architect_paths[:max_pf_files]:
    ...
    body = read_repo_file_for_agent(...)
    body_bytes = len(body.encode("utf-8"))
    if bytes_read + body_bytes > max_pf_bytes:
        break
    bytes_read += body_bytes
    add_block(...)
```

`run_bounded_rg` already has its own `max_bytes` parameter; callers pass
`min(max_bytes, max_pf_bytes - bytes_read)` so the rg step respects the aggregate cap too.

The function returns a `(str, dict)` tuple where the second element is the stats dict:

```python
{"files_read": int, "bytes_read": int, "files_skipped": int}
```

Callers that only need the block can unpack `block, _ = build_engineer_prefetch_block(...)`.

### SSE Event

`run_engineer` already lives in the worker pipeline thread. After calling
`build_engineer_prefetch_block`, it can't directly write to the SSE buffer (it has no reference
to `AgentJob`). Instead, the stats dict is threaded through the engineer return value under the
key `prefetch_stats`. `_supervisor_node` and `_engineer_node` in `worker.py` merge this into
state, and `iter_agent_job_events` emits it as:

```python
{"type": "prefetch_usage", "files_read": 12, "bytes_read": 48300, "files_skipped": 2}
```

This event is emitted once per task inside the `worker` or `run_cycle` code path, after
`run_worker` returns, by inspecting `worker_results[i].get("prefetch_stats")`.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/profile.py` | Add `prefetch_max_files`, `prefetch_max_bytes` to `GuardrailsConfig` |
| `src/legacy_modernizer/graphs/repo_prefetch.py` | Enforce both limits; return stats tuple |
| `src/legacy_modernizer/graphs/subagents/engineer.py` | Unpack stats; include in return dict |
| `src/legacy_modernizer/graphs/worker.py` | Merge `prefetch_stats` into state |
| `src/legacy_modernizer/services/agent_jobs.py` | Emit `prefetch_usage` SSE event |
| `data/profiles/example-php.yaml` | Document new fields |
| `tests/test_repo_prefetch.py` | New unit tests |

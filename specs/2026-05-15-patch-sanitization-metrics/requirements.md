# patch-sanitization-metrics

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

`sanitize_engineer_file_changes` in `graphs/subagents/engineer.py` is the final safety gate
before file changes reach `_apply_and_pr`. It drops entries for:

- unsafe/traversal paths
- guardrail-blocked paths (`blocked_path_substrings`)
- paths outside the `write_glob_allowlist`
- paths outside the Architect's `files_to_touch` scope
- oversized files (`max_engineer_file_bytes`)
- too many files (`max_patch_files_per_task`, excess truncated)

Currently, when the sanitizer drops entries it appends short strings to a `warnings` list and
the caller logs them at `WARNING` level. There is no numeric record of:

- How many file-change entries entered the sanitizer (`lines_in`).
- How many were dropped (`lines_stripped`).
- The strip ratio (`lines_stripped / lines_in`).

A high strip ratio (> 30 %) almost always indicates prompt drift: the Engineer is generating
changes outside its intended scope, which means fewer of its PRs will be mergeable. Without a
metric, this signal is invisible until a human notices that PRs are thin.

---

## Goal

1. Instrument `sanitize_engineer_file_changes` to track entry count, drop count, and strip
   ratio.
2. Log a `WARNING` when `strip_ratio > 0.3`.
3. Include the metrics in the worker state dict and in the SSE job event stream so the frontend
   and external monitoring tools can observe them.

---

## Scope

### In Scope

- Adding a `SanitizeMetrics` dataclass (or `TypedDict`) to `engineer.py`.
- Returning metrics from `sanitize_engineer_file_changes` alongside the existing
  `(list, list[str])` tuple — extending to `(list, list[str], SanitizeMetrics)`.
- Updating all three call sites inside `engineer.py` that invoke `sanitize_engineer_file_changes`.
- Adding `sanitize_metrics` to the `run_engineer` return dict.
- Merging `sanitize_metrics` into worker state (via existing `{**state, **out}` spread).
- Emitting a `sanitize_metrics` SSE event in `agent_jobs.py` after each worker task completes.
- Unit tests covering the ratio calculation and the WARNING condition.

### Out of Scope

- Persisting metrics to the `WorkerRunRecord` / JSONL run log (deferred to a future
  structured-run-logging spec).
- Metrics for the discovery pipeline sanitization (different path, different stakes).
- Dashboard charts — the SSE event is sufficient for a first pass.
- Changing the sanitizer's filtering logic in any way.

---

## Architecture Overview

### `SanitizeMetrics`

Defined in `graphs/subagents/engineer.py` alongside `sanitize_engineer_file_changes`:

```python
from dataclasses import dataclass

@dataclass
class SanitizeMetrics:
    lines_in: int = 0       # entries entering the sanitizer
    lines_out: int = 0      # entries that passed all checks
    lines_stripped: int = 0 # entries dropped for any reason
    strip_ratio: float = 0.0
    warn_reasons: list[str] = field(default_factory=list)  # first 12 warning strings

    @classmethod
    def compute(cls, lines_in: int, lines_out: int, warnings: list[str]) -> "SanitizeMetrics":
        stripped = lines_in - lines_out
        ratio = stripped / lines_in if lines_in > 0 else 0.0
        return cls(
            lines_in=lines_in,
            lines_out=lines_out,
            lines_stripped=stripped,
            strip_ratio=round(ratio, 4),
            warn_reasons=warnings[:12],
        )
```

### Updated Return Type

```python
def sanitize_engineer_file_changes(
    changes: list[Any],
    profile: RepoProfile,
    repo_root: Path,
    *,
    architect_files: list[Any],
    finding_rel: str | None,
    enforce_architect_paths: bool = False,
) -> tuple[list[dict[str, str]], list[str], SanitizeMetrics]:
```

The function already collects `warnings: list[str]` and produces `out: list[...]`. At the end:

```python
metrics = SanitizeMetrics.compute(len(changes or []), len(out), warnings)
if metrics.strip_ratio > 0.3:
    logger.warning(
        "sanitize_engineer_file_changes: high strip ratio %.0f%% "
        "(%d/%d entries dropped) — possible prompt drift. reasons=%s",
        metrics.strip_ratio * 100,
        metrics.lines_stripped,
        metrics.lines_in,
        metrics.warn_reasons[:6],
    )
return (out, warnings, metrics)
```

### Call Site Updates

There are three call sites in `engineer.py`:

1. Main sanitize call after `run_engineer` rounds (~line 951).
2. Self-review sanitize call (~line 604).
3. Test-generation sanitize call (~line 1026).

For calls 2 and 3 (self-review, test-gen), metrics are captured but only logged at DEBUG level;
the primary metrics reported in `run_engineer`'s return dict come from call 1.

### Worker State and SSE

`run_engineer` returns `"sanitize_metrics": metrics.__dict__`. The `_engineer_node` and
`_supervisor_node` merge this into state. `iter_agent_job_events` emits after each task:

```python
{"type": "sanitize_metrics", "task_id": "...", "lines_in": 5, "lines_out": 3,
 "lines_stripped": 2, "strip_ratio": 0.4}
```

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/graphs/subagents/engineer.py` | Add `SanitizeMetrics`; extend return type; add WARNING; update 3 call sites; add to return dict |
| `src/legacy_modernizer/graphs/worker.py` | `sanitize_metrics` enters state automatically via `{**state, **out}` — no explicit change needed |
| `src/legacy_modernizer/services/agent_jobs.py` | Emit `sanitize_metrics` SSE event |
| `tests/test_sanitize_metrics.py` | New unit tests |

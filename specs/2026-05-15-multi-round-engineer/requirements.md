# multi-round-engineer

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

The current Worker pipeline runs the Engineer exactly once per task (or, when
`subagents.enabled=true`, once inside the Supervisor). Large tasks — e.g. replacing a
deprecated framework helper used across 20+ files, or modernizing an entire class hierarchy —
cannot be completed in a single Engineer call because:

1. The Engineer's context window is already close to capacity after prefetch and the Architect
   plan.
2. The LLM consistently produces partial output (`confidence < 0.7`) when the change surface
   is wide.
3. The Architect emits multiple `subtasks` but the Engineer is only called once and must handle
   them all in one shot.

`SubagentConfig.max_engineer_rounds` already exists (default `1`) and its docstring says
"When >1 and Architect emitted subtasks, run Engineer once per subtask (capped) and merge", but
this field is currently not used by any pipeline node. The feature was stubbed but never
implemented.

---

## Goal

Implement the subtask loop in the Worker pipeline:

- When `subagents.subtask_loop: true` and the Architect output contains `subtasks`, run the
  Engineer once per subtask (capped at `subagents.max_engineer_rounds`).
- Merge all file-change dicts (last-write wins per path).
- Expose the round count in worker state and the SSE event stream.
- The feature is opt-in; existing `subtask_loop: false` (default) behaviour is unchanged.

---

## Scope

### In Scope

- Adding `subtask_loop: bool = False` to `SubagentConfig` in `profile.py`.
- `max_engineer_rounds` already exists in `SubagentConfig`; wire it to the new loop.
- Adding `_subtask_loop_node` in `graphs/worker.py` that iterates over `architect_payload.subtasks`.
- A conditional edge `_route_after_supervisor` → `subtask_loop` when `subtask_loop=true` and
  `len(subtasks) > 1`, otherwise falls through to `code_review` as today.
- Merging `file_changes` across rounds (last-write-wins per path, same logic as current
  multi-finding merge in `engineer.py`).
- Emitting `engineer_rounds` count in worker state (surfaced to SSE summary).
- Unit tests for route logic and merge behaviour.

### Out of Scope

- Subtask loop for the standalone `_engineer_node` path (non-supervisor path); that path
  already has `max_engineer_rounds` intent but is rarely used.
- Parallelising subtask rounds (sequential only to avoid git-state conflicts).
- Dynamic subtask generation mid-loop (Architect runs once; subtask list is fixed).
- Changes to the Architect prompt to encourage or discourage subtask emission.
- UI changes beyond existing SSE event display.

---

## Architecture Overview

### New Profile Field

```python
# src/legacy_modernizer/profile.py — SubagentConfig
subtask_loop: bool = False
"""When True and Architect emits subtasks, run Engineer once per subtask
(capped at max_engineer_rounds). File changes are merged (last-write wins per path)."""
```

`max_engineer_rounds` already exists with default `1`; it is reused as the per-task cap.
Recommended value for opt-in repos: `max_engineer_rounds: 3`.

### New Node: `_subtask_loop_node`

Added to `build_worker_graph()` in `graphs/worker.py`:

```
supervisor → [_route_after_supervisor] → subtask_loop → code_review
                                        ↘ (subtask_loop disabled or 0/1 subtasks) → code_review
```

```python
def _subtask_loop_node(state: dict[str, Any]) -> dict[str, Any]:
    profile: RepoProfile = state["profile"]
    arch = state.get("architect_payload") or {}
    subtasks: list[str] = arch.get("subtasks") or []
    max_rounds = max(1, profile.subagents.max_engineer_rounds)
    cap = min(len(subtasks), max_rounds)

    merged_changes: dict[str, str] = {
        c["path"]: c["content"]
        for c in (state.get("file_changes") or [])
        if isinstance(c, dict)
    }
    rounds_done = 0

    for i, subtask in enumerate(subtasks[:cap]):
        try:
            out = run_engineer(
                profile,
                Path(state["repo_root"]),
                state["task"],
                analyst_report=state.get("analyst_report") or {},
                refactoring_plan=str(state.get("refactoring_plan") or ""),
                architect_payload={**arch, "subtasks": [subtask]},  # focus on one subtask
                dry_run=bool(state.get("dry_run")),
            )
        except Exception as exc:
            logger.warning("subtask_loop round %d failed: %s", i, exc)
            break
        for ch in out.get("file_changes") or []:
            if ch.get("path") and ch.get("content"):
                merged_changes[ch["path"]] = ch["content"]
        rounds_done += 1

    merged_list = [{"path": p, "content": c} for p, c in merged_changes.items()]
    return {**state, "file_changes": merged_list, "engineer_rounds": rounds_done}
```

### Routing

`_route_after_supervisor` gains a new branch:

```python
def _route_after_supervisor(state: dict[str, Any]) -> str:
    if not state.get("analyst_go", True) or state.get("supervisor_error"):
        return "finalize_no_pr"
    if state.get("engineer_error"):
        return "finalize_dry"
    if not state.get("file_changes"):
        return "finalize_no_pr"
    profile: RepoProfile = state["profile"]
    arch = state.get("architect_payload") or {}
    subtasks = arch.get("subtasks") or []
    if (
        profile.subagents.subtask_loop
        and len(subtasks) > 1
        and profile.subagents.max_engineer_rounds > 1
    ):
        return "subtask_loop"
    return "code_review"
```

### Merge Strategy

Last-write-wins per path, identical to how multi-finding merges work in `engineer.py`.
After the loop, `sanitize_engineer_file_changes` is called once on the merged list before
entering `code_review`.

### State Keys Added

| Key | Type | Description |
|---|---|---|
| `engineer_rounds` | `int` | Number of Engineer calls executed in subtask loop |

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/profile.py` | Add `subtask_loop: bool = False` to `SubagentConfig` |
| `src/legacy_modernizer/graphs/worker.py` | Add `_subtask_loop_node`; update `_route_after_supervisor`; register node |
| `src/legacy_modernizer/graphs/subagents/engineer.py` | No change (called as normal from new node) |
| `src/legacy_modernizer/services/agent_jobs.py` | Surface `engineer_rounds` in SSE summary event |
| `data/profiles/example-php.yaml` | Document `subtask_loop` and `max_engineer_rounds` |
| `tests/test_worker_subtask_loop.py` | New unit tests |

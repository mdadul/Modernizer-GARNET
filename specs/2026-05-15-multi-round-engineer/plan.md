# multi-round-engineer — Implementation Plan

**Reference:** [requirements.md](./requirements.md)

---

## Step Group 1 — Profile schema

**File:** `src/legacy_modernizer/profile.py`

Add `subtask_loop` to `SubagentConfig` after `max_engineer_rounds`:

```python
subtask_loop: bool = False
"""When True and Architect emits subtasks (>1), run Engineer once per subtask
capped at max_engineer_rounds. File changes are merged (last-write-wins per path).
Set max_engineer_rounds to the desired loop cap (e.g. 3)."""
```

`max_engineer_rounds` already exists with default `1`; no change needed.

---

## Step Group 2 — Add `_subtask_loop_node` in `worker.py`

**File:** `src/legacy_modernizer/graphs/worker.py`

### 2a — Import `run_engineer` at the top of the module

`run_engineer` is already imported:
```python
from legacy_modernizer.graphs.subagents import run_engineer
```
No change needed.

### 2b — Add the node function before `build_worker_graph`

```python
def _subtask_loop_node(state: dict[str, Any]) -> dict[str, Any]:
    """Run Engineer once per Architect subtask; merge file_changes (last-write wins)."""
    profile: RepoProfile = state["profile"]
    arch = state.get("architect_payload") or {}
    subtasks: list[str] = [s for s in (arch.get("subtasks") or []) if isinstance(s, str) and s.strip()]
    max_rounds = max(1, profile.subagents.max_engineer_rounds)
    cap = min(len(subtasks), max_rounds)

    # Seed with whatever the supervisor's initial Engineer pass produced.
    merged_changes: dict[str, str] = {
        c["path"]: c["content"]
        for c in (state.get("file_changes") or [])
        if isinstance(c, dict) and c.get("path") and c.get("content")
    }
    rounds_done = 0

    for i, subtask in enumerate(subtasks[:cap]):
        logger.info("subtask_loop: round %d/%d subtask=%r", i + 1, cap, subtask[:80])
        try:
            out = run_engineer(
                profile,
                Path(state["repo_root"]),
                state["task"],
                analyst_report=state.get("analyst_report") or {},
                refactoring_plan=str(state.get("refactoring_plan") or ""),
                architect_payload={**arch, "subtasks": [subtask]},
                dry_run=bool(state.get("dry_run")),
            )
        except Exception as exc:
            logger.warning("subtask_loop: round %d failed: %s", i + 1, exc, exc_info=True)
            break
        for ch in out.get("file_changes") or []:
            p, c = ch.get("path"), ch.get("content")
            if p and c:
                merged_changes[p] = c
        rounds_done += 1

    merged_list = [{"path": p, "content": c} for p, c in merged_changes.items()]
    logger.info(
        "subtask_loop: completed %d round(s); %d unique files in merged patch",
        rounds_done,
        len(merged_list),
    )
    return {**state, "file_changes": merged_list, "engineer_rounds": rounds_done}
```

### 2c — Update `_route_after_supervisor`

Replace the existing function body:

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
    subtasks = [s for s in (arch.get("subtasks") or []) if isinstance(s, str) and s.strip()]
    if (
        profile.subagents.subtask_loop
        and len(subtasks) > 1
        and profile.subagents.max_engineer_rounds > 1
    ):
        return "subtask_loop"
    return "code_review"
```

### 2d — Register node and edges in `build_worker_graph`

Inside `build_worker_graph()`, after `g.add_node("code_review", _code_review_node)`:

```python
g.add_node("subtask_loop", _subtask_loop_node)
```

Update the conditional edges for `supervisor`:

```python
g.add_conditional_edges(
    "supervisor",
    _route_after_supervisor,
    {
        "finalize_dry": "finalize_dry",
        "finalize_no_pr": "finalize_no_pr",
        "subtask_loop": "subtask_loop",
        "code_review": "code_review",
    },
)
```

Add a direct edge from `subtask_loop` to `code_review`:

```python
g.add_edge("subtask_loop", "code_review")
```

---

## Step Group 3 — Surface `engineer_rounds` in SSE summary

**File:** `src/legacy_modernizer/services/agent_jobs.py`

In both the `worker` branch and the `run_cycle` branch of `iter_agent_job_events`, after
`run_worker(...)` returns, compute total rounds:

```python
total_rounds = sum(
    int(r.get("engineer_rounds") or 1)
    for r in results
    if isinstance(r, dict)
)
```

Include in the `summary` data payload:

```python
yield {
    "type": "summary",
    "message": "Worker finished.",
    "data": {"worker_results": results, "total_engineer_rounds": total_rounds},
}
```

---

## Step Group 4 — Example profile

**File:** `data/profiles/example-php.yaml`

Under `subagents:`, add:

```yaml
subagents:
  # subtask_loop: false           # set true to run Engineer once per Architect subtask
  # max_engineer_rounds: 3        # max rounds when subtask_loop is enabled
```

---

## Step Group 5 — Tests

**File:** `tests/test_worker_subtask_loop.py` (new file)

Key test functions:

```python
def test_route_skips_loop_when_disabled(): ...      # subtask_loop=False → "code_review"
def test_route_skips_loop_when_one_subtask(): ...   # 1 subtask → "code_review"
def test_route_enters_loop_when_enabled(): ...      # 3 subtasks, subtask_loop=True → "subtask_loop"
def test_loop_merges_changes(): ...                 # two rounds; second round overwrites same path
def test_loop_cap_enforced(): ...                   # 5 subtasks, max_engineer_rounds=2 → 2 calls
def test_loop_skips_failed_round(): ...             # run_engineer raises on round 2 → rounds_done=1
def test_loop_preserves_existing_file_changes(): ...# seed from supervisor pass not lost
```

All tests mock `run_engineer` via `unittest.mock.patch`.

---

## Implementation Order Summary

1. `profile.py` — add `subtask_loop` field
2. `worker.py` — add `_subtask_loop_node`, update router, register node + edges
3. `agent_jobs.py` — surface `engineer_rounds` in summary event
4. `example-php.yaml` — document fields
5. `tests/test_worker_subtask_loop.py` — unit tests

---

## Files Changed

| File | Type |
|---|---|
| `src/legacy_modernizer/profile.py` | Edit |
| `src/legacy_modernizer/graphs/worker.py` | Edit |
| `src/legacy_modernizer/services/agent_jobs.py` | Edit |
| `data/profiles/example-php.yaml` | Edit |
| `tests/test_worker_subtask_loop.py` | New |

# test-generation — Implementation Plan

**Reference:** [requirements.md](./requirements.md)

---

## Step Group 1 — New subagent module

**File:** `src/legacy_modernizer/graphs/subagents/test_generator.py` (new)

### 1a — Module structure

```python
"""Test-generator subagent: produce or update unit tests for changed functions."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.graphs.llm_utils import (
    get_role_model_id,
    invoke_llm_json_with_middleware,
    maybe_repair_llm_json,
)
from legacy_modernizer.graphs.subagent_schemas import (
    engineer_changes_as_dicts,
    parse_engineer_output,
)
from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)
```

### 1b — SYSTEM constant

```python
SYSTEM = """\
You are a test-generation specialist embedded in a legacy-code modernization pipeline.

You receive:
- A list of source files that were just changed by the modernization engineer.
- The refactoring plan describing what changed and why.
- Optional architect notes on test strategy.

Your ONLY job is to produce or update unit tests for the changed functions/classes.

## Rules
- Output tests in the project's existing test framework. Infer from file layout:
  Python → pytest (tests/test_<module>.py), PHP → PHPUnit (*Test.php),
  TypeScript/JavaScript → Jest (*.test.ts or *.spec.ts).
- Write minimal, focused tests. One test function per changed public function/method.
- Do NOT re-implement the production logic. Import and call the changed symbols.
- Preserve existing tests. If a test file already exists, append new test functions;
  never remove or rewrite existing ones.
- Paths must be repo-relative with forward slashes.
- Only include test files in file_changes. Never emit source files.

## Output contract (mandatory)
Respond with one raw JSON object only — no markdown fences, no prose outside the object.
{
  "file_changes": [{"path": "tests/test_example.py", "content": "...full file..."}],
  "summary": "Added N test function(s) for changed symbols.",
  "confidence": 0.0
}
Return "file_changes": [] if you cannot safely produce tests (e.g. no testable public API).
"""
```

### 1c — `run_test_generator` function

```python
def run_test_generator(
    profile: RepoProfile,
    repo_root: Path,
    task: BacklogTask,
    *,
    file_changes: list[dict[str, str]],
    refactoring_plan: str = "",
    architect_payload: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Generate or update unit tests for the engineer's file_changes."""
    if not file_changes:
        return {"file_changes": [], "summary": "no file changes to test", "confidence": 0.0}

    arch = architect_payload or {}
    test_strategy = str(arch.get("test_strategy") or "").strip()

    # Build user message
    changed_files_block = "\n\n".join(
        f"### {c['path']}\n```\n{c['content'][:4000]}\n```"
        for c in file_changes[:12]
    )
    user_msg = (
        f"Task: {task.task_id}\nPattern: {task.pattern_id}\n\n"
        f"## Refactoring plan\n{refactoring_plan[:3000] or '(none)'}\n\n"
        f"## Test strategy from architect\n{test_strategy or '(none)'}\n\n"
        f"## Changed source files\n{changed_files_block}\n\n"
        "Generate unit tests for every changed public function or class method listed above."
    )

    model_id = get_role_model_id(profile, "engineer")
    try:
        raw = invoke_llm_json_with_middleware(
            system=SYSTEM,
            user=user_msg,
            model_id=model_id,
            profile=profile,
            role="engineer",
            dry_run=dry_run,
            run_llm_in_dry_run=profile.subagents.run_llm_in_dry_run,
        )
    except Exception as exc:
        logger.warning("test_generator LLM call failed: %s", exc, exc_info=True)
        return {"file_changes": [], "summary": f"llm_error:{exc}", "confidence": 0.0}

    repaired = maybe_repair_llm_json(raw)
    payload = parse_engineer_output(repaired)
    changes = engineer_changes_as_dicts(payload)

    # Filter: only keep paths that look like test files.
    test_changes = [
        c for c in changes
        if any(
            marker in c["path"]
            for marker in ("/tests/", "/test/", "/__tests__/", "test_", "_test.", ".test.", ".spec.")
        )
    ]
    if len(test_changes) < len(changes):
        logger.warning(
            "test_generator: %d/%d file_changes look like non-test paths; dropped",
            len(changes) - len(test_changes),
            len(changes),
        )

    return {
        "file_changes": test_changes,
        "summary": payload.summary,
        "confidence": payload.confidence,
    }
```

---

## Step Group 2 — Export from `__init__.py`

**File:** `src/legacy_modernizer/graphs/subagents/__init__.py`

Add:
```python
from legacy_modernizer.graphs.subagents.test_generator import run_test_generator

__all__ = [..., "run_test_generator"]
```

---

## Step Group 3 — Add `_test_gen_node` to `worker.py`

**File:** `src/legacy_modernizer/graphs/worker.py`

### 3a — Import

```python
from legacy_modernizer.graphs.subagents import run_engineer, run_test_generator
```

### 3b — Node function

```python
def _test_gen_node(state: dict[str, Any]) -> dict[str, Any]:
    """Optional test-generation pass; runs after code_review, before pr."""
    profile: RepoProfile = state["profile"]
    if not profile.subagents.engineer_generate_tests:
        return {**state, "test_gen_files": 0}
    file_changes = state.get("file_changes") or []
    if not file_changes:
        return {**state, "test_gen_files": 0}
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    dry_run = bool(state.get("dry_run"))
    try:
        out = run_test_generator(
            profile,
            repo_root,
            task,
            file_changes=file_changes,
            refactoring_plan=str(state.get("refactoring_plan") or ""),
            architect_payload=state.get("architect_payload"),
            dry_run=dry_run,
        )
    except Exception as exc:
        logger.warning("_test_gen_node failed (pass-through): %s", exc, exc_info=True)
        return {**state, "test_gen_files": 0}

    test_changes = out.get("file_changes") or []
    existing_paths = {c["path"] for c in file_changes if isinstance(c, dict)}
    additive = [c for c in test_changes if isinstance(c, dict) and c.get("path") not in existing_paths]
    merged = list(file_changes) + additive
    logger.info("_test_gen_node: added %d test file(s)", len(additive))
    return {**state, "file_changes": merged, "test_gen_files": len(additive)}
```

### 3c — Update `_route_after_code_review`

Change `return "pr"` to `return "test_gen"`:

```python
def _route_after_code_review(state: dict[str, Any]) -> str:
    if not state.get("code_review_approved", True):
        return "finalize_no_pr"
    if state.get("dry_run"):
        return "finalize_dry"
    return "test_gen"   # was "pr"; test_gen node routes to pr via direct edge
```

### 3d — Register node + edge in `build_worker_graph`

```python
g.add_node("test_gen", _test_gen_node)
```

Replace `g.add_conditional_edges("code_review", ...)` destination `"pr"` with `"test_gen"`;
add direct edge:

```python
g.add_edge("test_gen", "pr")
```

---

## Step Group 4 — SSE event in `agent_jobs.py`

**File:** `src/legacy_modernizer/services/agent_jobs.py`

After `run_worker(...)` returns `results`, in both `worker` and `run_cycle` branches:

```python
for r in results:
    tgf = r.get("test_gen_files")
    if tgf and isinstance(tgf, int) and tgf > 0:
        t = r.get("task")
        yield {
            "type": "test_gen_result",
            "task_id": getattr(t, "task_id", None),
            "test_files_added": tgf,
        }
```

---

## Step Group 5 — Example profile

**File:** `data/profiles/example-php.yaml`

Under `subagents:`:

```yaml
subagents:
  # engineer_generate_tests: false  # set true to add a test-generation pass after code_review
```

---

## Step Group 6 — Tests

**File:** `tests/test_test_generator.py` (new file)

```python
def test_run_test_generator_empty_changes(): ...
    # file_changes=[] → returns {"file_changes": [], ...}

def test_run_test_generator_filters_non_test_paths(): ...
    # LLM stub returns a source file path → filtered out; test_changes=[]

def test_run_test_generator_passes_test_paths(): ...
    # LLM stub returns "tests/test_foo.py" → included in output

def test_test_gen_node_skips_when_disabled(): ...
    # engineer_generate_tests=False → state unchanged, test_gen_files=0

def test_test_gen_node_skips_no_file_changes(): ...
    # file_changes=[] → state unchanged

def test_test_gen_node_adds_test_files(): ...
    # mock run_test_generator; verify merged file_changes includes test file

def test_test_gen_node_does_not_overwrite_source(): ...
    # test generator returns path that exists in file_changes → not duplicated

def test_route_after_code_review_goes_to_test_gen(): ...
    # code_review_approved=True, dry_run=False → "test_gen"

def test_graph_compiles_with_test_gen_node(): ...
    # build_worker_graph() succeeds without ValueError
```

---

## Implementation Order Summary

1. `test_generator.py` — new subagent module
2. `subagents/__init__.py` — export `run_test_generator`
3. `worker.py` — add node, update router, register node + edges
4. `agent_jobs.py` — emit SSE event
5. `example-php.yaml` — document field
6. `tests/test_test_generator.py` — unit tests

---

## Files Changed

| File | Type |
|---|---|
| `src/legacy_modernizer/graphs/subagents/test_generator.py` | New |
| `src/legacy_modernizer/graphs/subagents/__init__.py` | Edit |
| `src/legacy_modernizer/graphs/worker.py` | Edit |
| `src/legacy_modernizer/services/agent_jobs.py` | Edit |
| `data/profiles/example-php.yaml` | Edit |
| `tests/test_test_generator.py` | New |

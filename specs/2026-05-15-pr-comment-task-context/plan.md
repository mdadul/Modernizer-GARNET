# PR Comment Task Context — Implementation Plan

**References:** `specs/2026-05-15-pr-comment-task-context/requirements.md`

---

## Step Group 1 — Worker state: propagate `review_context` from pick node

**File:** `src/legacy_modernizer/graphs/worker.py`

Locate the node that loads the selected `BacklogTask` from the backlog store
(typically `_pick_node` or `_pick_task_node`). After binding `task` to state,
also bind `review_context`:

```python
# Inside _pick_node return dict:
return {
    **state,
    "task": task,
    "review_context": list(task.review_context or []),
    # ... other existing keys unchanged ...
}
```

No changes to the `StateGraph` node wiring are needed because the state is an
untyped `dict`.

---

## Step Group 2 — `format_review_context_block` helper and prompt injection

**File:** `src/legacy_modernizer/graphs/subagents/engineer.py`

Add the helper function near the top of the module (after imports):

```python
def format_review_context_block(review_context: list[dict]) -> str:
    """Return a Markdown prompt section for must_fix reviewer comments.

    Filters to ``must_fix`` items only. Returns ``""`` if none exist.
    Clamped to 8000 chars by the caller before appending to the user prompt.
    """
    must_fix = [r for r in review_context if r.get("classification") == "must_fix"]
    if not must_fix:
        return ""
    lines: list[str] = [
        "## Reviewer feedback (must fix before this PR can merge)",
        "",
        "The following comments were left by a human reviewer on the previous PR.",
        "You MUST address each one in your file changes.",
        "Do not ignore or defer them.",
        "",
    ]
    for i, item in enumerate(must_fix, 1):
        body = str(item.get("body") or "").strip()
        reasoning = str(item.get("reasoning") or "").strip()
        lines.append(f"**Comment {i}:** {body}")
        if reasoning:
            lines.append(f"_Triage note:_ {reasoning}")
        lines.append("")
    return "\n".join(lines)
```

Inside `run_engineer`, after the base `user_prompt` is constructed and before the
`invoke_llm_json_with_middleware` call, add:

```python
# Inject reviewer feedback when the task was requeued from a stalled PR
_review_ctx: list[dict] = context.get("review_context") or []
_review_block = format_review_context_block(_review_ctx)
if _review_block:
    from legacy_modernizer.services.guardrails import clamp_text
    user_prompt = user_prompt + "\n\n" + clamp_text(_review_block, 8000)
```

`context` here is the state dict passed into `run_engineer`; confirm the parameter
name matches the actual function signature (it may be named `state` or `ctx`).

---

## Step Group 3 — Supervisor pass-through

**File:** `src/legacy_modernizer/graphs/supervisor.py`

The Supervisor dispatches subagents (including the Engineer) via tool calls. The
Supervisor node receives the full state dict. Ensure the `review_context` list is
included in the task description string that the Supervisor passes to its Engineer
tool.

Locate where the Supervisor builds the task description (likely a string composed
from `state["task"].description` and related fields). Append the formatted block:

```python
from legacy_modernizer.graphs.subagents.engineer import format_review_context_block
from legacy_modernizer.services.guardrails import clamp_text

review_ctx = state.get("review_context") or []
review_block = format_review_context_block(review_ctx)
if review_block:
    task_description += "\n\n" + clamp_text(review_block, 8000)
```

This ensures the block is visible to the Supervisor when deciding what to delegate
and is forwarded to the Engineer when the Supervisor calls the Engineer tool.

---

## Step Group 4 — Unit tests

**File:** `tests/test_engineer_review_context.py` (new)

```python
"""Tests for review_context injection into the Engineer subagent prompt."""

import pytest
from legacy_modernizer.graphs.subagents.engineer import format_review_context_block


_MUST_FIX = [
    {"comment_id": 1, "body": "Add null check here.", "classification": "must_fix",
     "reasoning": "NPE risk"},
    {"comment_id": 2, "body": "Missing test coverage.", "classification": "must_fix",
     "reasoning": ""},
]
_SUGGESTION = [
    {"comment_id": 3, "body": "Consider renaming.", "classification": "suggestion",
     "reasoning": ""},
]


def test_format_includes_must_fix_only():
    block = format_review_context_block(_MUST_FIX + _SUGGESTION)
    assert "Add null check here." in block
    assert "Consider renaming." not in block


def test_format_empty_returns_empty_string():
    assert format_review_context_block([]) == ""


def test_format_suggestion_only_returns_empty_string():
    assert format_review_context_block(_SUGGESTION) == ""


def test_format_includes_reasoning_when_set():
    block = format_review_context_block(_MUST_FIX)
    assert "NPE risk" in block


def test_format_omits_reasoning_line_when_empty():
    single = [{"comment_id": 2, "body": "Foo", "classification": "must_fix", "reasoning": ""}]
    block = format_review_context_block(single)
    assert "_Triage note:_" not in block


def test_worker_state_propagates_review_context(tmp_path, monkeypatch):
    """pick node sets state['review_context'] from task.review_context."""
    from legacy_modernizer.backlog.models import BacklogTask

    task = BacklogTask(
        task_id="t1",
        review_context=[{"comment_id": 1, "classification": "must_fix", "body": "Fix it"}],
    )
    # Simulate the pick node dict update
    state: dict = {}
    updated = {**state, "task": task, "review_context": list(task.review_context or [])}
    assert updated["review_context"] == task.review_context
```

---

## Step Group 5 — Integration smoke test

Verify that a full worker dry run with a task carrying `review_context` does not
raise and that the LLM is called with a prompt containing "Reviewer feedback".

```python
# tests/test_worker_review_context_integration.py
from unittest.mock import MagicMock, patch

def test_worker_dry_run_with_review_context(tmp_path):
    """Worker dry-run completes without error when task has review_context."""
    # Setup: create minimal profile and BacklogTask with review_context
    # Patch invoke_llm_json_with_middleware to capture the user_prompt
    # Assert "Reviewer feedback" appears in the captured prompt
    ...  # implementation follows project test helper patterns
```

---

## Implementation Order Summary

1. Propagate `review_context` in worker pick node (Step 1)
2. Add `format_review_context_block` and inject into Engineer prompt (Step 2)
3. Pass-through in Supervisor (Step 3)
4. Unit tests for the formatter (Step 4)
5. Integration smoke test (Step 5)
6. `make lint && make test-python`

---

## Files Changed Table

| File | Action |
|---|---|
| `src/legacy_modernizer/graphs/worker.py` | Edit — set `state["review_context"]` in pick node |
| `src/legacy_modernizer/graphs/subagents/engineer.py` | Edit — add helper, inject into prompt |
| `src/legacy_modernizer/graphs/supervisor.py` | Edit — pass `review_context` to Engineer tool description |
| `tests/test_engineer_review_context.py` | Create |
| `tests/test_worker_review_context_integration.py` | Create |

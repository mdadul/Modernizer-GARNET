# PR Comment Task Context

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

When a follow-up `BacklogTask` is created by the auto-requeue service (or
manually), the Engineer subagent receives the same original task description and
findings as the first run. It has no knowledge of what the PR reviewer actually
said. This leads to the Engineer regenerating nearly identical code changes,
failing to address the reviewer's specific objections, and perpetuating the PR
stall. The reviewer's intent must be surfaced explicitly in the Engineer's context.

---

## Goal

Thread the PR review thread — specifically the `must_fix` comments stored in
`BacklogTask.review_context` — into the Engineer subagent's system and user
prompts during the next worker run, so the Engineer treats reviewer feedback as a
first-class constraint when generating file changes.

---

## Scope

### In scope

- Reading `BacklogTask.review_context` in the worker pipeline node that prepares
  the Engineer invocation (`graphs/worker.py` or `graphs/supervisor.py`)
- Appending a formatted "Reviewer feedback" section to the Engineer's user prompt
  when `review_context` is non-empty
- A helper function `format_review_context_block(review_context)` in
  `graphs/subagents/engineer.py` (or a shared utils module) that produces a
  clean Markdown block from the list of `TriageResult`-shaped dicts
- Passing `review_context` through the LangGraph worker state dict (key
  `"review_context"`) from the task-pick node through to the engineer node
- Unit tests verifying that the formatted block appears in the engineer's user
  prompt when `review_context` is populated

### Out of scope

- Modifying the Planner or Architect prompts (they do not directly generate code)
- Fetching live GitHub comments during the worker run (the context must already
  be on the task; this spec only handles injection, not fetching)
- Displaying `review_context` in the frontend task detail sheet (UI work deferred)
- Storing the reviewer context in `WorkerRunRecord` for audit (deferred)

---

## Architecture Overview

### Worker state propagation

The worker pipeline state dict (`dict`) already carries `task` (a `BacklogTask`
instance). The pick-node sets `state["task"] = task`. A new entry
`state["review_context"]` is set in the same node:

```python
# graphs/worker.py — _pick_node (or equivalent)
task: BacklogTask = ...
return {
    **state,
    "task": task,
    "review_context": task.review_context or [],
}
```

### Engineer prompt injection

In `graphs/subagents/engineer.py`, inside the `run_engineer` function, after
constructing the base user prompt and before calling
`invoke_llm_json_with_middleware`, inject the review context block:

```python
review_context: list[dict] = context.get("review_context") or []
if review_context:
    user_prompt += "\n\n" + format_review_context_block(review_context)
```

### `format_review_context_block` helper

```python
def format_review_context_block(review_context: list[dict]) -> str:
    """Format must_fix review comments as a Markdown block for the Engineer prompt.

    Only ``must_fix`` entries are included; suggestions and informational items
    are omitted to keep the prompt focused.
    """
    must_fix = [r for r in review_context if r.get("classification") == "must_fix"]
    if not must_fix:
        return ""
    lines = [
        "## Reviewer feedback (must fix before this PR can merge)",
        "",
        "The following comments were left by a human reviewer on the previous PR. "
        "You MUST address each one in your file changes. "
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

### Supervisor pass-through

The Supervisor (`graphs/supervisor.py`) dispatches the Engineer as a tool. The
`review_context` list is serialized into the Supervisor's tool-call context so
it reaches the Engineer even when invoked via `build_supervisor`. The Supervisor
node reads `state["review_context"]` and includes it in the task description
string passed to the Engineer tool.

### Guardrail

`format_review_context_block` output is clamped by the caller via
`clamp_text(block, max_chars=8000)` before appending to the user prompt, so a
PR with hundreds of comments cannot overflow the Bedrock context window.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | `review_context` field already added by `auto-requeue-blocking-comments`; no further change |
| `src/legacy_modernizer/graphs/worker.py` | Set `state["review_context"]` in pick node |
| `src/legacy_modernizer/graphs/subagents/engineer.py` | Add `format_review_context_block`; inject into user prompt |
| `src/legacy_modernizer/graphs/supervisor.py` | Pass `review_context` through to Engineer tool dispatch |
| `tests/test_engineer_review_context.py` | New test file |

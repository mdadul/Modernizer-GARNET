# Review Comment Triage

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

When GitHub reviewers leave inline comments on a modernizer-generated PR, every
comment is treated identically: the existing `pr_review_sweep.py` simply sends a
generic acknowledgement reply regardless of whether the comment requests a
mandatory code change, offers an optional suggestion, or is purely informational.
This means blocking issues are not distinguished from noise, and the downstream
auto-requeue logic (Phase 5, `auto-requeue-blocking-comments`) has no signal to
act on. Operators must read every comment manually to decide whether the PR
requires a follow-up worker run.

---

## Goal

Introduce a triage pass that classifies each inline PR review comment into one of
three categories — `must_fix`, `suggestion`, or `informational` — using a single
`invoke_llm_json` call. Store the classification result on the task's `meta` dict
so that downstream services (requeue, dashboard, engineer context) can consume it
without re-fetching GitHub.

---

## Scope

### In scope

- New service module `services/pr_triage.py` with a public function
  `triage_pr_comments(pr_number, repo_root, profile)` that:
  1. Fetches inline review comments via `GitHubClient` or `gh` CLI (same
     auto-detection logic as `pr_review_sweep._use_gh_for_github`)
  2. Calls `invoke_llm_json` once with a structured prompt listing all comment
     bodies
  3. Returns `list[TriageResult]` where each item carries
     `comment_id`, `body`, and
     `classification: Literal["must_fix", "suggestion", "informational"]`
- New Pydantic model `TriageResult` in `services/pr_triage.py`
- Integration with `services/pr_review_sweep.py`: after listing comments, call
  `triage_pr_comments` and persist results to the matching `BacklogTask.meta`
  under key `"triage"` via `JsonBacklogStore`
- Unit tests covering the classification logic with a stubbed LLM

### Out of scope

- GitHub PR review _approval_ / _request-changes_ API actions
- Automatic code edits triggered by the triage result (that is `auto-requeue-blocking-comments`)
- Triage of issue comments or PR-level review body (inline diff comments only)
- Displaying triage results in the frontend (addressed separately)

---

## Architecture Overview

### Data model

```python
# services/pr_triage.py
from pydantic import BaseModel
from typing import Literal

class TriageResult(BaseModel):
    comment_id: int
    body: str
    classification: Literal["must_fix", "suggestion", "informational"]
    reasoning: str = ""
```

### LLM prompt strategy

All comment bodies are packed into a single user message (clamped to
`profile.guardrails.max_llm_user_chars`). The system prompt instructs the model
to return a JSON array of objects with fields `comment_id`, `classification`, and
`reasoning`. `maybe_repair_llm_json` handles minor formatting issues before
parsing.

```
SYSTEM: You are a code-review triage assistant. Classify each GitHub PR review
comment as exactly one of: "must_fix" (the reviewer requires a code change
before merge), "suggestion" (improvement is optional), or "informational"
(no action required). Respond with a JSON array only.
```

### Persistence

After triage, `iter_pr_review_events` in `pr_review_sweep.py` writes the
classification list into the task's `meta["triage"]` field via
`JsonBacklogStore.update_task_meta(task_id, {"triage": [...]})`.
`JsonBacklogStore` receives a new helper `update_task_meta` that merges a dict
into an existing task's `meta` field and rewrites the envelope.

### Model selection

Uses `get_role_model_id(profile, "analyst")` (claude-haiku-4-5 by default) —
triage is a low-complexity classification task that does not require a full
reasoning model.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/services/pr_triage.py` | New file — `TriageResult`, `triage_pr_comments` |
| `src/legacy_modernizer/backlog/json_store.py` | Add `update_task_meta(task_id, meta_patch)` helper |
| `src/legacy_modernizer/services/pr_review_sweep.py` | Call `triage_pr_comments`; persist to `BacklogTask.meta` |
| `src/legacy_modernizer/graphs/llm_utils.py` | No change — `invoke_llm_json` already exists |
| `tests/test_pr_triage.py` | New test file — unit tests with stubbed LLM |

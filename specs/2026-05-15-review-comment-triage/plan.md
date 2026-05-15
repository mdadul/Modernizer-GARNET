# Review Comment Triage — Implementation Plan

**References:** `specs/2026-05-15-review-comment-triage/requirements.md`

---

## Step Group 1 — Pydantic model and core triage function

**File:** `src/legacy_modernizer/services/pr_triage.py` (new)

Create the module with `TriageResult` and `triage_pr_comments`:

```python
"""LLM-based classification of PR review comments into triage buckets."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from legacy_modernizer.graphs.llm_utils import (
    get_role_model_id,
    invoke_llm_json,
    maybe_repair_llm_json,
)
from legacy_modernizer.integrations.gh_cli import (
    gh_available,
    gh_list_pull_request_review_comments,
)
from legacy_modernizer.integrations.github_client import (
    GitHubClient,
    parse_github_repository,
    resolve_token,
)
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.guardrails import clamp_text

logger = logging.getLogger(__name__)

_TRIAGE_SYSTEM = (
    "You are a code-review triage assistant for a legacy modernization platform. "
    "Classify each GitHub PR review comment as exactly one of:\n"
    "  - \"must_fix\": the reviewer requires a code change before merge\n"
    "  - \"suggestion\": an optional improvement; the PR can merge without it\n"
    "  - \"informational\": no action required (praise, question, or FYI)\n"
    "Respond with a JSON array only. Each element must have fields: "
    "comment_id (int), classification (string), reasoning (string ≤ 80 chars). "
    "No markdown fences. No prose outside the array."
)


class TriageResult(BaseModel):
    comment_id: int
    body: str
    classification: Literal["must_fix", "suggestion", "informational"]
    reasoning: str = ""


def triage_pr_comments(
    pr_number: int,
    repo_root: Path,
    profile: RepoProfile,
    *,
    raw_comments: list[dict[str, Any]] | None = None,
) -> list[TriageResult]:
    """Fetch inline review comments and classify each via a single LLM pass.

    ``raw_comments`` may be supplied by callers that already fetched comments
    (e.g. ``pr_review_sweep``) to avoid a duplicate GitHub round-trip.
    """
    owner, repo = parse_github_repository(profile)

    if raw_comments is None:
        token = resolve_token()
        if gh_available() and (profile.github.use_gh_cli or not token):
            raw_comments = gh_list_pull_request_review_comments(
                repo_root, owner, repo, pr_number
            )
        elif token:
            with GitHubClient(token, owner, repo) as gh:
                raw_comments = gh.list_pull_request_review_comments(pr_number)
        else:
            logger.warning("triage_pr_comments: no GitHub auth available, returning empty")
            return []

    if not raw_comments:
        return []

    # Build a compact listing for the LLM prompt
    listing = [
        {"comment_id": int(c.get("id") or 0), "body": str(c.get("body") or "").strip()}
        for c in raw_comments
        if c.get("id") and c.get("body") and not c.get("in_reply_to")
    ]
    if not listing:
        return []

    user_prompt = clamp_text(
        json.dumps(listing, ensure_ascii=False),
        profile.guardrails.max_llm_user_chars,
    )

    model_id = get_role_model_id(profile, "analyst")
    raw_json = invoke_llm_json(
        profile,
        user_prompt,
        system_prompt=_TRIAGE_SYSTEM,
        model_id=model_id,
    )
    repaired = maybe_repair_llm_json(raw_json if isinstance(raw_json, str) else json.dumps(raw_json))
    parsed = json.loads(repaired) if isinstance(repaired, str) else repaired
    if not isinstance(parsed, list):
        parsed = parsed.get("results") or parsed.get("classifications") or []

    body_by_id = {int(c.get("id") or 0): str(c.get("body") or "") for c in raw_comments}
    results: list[TriageResult] = []
    for item in parsed:
        cid = int(item.get("comment_id") or 0)
        classification = item.get("classification", "informational")
        if classification not in ("must_fix", "suggestion", "informational"):
            classification = "informational"
        results.append(
            TriageResult(
                comment_id=cid,
                body=body_by_id.get(cid, ""),
                classification=classification,
                reasoning=str(item.get("reasoning") or ""),
            )
        )
    return results
```

---

## Step Group 2 — `JsonBacklogStore.update_task_meta` helper

**File:** `src/legacy_modernizer/backlog/json_store.py`

Add a method that merges a patch dict into an existing task's `meta` field and
rewrites the envelope atomically (following the existing `_write` pattern in the
file):

```python
def update_task_meta(self, task_id: str, meta_patch: dict) -> bool:
    """Merge *meta_patch* into the ``meta`` field of task *task_id*.

    Returns True if the task was found and updated, False otherwise.
    Rewrites the full envelope file (same atomic write-then-rename pattern
    used by ``save``).
    """
    env = self.load()
    for task in env.tasks:
        if task.task_id == task_id:
            task.meta = {**task.meta, **meta_patch}
            self.save(env)
            return True
    return False
```

---

## Step Group 3 — Integrate triage into `pr_review_sweep.iter_pr_review_events`

**File:** `src/legacy_modernizer/services/pr_review_sweep.py`

After the block that fetches `comments` and yields the count thought-event, add
a triage pass. Pass the already-fetched `comments` list directly to avoid a
second GitHub call:

```python
from legacy_modernizer.services.pr_triage import triage_pr_comments

# ... (inside iter_pr_review_events, after comments are fetched) ...
if not dry_run and comments:
    try:
        triage = triage_pr_comments(
            num, repo_root, profile, raw_comments=comments
        )
        if triage:
            # Persist to the most-recently-updated task whose pr_url matches
            env = JsonBacklogStore(backlog_path, runs_path).load()
            matching = [
                t for t in env.tasks
                if parse_pr_number_from_url(t.pr_url) == num
            ]
            if matching:
                task = max(matching, key=lambda t: t.priority)
                JsonBacklogStore(backlog_path, runs_path).update_task_meta(
                    task.task_id,
                    {"triage": [r.model_dump() for r in triage]},
                )
            yield {
                "type": "thought",
                "agent": "PRReview",
                "message": (
                    f"Triage complete: "
                    f"{sum(1 for r in triage if r.classification == 'must_fix')} must_fix, "
                    f"{sum(1 for r in triage if r.classification == 'suggestion')} suggestion, "
                    f"{sum(1 for r in triage if r.classification == 'informational')} informational."
                ),
            }
    except Exception as exc:  # noqa: BLE001
        logger.warning("PR comment triage failed (non-fatal): %s", exc)
```

---

## Step Group 4 — Unit tests

**File:** `tests/test_pr_triage.py` (new)

```python
"""Unit tests for services/pr_triage.py."""

from unittest.mock import MagicMock, patch

import pytest

from legacy_modernizer.services.pr_triage import TriageResult, triage_pr_comments


_RAW_COMMENTS = [
    {"id": 1, "body": "This class is missing null checks.", "in_reply_to": None},
    {"id": 2, "body": "Nice refactor!", "in_reply_to": None},
    {"id": 3, "body": "Consider extracting this into a helper.", "in_reply_to": None},
]

_LLM_RESPONSE = [
    {"comment_id": 1, "classification": "must_fix", "reasoning": "Null safety required"},
    {"comment_id": 2, "classification": "informational", "reasoning": "Praise"},
    {"comment_id": 3, "classification": "suggestion", "reasoning": "Style improvement"},
]


@patch("legacy_modernizer.services.pr_triage.invoke_llm_json", return_value=_LLM_RESPONSE)
@patch("legacy_modernizer.services.pr_triage.maybe_repair_llm_json", side_effect=lambda x: x)
@patch("legacy_modernizer.services.pr_triage.parse_github_repository", return_value=("org", "repo"))
def test_triage_classifies_correctly(mock_repo, mock_repair, mock_llm, tmp_path):
    from tests.helpers import make_profile  # project test helper
    profile = make_profile(tmp_path)
    results = triage_pr_comments(42, tmp_path, profile, raw_comments=_RAW_COMMENTS)
    assert len(results) == 3
    must_fix = [r for r in results if r.classification == "must_fix"]
    assert len(must_fix) == 1
    assert must_fix[0].comment_id == 1


@patch("legacy_modernizer.services.pr_triage.invoke_llm_json", return_value=[])
@patch("legacy_modernizer.services.pr_triage.parse_github_repository", return_value=("org", "repo"))
def test_triage_empty_comments_returns_empty(mock_repo, mock_llm, tmp_path):
    from tests.helpers import make_profile
    profile = make_profile(tmp_path)
    results = triage_pr_comments(1, tmp_path, profile, raw_comments=[])
    assert results == []
```

---

## Implementation Order Summary

1. Create `services/pr_triage.py` (Step Group 1)
2. Add `update_task_meta` to `JsonBacklogStore` (Step Group 2)
3. Integrate triage into `pr_review_sweep.iter_pr_review_events` (Step Group 3)
4. Write tests (Step Group 4)
5. Run `make lint` (`ruff check src tests --fix`) and `make test-python`

---

## Files Changed Table

| File | Action |
|---|---|
| `src/legacy_modernizer/services/pr_triage.py` | Create |
| `src/legacy_modernizer/backlog/json_store.py` | Edit — add `update_task_meta` |
| `src/legacy_modernizer/services/pr_review_sweep.py` | Edit — integrate triage pass |
| `tests/test_pr_triage.py` | Create |

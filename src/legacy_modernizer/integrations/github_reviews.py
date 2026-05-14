"""GitHub PR review comments — triage + fix loop (planned).

This module is intentionally minimal today. The product direction is:

1. **Fetcher** — list review comments / issue comments on a PR (REST or `gh api`).
2. **Triage agent** — classifies each comment as valid engineering feedback vs noise/out-of-scope.
3. **Verifier agent** — checks proposed fixes against tests and validation profile steps.
4. **Implementer** — applies valid fixes; for invalid comments, posts a polite reply with rationale.

Do not apply review suggestions blindly; always run tests / validation profile steps after edits.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class ReviewCommentStub:
    """Placeholder row until REST/`gh` wiring is added."""

    id: int
    body: str
    path: str | None
    user_login: str | None


def list_pr_review_comments_stub(
    _owner: str, _repo: str, _pr_number: int
) -> list[ReviewCommentStub]:
    """Return no comments until GitHub integration is implemented."""
    return []


def triage_comments_stub(comments: list[ReviewCommentStub]) -> list[dict[str, Any]]:
    """Placeholder: would return {comment_id, valid, rationale, proposed_action}."""
    return [{"id": c.id, "valid": None, "rationale": "not_implemented"} for c in comments]

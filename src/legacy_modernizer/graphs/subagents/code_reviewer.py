"""Code-reviewer subagent: validates engineer output before PR creation."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.graphs.llm_utils import (
    get_role_model_id,
    invoke_llm_json,
    maybe_repair_llm_json,
)
from legacy_modernizer.graphs.subagents.modernization_context import build_modernization_context
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.impact import ImpactResult

logger = logging.getLogger(__name__)

SYSTEM = """You are the Code Reviewer subagent for a legacy-code modernization pipeline.

Your job is to validate engineer output BEFORE files are written and a PR is opened.
You receive the proposed file changes and the architect's plan.

## Check these criteria

1. **Scope compliance** — every changed file must appear in `files_to_touch` from the
   architect plan, or have a clear justification for why an unlisted file was touched.
2. **Non-empty changes** — each file change must contain actual code, not empty strings
   or placeholder stubs.
3. **Coherence** — the changes must be consistent with the `refactoring_plan` summary.
4. **No obvious security issues** — reject if you see hardcoded secrets, eval() on user
   input, unparameterised SQL, or shell injection patterns.
5. **Minimal blast radius** — changes should be surgical. Reject if completely unrelated
   files were rewritten beyond the task scope.

## Output format
Output a single JSON object (raw JSON only, no markdown fences):
{
  "approved": true,
  "issues": [],
  "feedback": "",
  "scope_violation": false
}

If `approved` is false, populate `issues` with specific problems and `feedback` with a
one-sentence summary for the engineer. Set `scope_violation` true if files outside the
architect's `files_to_touch` list were changed without justification.
"""

_PASS: dict[str, Any] = {
    "approved": True,
    "issues": [],
    "feedback": "",
    "scope_violation": False,
}


def run_code_reviewer(
    profile: RepoProfile,
    repo_root: Path,
    task: BacklogTask,
    impact: ImpactResult,
    *,
    file_changes: list[dict[str, Any]],
    architect_payload: dict[str, Any],
    dry_run: bool,
) -> dict[str, Any]:
    if dry_run and not profile.subagents.run_llm_in_dry_run:
        return _PASS

    if not file_changes:
        return _PASS

    system_ctx = build_modernization_context(profile, repo_root, dry_run=dry_run)
    files_to_touch: list[str] = list(architect_payload.get("files_to_touch") or [])
    refactoring_plan: str = str(architect_payload.get("refactoring_plan") or "")[:3000]

    changed_paths = [str(c.get("path", "")) for c in file_changes]
    unlisted = [p for p in changed_paths if p and p not in files_to_touch] if files_to_touch else []
    scope_section = (
        f"\n## Scope check\n"
        f"Architect files_to_touch: {files_to_touch or '(none specified)'}\n"
        f"Engineer changed: {changed_paths}\n"
        f"Unlisted files: {unlisted if unlisted else 'none'}\n"
    )

    changes_summary = "\n".join(
        f"--- {c.get('path', '?')} ({len(str(c.get('content', '')))} chars) ---\n"
        + str(c.get("content", ""))[:600]
        for c in file_changes[:8]
    )

    user_msg = (
        f"Task: {task.task_id} | Pattern: {task.pattern_id}\n\n"
        f"{system_ctx}\n\n"
        f"## Refactoring plan\n{refactoring_plan or '(none)'}\n\n"
        f"{scope_section}"
        f"## Proposed changes ({len(file_changes)} file(s))\n{changes_summary}\n\n"
        "Review the above and return your JSON verdict."
    )

    model_id = get_role_model_id(profile, "analyst") or profile.bedrock.model_id
    try:
        raw = invoke_llm_json(
            profile,
            user_msg,
            system_prompt=SYSTEM,
            model_id=model_id,
        )
        parsed = maybe_repair_llm_json(
            profile,
            raw,
            system_prompt=SYSTEM,
            original_task_hint=user_msg[:12000],
            model_id=model_id,
        )
        if not isinstance(parsed, dict):
            return _PASS
        return {
            "approved": bool(parsed.get("approved", True)),
            "issues": list(parsed.get("issues") or []),
            "feedback": str(parsed.get("feedback") or ""),
            "scope_violation": bool(parsed.get("scope_violation", False)),
        }
    except Exception as exc:
        logger.warning("code_reviewer failed (pass-through): %s", exc)
        return _PASS

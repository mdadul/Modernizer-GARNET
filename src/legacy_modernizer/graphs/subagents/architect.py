"""Architect subagent: structured refactor plan before code generation."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.graphs.llm_utils import (
    invoke_llm_json,
    invoke_llm_json_with_tools,
    maybe_repair_llm_json,
)
from legacy_modernizer.graphs.subagent_schemas import parse_architect_payload
from legacy_modernizer.graphs.subagents.context import read_surrounding_context
from legacy_modernizer.graphs.subagents.modernization_context import build_modernization_context
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.impact import ImpactResult
from legacy_modernizer.tools.agent_tools import ANALYSIS_TOOL_SCHEMAS

logger = logging.getLogger(__name__)

SYSTEM = """You are the Architect subagent. Given a finding, impact summary, analyst notes, \
and modernization targets, produce an implementation plan toward **modern** patterns.

## Before planning — use your tools
1. Use `list_files` to understand the module structure around the finding file.
2. Use `find_imports` to discover what other modules import or reference the affected symbol.
3. Use `read_file` on 1-3 closely related files to understand existing conventions \
(naming, imports, error handling style).
Then produce your plan. `files_to_touch` must contain paths you have verified exist \
(use `list_files` to confirm).

## Output format
Respond with a single JSON object (raw JSON only, no markdown fences):
- refactoring_plan (string, markdown bullet list ok)
- files_to_touch (array of verified repo-relative file paths as strings)
- constraints (array of strings, e.g. "no behavior change", "preserve public API")
- modernization_steps (array of strings): ordered steps toward the target stack
- target_apis (array of strings): concrete APIs, classes, or modules to prefer
- subtasks (array of strings): ordered imperative checklist the Engineer should follow
- test_strategy (string): how to verify correctness (unit tests, integration, manual steps)
- rollback_notes (string): what to check/revert if the change causes issues

Do not output full file contents here — only the plan.
"""


def run_architect(
    profile: RepoProfile,
    repo_root: Path,
    task: BacklogTask,
    impact: ImpactResult,
    analyst_report: dict[str, Any],
    *,
    dry_run: bool,
    planner_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not profile.subagents.enabled:
        return {"refactoring_plan": "", "architect_payload": {}}

    if dry_run and not profile.subagents.run_llm_in_dry_run:
        return {
            "refactoring_plan": "* dry_run: architect LLM skipped\n",
            "architect_payload": {
                "files_to_touch": [],
                "constraints": [],
                "modernization_steps": [],
                "target_apis": [],
                "subtasks": [],
                "test_strategy": "",
                "rollback_notes": "",
            },
        }

    finding = task.findings[0] if task.findings else None
    if not finding:
        return {"refactoring_plan": "", "architect_payload": {}}

    ctx = read_surrounding_context(
        repo_root,
        finding.file_path,
        finding.line,
        profile.subagents.max_file_context_chars,
    )
    mod = build_modernization_context(profile, repo_root, finding.pattern_id, dry_run=dry_run)

    planner_section = ""
    if planner_payload and isinstance(planner_payload, dict) and planner_payload:
        related = planner_payload.get("related_files") or []
        scope = str(planner_payload.get("scope_summary", ""))[:1000]
        approach = str(planner_payload.get("recommended_approach", ""))[:800]
        parts = []
        if scope:
            parts.append(f"Scope: {scope}")
        if related:
            parts.append("Related files (already explored): " + ", ".join(str(f) for f in related[:12]))
        if approach:
            parts.append(f"Recommended approach: {approach}")
        if parts:
            planner_section = "\n\nPlanner pre-analysis:\n" + "\n".join(parts)

    user = f"""pattern_id: {finding.pattern_id}
file: {finding.file_path} line: {finding.line}
snippet: {finding.snippet}

Impact (for planning only):
- blast_radius_score: {impact.blast_radius}
- caller_hits: {len(impact.callers)}
- critical_path_flag: {impact.critical_path}
- rg_sample (first 20 lines): {chr(10).join(impact.callers[:20])}

Analyst report JSON: {analyst_report}

File context:
{ctx or "(none)"}

{mod}{planner_section}

Use your tools (list_files, find_imports, read_file) to explore the codebase before finalizing \
your plan. Verify all paths in files_to_touch actually exist.
"""
    use_tools = profile.subagents.enabled
    if use_tools:
        data = invoke_llm_json_with_tools(
            profile, user, repo_root, ANALYSIS_TOOL_SCHEMAS, system_prompt=SYSTEM
        )
    else:
        data = invoke_llm_json(profile, user, system_prompt=SYSTEM)

    data = maybe_repair_llm_json(
        profile, data, system_prompt=SYSTEM, original_task_hint=user[:12000]
    )
    plan = str(data.get("refactoring_plan", "")).strip()
    try:
        parsed = parse_architect_payload(data)
        payload = parsed.model_dump()
    except Exception:
        payload = {
            "files_to_touch": data.get("files_to_touch") or [],
            "constraints": data.get("constraints") or [],
            "modernization_steps": data.get("modernization_steps") or [],
            "target_apis": data.get("target_apis") or [],
            "subtasks": data.get("subtasks") or [],
            "test_strategy": str(data.get("test_strategy", "")),
            "rollback_notes": str(data.get("rollback_notes", "")),
        }
    logger.info(
        "architect subagent: plan_len=%s files=%s subtasks=%s",
        len(plan),
        len(payload["files_to_touch"]),
        len(payload.get("subtasks") or []),
    )
    return {"refactoring_plan": plan, "architect_payload": payload}

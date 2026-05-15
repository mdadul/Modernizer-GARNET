"""Architect subagent: structured refactor plan before code generation."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.graphs.llm_utils import (
    get_role_model_id,
    invoke_llm_json,
    invoke_llm_json_with_builtin_tools,
    invoke_llm_json_with_middleware,
    maybe_repair_llm_json,
)
from legacy_modernizer.graphs.subagent_schemas import parse_architect_payload
from legacy_modernizer.graphs.subagents.context import read_surrounding_context
from legacy_modernizer.graphs.subagents.modernization_context import build_modernization_context
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.impact import ImpactResult
from legacy_modernizer.tools.agent_tools import make_analysis_tools

logger = logging.getLogger(__name__)

SYSTEM = """You are the Architect subagent. Your plan is the specification the Engineer will \
implement — make it concrete enough that no guessing is required.

## Hard rules
- If the Analyst emitted `go_recommendation: no_go`, respond ONLY with:
  `{"skip": true, "reason": "<copy analyst rationale>", "files_to_touch": [], "subtasks": [], "code_patterns": []}`.
- Every path in `files_to_touch` MUST be verified to exist via your tools before inclusion.
- Your output MUST be raw JSON only — no markdown fences, no prose outside the JSON object.
- `subtasks` must be imperative sentences, each naming a SPECIFIC file and the EXACT change \
  (e.g. "In `src/foo.py` line 42, replace `except:` with `except (ValueError, OSError) as e:`").
- `code_patterns[].before` MUST be verbatim code you read with `read_file_range`.

## Required tool sequence (do NOT skip)
1. **`list_directory_tree`** — FIRST call. Understand module layout.
2. **`find_symbol`** — locate the definition of the function/class being changed.
3. **`read_file_range`** — read the relevant section of each file you plan to touch. \
   Note exact line numbers — subtasks must reference them.
4. **`find_imports`** — find all files that depend on the changed symbol; include \
   callers that need updating in `files_to_touch`.
5. **`search_code`** — find all usages of the legacy pattern; ensure nothing is missed.

## Self-check before finalising JSON
- Each subtask names a specific file + line range + exact change.
- `code_patterns` has at least one entry for the primary finding file.
- `test_strategy` references the Profile validation command(s) if present.
- Every path in `files_to_touch` was confirmed to exist via tools.

## Output schema (raw JSON, all keys required)
```json
{
  "refactoring_plan": "string — markdown bullet list",
  "files_to_touch": ["repo-relative path", "..."],
  "constraints": ["string", "..."],
  "modernization_steps": ["string", "..."],
  "target_apis": ["string", "..."],
  "subtasks": ["imperative step 1", "imperative step 2", "..."],
  "test_strategy": "string",
  "rollback_notes": "string",
  "code_patterns": [
    {
      "file": "repo-relative path",
      "before": "verbatim old code snippet (≤20 lines, read from file with read_file_range)",
      "after": "complete replacement using the modern target API",
      "explanation": "one-line reason for this specific change"
    }
  ]
}
```

## Hard rules for `code_patterns`
- MUST include at least one entry for the primary finding file.
- `before` MUST be verbatim code you read with `read_file_range` — do NOT invent it.
- `after` MUST show the complete replacement that applies the modern pattern.
- Limit to 6 entries maximum.

Do not output full file contents here — only the plan and concrete before/after snippets.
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
    analyst_go: bool = True,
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

    # Hard-stop: skip architect entirely when analyst vetoed the task.
    # Use the pre-resolved boolean from the worker rather than re-parsing the report string.
    if not analyst_go:
        logger.info("architect subagent: skipping — analyst_go=False")
        return {
            "refactoring_plan": "",
            "architect_payload": {
                "files_to_touch": [],
                "constraints": ["analyst vetoed this task"],
                "modernization_steps": [],
                "target_apis": [],
                "subtasks": [],
                "test_strategy": "",
                "rollback_notes": str(analyst_report.get("rationale", ""))[:500],
                "skip": True,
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
    mod = build_modernization_context(profile, repo_root, dry_run=dry_run)

    planner_section = ""
    if planner_payload and isinstance(planner_payload, dict) and planner_payload:
        related = planner_payload.get("related_files") or []
        scope = str(planner_payload.get("scope_summary", ""))[:1000]
        approach = str(planner_payload.get("recommended_approach", ""))[:800]
        parts = []
        if scope:
            parts.append(f"Scope: {scope}")
        if related:
            parts.append(
                "Related files (already explored): " + ", ".join(str(f) for f in related[:12]),
            )
        if approach:
            parts.append(f"Recommended approach: {approach}")
        if parts:
            planner_section = "\n\nPlanner pre-analysis:\n" + "\n".join(parts)

    task_intent = ""
    if task.description:
        task_intent = f"## Task intent\n{task.description}\n"
        if task.implementation_notes:
            task_intent += "Implementation notes:\n" + "\n".join(
                f"- {n}" for n in task.implementation_notes
            ) + "\n"

    user = f"""{task_intent}pattern_id: {finding.pattern_id}
file: {finding.file_path} line: {finding.line}
snippet: {finding.snippet}

Impact (for planning only — do not invent numbers):
- blast_radius_score: {impact.blast_radius}
- caller_hits: {len(impact.callers)}
- critical_path_flag: {impact.critical_path}
- caller sample (first 20): {chr(10).join(impact.callers[:20])}

Analyst report:
{analyst_report}

Initial file context (may be partial):
{ctx or "(none)"}

{mod}{planner_section}

## Required tool usage
1. Call `list_directory_tree` on the directory of {finding.file_path!r} first.
2. Call `find_symbol` to locate the definition of the relevant function/class.
3. Call `read_file_range` to read each file you plan to touch before listing it.
4. Call `find_imports` on the affected symbol to verify blast radius.
5. Only after these checks: produce your plan JSON.
"""
    model_id = get_role_model_id(profile, "architect")
    use_tools = profile.subagents.enabled
    if use_tools and profile.subagents.use_builtin_tools:
        data = invoke_llm_json_with_builtin_tools(
            profile, user, repo_root, system_prompt=SYSTEM, read_only=True, model_id=model_id
        )
    elif use_tools:
        data = invoke_llm_json_with_middleware(
            profile, user, make_analysis_tools(repo_root, profile), system_prompt=SYSTEM,
            model_id=model_id, role="architect",
        )
    else:
        data = invoke_llm_json(profile, user, system_prompt=SYSTEM, model_id=model_id)

    data = maybe_repair_llm_json(
        profile, data, system_prompt=SYSTEM, original_task_hint=user[:12000], model_id=model_id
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

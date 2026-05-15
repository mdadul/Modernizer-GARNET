"""Planner subagent: broad codebase scope mapping before Analyst risk assessment."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.graphs.llm_utils import (
    get_role_model_id,
    invoke_llm_json_with_builtin_tools,
    invoke_llm_json_with_middleware,
    maybe_repair_llm_json,
)
from legacy_modernizer.graphs.subagents.context import read_surrounding_context
from legacy_modernizer.graphs.subagents.modernization_context import build_modernization_context
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.impact import ImpactResult
from legacy_modernizer.tools.agent_tools import make_analysis_tools

logger = logging.getLogger(__name__)

SYSTEM = """You are the Planner subagent for a legacy-code modernization pipeline.

Your job is to **map the full scope** of a modernization task BEFORE the Analyst makes a \
risk decision. Use your tools aggressively to understand the codebase.

## Required tool sequence (do NOT skip steps)
1. **`list_directory_tree`** — call this FIRST on the directory containing the finding file \
and on the repo root. Understand the module layout before reading any file.
2. **`read_file_range`** or **`read_file`** — read the finding file. Use `find_symbol` first \
to locate the relevant function/class, then `read_file_range` to read just that section.
3. **`find_imports`** — discover which other files import or reference the affected \
symbol/module. This drives your blast-radius estimate.
4. **`search_code`** — find ALL usages of the legacy pattern across the repo (no --max-count \
limit). Review at least the first 30 matches before summarizing.
5. **`find_symbol`** — if the finding involves a function or class, find its definition \
site(s) to understand the full interface.
6. Synthesize: what is the true blast radius? What is the recommended approach?
7. Reconcile with **Modernization targets** and **Profile validation** in the user message — \
your `recommended_approach` and `risk_areas` must not contradict migration hints, \
`avoid_in_fix`, or listed validation commands.

## Output format
Output a single JSON object (raw JSON only, no markdown fences):
- scope_summary (string): what files are actually affected and why, with concrete file counts
- related_files (array of strings): repo-relative paths you read or found relevant
- dependency_chain (array of strings): ordered chain from finding file to top-level callers
- risk_areas (array of strings): specific concerns for the Analyst (name blast-radius drivers, \
critical-path keywords, and any validation/test gaps you observed)
- recommended_approach (string): high-level modernization strategy based on what you found
"""


def run_planner(
    profile: RepoProfile,
    repo_root: Path,
    task: BacklogTask,
    impact: ImpactResult,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    """Run the Planner subagent to map codebase scope before Analyst."""
    if not profile.subagents.enabled or not profile.subagents.planner_enabled:
        return {"planner_payload": {}}

    if dry_run and not profile.subagents.run_llm_in_dry_run:
        return {
            "planner_payload": {
                "scope_summary": "dry_run stub",
                "related_files": [],
                "dependency_chain": [],
                "risk_areas": [],
                "recommended_approach": "",
            }
        }

    finding = task.findings[0] if task.findings else None
    if not finding:
        return {"planner_payload": {}}

    ctx = read_surrounding_context(
        repo_root,
        finding.file_path,
        finding.line,
        profile.subagents.max_file_context_chars,
    )
    mod = build_modernization_context(profile, repo_root, dry_run=dry_run)

    caller_sample = "\n".join(impact.callers[:30])
    task_intent = ""
    if task.description:
        task_intent = f"\n## Task intent\n{task.description}\n"
        if task.implementation_notes:
            task_intent += "Implementation notes:\n" + "\n".join(
                f"- {n}" for n in task.implementation_notes
            ) + "\n"

    user = f"""Map the full scope of this modernization task.
{task_intent}
Finding:
- file: {finding.file_path}
- line: {finding.line}
- pattern_id: {finding.pattern_id}
- snippet: {finding.snippet}

Known impact (from ripgrep):
- blast_radius_score: {impact.blast_radius}
- caller_hits: {len(impact.callers)}
- critical_path_flag: {impact.critical_path}
- caller sample:
{caller_sample or "(none)"}

File context (surrounding code):
{ctx or "(none)"}

{mod}

Use your tools (list_files, read_file, find_imports, search_code) to deeply understand \
the codebase before answering. Explore at least 3-5 files.
"""

    model_id = get_role_model_id(profile, "planner")
    if profile.subagents.use_builtin_tools:
        data = invoke_llm_json_with_builtin_tools(
            profile, user, repo_root, system_prompt=SYSTEM, read_only=True, model_id=model_id
        )
    else:
        data = invoke_llm_json_with_middleware(
            profile, user, make_analysis_tools(repo_root, profile), system_prompt=SYSTEM,
            model_id=model_id, role="planner",
        )
    data = maybe_repair_llm_json(
        profile, data, system_prompt=SYSTEM, original_task_hint=user[:12000], model_id=model_id
    )

    payload: dict[str, Any] = {
        "scope_summary": str(data.get("scope_summary", ""))[:2000],
        "related_files": [str(f) for f in (data.get("related_files") or [])[:24]],
        "dependency_chain": [str(d) for d in (data.get("dependency_chain") or [])[:16]],
        "risk_areas": [str(r) for r in (data.get("risk_areas") or [])[:12]],
        "recommended_approach": str(data.get("recommended_approach", ""))[:1500],
    }
    logger.info(
        "planner subagent: related_files=%s risk_areas=%s",
        len(payload["related_files"]),
        len(payload["risk_areas"]),
    )
    return {"planner_payload": payload}

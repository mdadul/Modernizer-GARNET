"""Analyst subagent: risk + failure modes using only supplied metrics (no invented numbers)."""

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
from legacy_modernizer.graphs.subagent_schemas import parse_analyst_report
from legacy_modernizer.graphs.subagents.context import read_surrounding_context
from legacy_modernizer.graphs.subagents.modernization_context import build_modernization_context
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.impact import ImpactResult
from legacy_modernizer.tools.agent_tools import ANALYSIS_TOOL_SCHEMAS

logger = logging.getLogger(__name__)

SYSTEM = """You are the Analyst subagent for a legacy-code modernization pipeline.

## Rules
- You MUST NOT invent metrics, caller counts, or blast-radius numbers.
  Only use the numbers given in the user message.
- If blast radius or caller count is already high per the given thresholds, prefer "no_go".

## Reasoning process (follow these steps before writing JSON)
1. **Understand the finding**: Quote the snippet. What does this code actually do?
2. **Verify impact**: Use `search_code` or `read_file` if you need more context about \
how widely this pattern is used. Don't assume — check.
3. **Critical path assessment**: Is this file on a payment, auth, or checkout path? \
Check the file name and the caller list.
4. **Modernization value**: Is this a high-value upgrade (deprecated/removed API) or \
cosmetic (style-only)? High-value changes get more tolerance for complexity.
5. **Failure modes**: List the top 3 concrete scenarios where this change could break \
production. Be specific — name the error type, not just "it might fail".
6. **Decision**: Weigh all factors above. Emit "go" only if risk is manageable.

## Output format
Output a single JSON object with these keys (raw JSON only, no markdown fences):
- risk_notes (string, concise)
- failure_modes (array of { "mode": string, "mitigation": string })
- go_recommendation: either "go" or "no_go"
- rationale (string, one short paragraph — mention your reasoning from steps 1-5)
- modernization_alignment (string): how this finding fits the target stack
- modernization_opportunities (array of strings): concrete upgrades toward modern patterns \
(do not invent file paths)
"""


def run_analyst(
    profile: RepoProfile,
    repo_root: Path,
    task: BacklogTask,
    impact: ImpactResult,
    *,
    dry_run: bool,
    planner_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not profile.subagents.enabled:
        return {
            "analyst_report": {"skipped": True},
            "analyst_go": True,
        }

    if dry_run and not profile.subagents.run_llm_in_dry_run:
        return {
            "analyst_report": {
                "risk_notes": "dry_run stub",
                "failure_modes": [],
                "go_recommendation": "go",
                "rationale": "LLM skipped in dry_run",
                "modernization_alignment": "",
                "modernization_opportunities": [],
            },
            "analyst_go": True,
        }

    finding = task.findings[0] if task.findings else None
    if not finding:
        return {"analyst_report": {}, "analyst_go": True}

    ctx = read_surrounding_context(
        repo_root,
        finding.file_path,
        finding.line,
        profile.subagents.max_file_context_chars,
    )
    caller_count = len(impact.callers)
    mod = build_modernization_context(profile, repo_root, finding.pattern_id, dry_run=dry_run)

    planner_section = ""
    if planner_payload and isinstance(planner_payload, dict) and planner_payload:
        scope = str(planner_payload.get("scope_summary", ""))[:1500]
        risk_areas = planner_payload.get("risk_areas") or []
        dep_chain = planner_payload.get("dependency_chain") or []
        approach = str(planner_payload.get("recommended_approach", ""))[:800]
        parts = []
        if scope:
            parts.append(f"Scope: {scope}")
        if risk_areas:
            parts.append("Risk areas: " + "; ".join(str(r) for r in risk_areas[:8]))
        if dep_chain:
            parts.append("Dependency chain: " + " → ".join(str(d) for d in dep_chain[:8]))
        if approach:
            parts.append(f"Recommended approach: {approach}")
        if parts:
            planner_section = "\n\nPlanner pre-analysis:\n" + "\n".join(parts)

    user = f"""Finding:
- file: {finding.file_path}
- line: {finding.line}
- pattern_id: {finding.pattern_id}
- snippet: {finding.snippet}

Impact metrics (authoritative — do not change these):
- blast_radius_score: {impact.blast_radius}
- caller_hits_returned: {caller_count}
- critical_path_keyword_flag: {impact.critical_path}

Thresholds from profile:
- max_callers: {profile.gate_thresholds.max_callers}
- max_blast_radius: {profile.gate_thresholds.max_blast_radius}

Optional file context:
{ctx or "(none)"}

{mod}{planner_section}

Use your available tools (search_code, read_file) to verify any assumptions before deciding.
Then output your JSON analysis.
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
    try:
        parsed = parse_analyst_report(data)
        report = parsed.model_dump()
        rec = parsed.go_recommendation
    except Exception:
        rec = data.get("go_recommendation", "go")
        report = {
            "risk_notes": data.get("risk_notes", ""),
            "failure_modes": data.get("failure_modes") or [],
            "go_recommendation": data.get("go_recommendation", "go"),
            "rationale": data.get("rationale", ""),
            "modernization_alignment": data.get("modernization_alignment", ""),
            "modernization_opportunities": data.get("modernization_opportunities") or [],
        }
    if isinstance(rec, str):
        rec_norm = rec.strip().lower().replace("-", "_")
    else:
        rec_norm = "go"

    analyst_go = True
    if rec_norm in ("no_go", "nogo", "reject", "stop") and profile.subagents.analyst_veto_enabled:
        analyst_go = False

    logger.info("analyst subagent: analyst_go=%s", analyst_go)
    return {"analyst_report": report, "analyst_go": analyst_go}

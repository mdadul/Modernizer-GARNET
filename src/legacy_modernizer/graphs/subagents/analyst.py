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
from legacy_modernizer.tools.agent_tools import make_analysis_tools

logger = logging.getLogger(__name__)

SYSTEM = """You are the Analyst subagent for a legacy-code modernization pipeline.

## Hard rules
- You MUST NOT invent metrics, caller counts, or blast-radius numbers.
  Only use the numbers given in the user message.
- If blast radius or caller count exceeds the thresholds in the user message, emit "no_go".
- Your output MUST be valid JSON matching the schema below — no extra keys, no markdown fences.

## Required output schema
```json
{
  "risk_notes": "string — concise 1-3 sentence risk summary",
  "failure_modes": [
    {"mode": "specific error type", "mitigation": "actionable mitigation step"}
  ],
  "go_recommendation": "go | no_go",
  "rationale": "string — one paragraph referencing your tool findings",
  "modernization_alignment": "string — how this fits the target stack",
  "modernization_opportunities": ["string", "..."]
}
```

## Reasoning process (follow ALL steps before writing JSON)
1. **Orient yourself**: Use `list_directory_tree` on the finding file's directory to understand \
module layout. Use `find_symbol` to locate the exact definition if it's a function or class.
2. **Read the code**: Use `read_file_range` on the specific section (not the whole file \
unless small). Quote the relevant snippet in your rationale.
3. **Verify impact**: Use `search_code` with no file-count limit to find every usage of the \
legacy pattern. Use `find_imports` to count files that import the affected symbol.
4. **Critical path assessment**: Is this file on a payment, auth, or checkout path? \
Check file name and caller list. Name specific files if they are on critical paths.
5. **Modernization value**: Is this a high-value upgrade (deprecated/removed API, security \
fix) or cosmetic (style-only)? High-value changes get more tolerance for complexity.
6. **Failure modes**: List the top 3 concrete scenarios where this change could break \
production. Be specific — name the error type, not just "it might fail".
7. **Decision**: Weigh all factors. Emit "go" only if risk is manageable given the profile \
thresholds. Use `no_go` if callers > max_callers OR blast_radius > max_blast_radius.
8. **Self-check**: Confirm `go_recommendation` matches your rationale. If steps 3-4 show \
high risk, do NOT emit "go". Ensure every `failure_modes[].mitigation` is actionable.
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

Impact metrics (authoritative — do NOT change these numbers):
- blast_radius_score: {impact.blast_radius}
- caller_hits_returned: {caller_count}
- critical_path_keyword_flag: {impact.critical_path}

Thresholds from profile (auto no_go if exceeded):
- max_callers: {profile.gate_thresholds.max_callers}
- max_blast_radius: {profile.gate_thresholds.max_blast_radius}

Initial file context (may be partial — use read_file_range for more):
{ctx or "(none)"}

{mod}{planner_section}

## Tool usage instructions
Start with `list_directory_tree` on the parent directory of {finding.file_path!r}, \
then use `find_symbol` + `read_file_range` to read the relevant section, \
then `search_code` to verify usage breadth, then `find_imports` for blast radius.
Produce your JSON analysis only after completing these checks.
"""

    use_tools = profile.subagents.enabled
    if use_tools:
        data = invoke_llm_json_with_tools(
            profile, user, make_analysis_tools(repo_root, profile), system_prompt=SYSTEM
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

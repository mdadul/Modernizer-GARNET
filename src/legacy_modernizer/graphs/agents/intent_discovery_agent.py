"""LLM-driven discovery agent: explores codebase from analysis_guidance."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from legacy_modernizer.backlog.models import Finding
from legacy_modernizer.graphs.llm_utils import get_role_model_id, invoke_llm_json_with_middleware
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.scanner import _finding_id, _snippet_hash
from legacy_modernizer.tools.agent_tools import make_analysis_tools

logger = logging.getLogger(__name__)


def _build_system_prompt(guidance: str, profile: RepoProfile) -> str:
    m = profile.modernization
    principles = "\n".join(f"- {p}" for p in m.principles if p.strip())
    max_tasks = profile.guardrails.intent_discovery_max_tasks
    return (
        "You are the Intent Discovery agent. Find all files in this repository "
        "matching the operator's modernization goal.\n\n"
        f"Operator goal:\n{guidance}\n\n"
        f"Repository language: {profile.language}\n\n"
        f"Modernization context:\n{principles}\n\n"
        "Use the available tools to explore the codebase. "
        f'When done, respond with a JSON object: {{"findings": [...]}}\n\n'
        "Rules:\n"
        "- Only include files you have actually read or searched and confirmed match the goal\n"
        "- Do not invent file paths; only use paths returned by tools\n"
        "- Each finding must have: file_path, line (best estimate), description, rationale, severity\n"
        f"- Limit to the {max_tasks} most important findings (highest value / highest risk first)\n"
        "- Exclude node_modules, dist, vendor, build, and generated files\n"
        "- Never read files outside the repository root\n"
    )


def _validate_finding(root: Path, guidance: str, raw: dict) -> Finding | None:
    file_path = (raw.get("file_path") or "").strip()
    if not file_path:
        logger.warning("intent_discover: rejected — empty file_path")
        return None
    abs_path = (root / file_path).resolve()
    if not abs_path.is_file():
        logger.warning("intent_discover: rejected — does not exist: %s", file_path)
        return None
    if not str(abs_path).startswith(str(root.resolve())):
        logger.warning("intent_discover: rejected — path traversal: %s", file_path)
        return None

    line = max(1, int(raw.get("line") or 1))
    slug = re.sub(r"\W+", "_", guidance[:40].lower()).strip("_")
    pattern_id = f"intent:{slug}"
    snippet = (raw.get("description") or "")[:240]
    sh = _snippet_hash(snippet)
    return Finding(
        id=_finding_id(file_path, line, pattern_id, sh),
        file_path=file_path,
        line=line,
        pattern_id=pattern_id,
        snippet=snippet,
        snippet_hash=sh,
        severity=raw.get("severity", "warning"),
    )


def run_intent_discovery(
    root: Path,
    profile: RepoProfile,
    guidance: str,
    dry_run: bool,
) -> list[Finding]:
    if dry_run and not profile.subagents.run_llm_in_dry_run:
        logger.info("intent_discover: dry_run=True, run_llm_in_dry_run=False — skipping Bedrock")
        return []

    system_prompt = _build_system_prompt(guidance, profile)
    user_prompt = f"Repository root: {root}\n\nFind all files matching the operator goal."
    tools = make_analysis_tools(root, profile)

    result = invoke_llm_json_with_middleware(
        profile,
        user_prompt,
        tools,
        system_prompt=system_prompt,
        max_rounds=profile.guardrails.intent_discovery_max_tool_calls,
        model_id=get_role_model_id(profile, "intent_discovery"),
        role="discovery",
    )

    raw = result.get("findings", [])[:profile.guardrails.intent_discovery_max_tasks]
    validated = [f for f in (_validate_finding(root, guidance, r) for r in raw) if f]
    logger.info("intent_discover: %d/%d findings validated", len(validated), len(raw))
    return validated

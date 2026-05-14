"""Governance agent: Bedrock-authored checklist with template fallback."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from legacy_modernizer.graphs.llm_utils import invoke_llm_text
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.governance_checklist import render_governance_markdown
from legacy_modernizer.services.guardrails import redact_secrets_in_text
from legacy_modernizer.services.repo_agent_context import format_repo_operator_context_section

logger = logging.getLogger(__name__)

GOVERNANCE_SYSTEM = (
    "You are the Governance agent for a legacy-code modernization program.\n\n"
    "Output GitHub-flavored Markdown only (no JSON, no preamble). Use these exact "
    "level-2 headers in order:\n"
    "## Executive summary\n"
    "## Dos\n"
    "## Don'ts\n"
    "## Best practices for the target stack\n"
    "## Per-pattern guidance\n"
    "## Automation and review gates\n\n"
    "Rules:\n"
    "- Ground every bullet in the profile and pattern-doc facts in the user message. "
    "Do not invent file paths, line numbers, or metrics not supplied.\n"
    "- Prefer concrete checklists using `- [ ]` for actionable items.\n"
    "- Call out security, reliability, and review expectations explicitly.\n"
    "- Tie **Per-pattern guidance** bullets to the pattern ids and facts from the payload; "
    "readers should see which pattern each rule applies to.\n"
)


def _pattern_docs_block(profile: RepoProfile, paths: list[Path]) -> str:
    cap = profile.guardrails.pattern_doc_max_chars_per_file
    parts: list[str] = []
    for p in paths:
        if not p.is_file():
            parts.append(f"### MISSING: {p}\n")
            continue
        text = redact_secrets_in_text(p.read_text(encoding="utf-8", errors="replace").strip())
        if len(text) > cap:
            text = text[:cap] + "\n\n… (truncated)"
        parts.append(f"### File: {p}\n\n{text}\n")
    return "\n".join(parts)


def _profile_block(profile: RepoProfile) -> str:
    patterns = [
        {
            "id": p.id,
            "description": p.description,
            "modern_equivalent": p.modern_equivalent,
            "migration_hints": p.migration_hints,
            "avoid_in_fix": p.avoid_in_fix,
            "priority": p.priority,
        }
        for p in profile.patterns
    ]
    payload = {
        "profile_name": profile.name,
        "language": profile.language,
        "modernization": {
            "target_php": profile.modernization.target_php,
            "framework": profile.modernization.framework,
            "principles": profile.modernization.principles,
            "libraries_preferred": profile.modernization.libraries_preferred,
            "reference_urls": profile.modernization.reference_urls,
        },
        "patterns": patterns,
    }
    return json.dumps(payload, indent=2)


def run_governance_markdown(
    profile: RepoProfile,
    pattern_doc_paths: list[Path],
    *,
    dry_run: bool = False,
    force_template: bool = False,
    repo_root: Path | None = None,
) -> str:
    """Return governance markdown: Bedrock when enabled, else deterministic template."""
    template = render_governance_markdown(profile, pattern_doc_paths)
    if force_template or not profile.agents.governance_llm_enabled:
        return template
    if dry_run and not profile.subagents.run_llm_in_dry_run:
        return template

    operator_docs = ""
    if repo_root is not None:
        operator_docs = format_repo_operator_context_section(
            profile, repo_root, dry_run=dry_run
        )

    user = f"""Repository profile (authoritative JSON):
{_profile_block(profile)}

User-supplied pattern documentation (may be empty):
{_pattern_docs_block(profile, pattern_doc_paths)}

Repo-local operator markdown (may be empty):
{operator_docs or "(none)"}

Write the governance Markdown document now.
"""
    llm = invoke_llm_text(profile, user, system_prompt=GOVERNANCE_SYSTEM)
    if len(llm) < profile.guardrails.min_governance_llm_chars:
        logger.info("governance agent: short or empty LLM output; using template fallback")
        return template
    return llm

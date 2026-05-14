"""Discovery agent: rank/filter regex findings (Bedrock + optional governance doc)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.models import Finding
from legacy_modernizer.graphs.llm_utils import bedrock_config, invoke_llm_json
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.guardrails import redact_secrets_in_text
from legacy_modernizer.services.repo_agent_context import format_repo_operator_context_section

logger = logging.getLogger(__name__)

DISCOVERY_SYSTEM = (
    "You are the Discovery refinement agent. You receive regex scan findings and "
    "optional governance notes.\n\n"
    "Output a single JSON object with keys:\n"
    "- finding_ids: array of strings (subset of ids given in the user message), "
    "best remediation value first\n"
    "- exclusions: array of objects { \"finding_id\": string, \"reason\": string } "
    "for dropped ids (optional)\n\n"
    "Rules:\n"
    "- Never invent finding ids; only use ids from the user payload.\n"
    "- Respect max_keep: finding_ids length must not exceed max_keep (if max_keep > 0).\n"
    "- Prefer findings that align with governance priorities and higher user impact.\n"
)


def _max_keep(raw: Any) -> int | None:
    if isinstance(raw, int) and raw > 0:
        return raw
    if isinstance(raw, str) and raw.isdigit():
        v = int(raw)
        return v if v > 0 else None
    return None


def _governance_excerpt(path: Path | None, *, limit: int) -> str:
    if path is None or not path.is_file():
        return "(no governance document)"
    text = redact_secrets_in_text(path.read_text(encoding="utf-8", errors="replace").strip())
    if len(text) > limit:
        return text[:limit] + "\n\n… (truncated)"
    return text


def refine_findings_with_llm(
    profile: RepoProfile,
    findings: list[Finding],
    *,
    governance_path: Path | None,
    repo_root: Path | None = None,
    max_new_tasks: Any = None,
    dry_run: bool = False,
) -> list[Finding]:
    """Optionally reorder/filter findings before backlog merge."""
    if not profile.agents.discovery_llm_enabled or not findings:
        return findings
    if dry_run and not profile.subagents.run_llm_in_dry_run:
        return findings

    region, _model = bedrock_config(profile)
    if not region:
        logger.info("discovery agent: no AWS region; skipping refinement")
        return findings

    max_keep = _max_keep(max_new_tasks)
    gr = profile.guardrails
    cap_send = gr.discovery_max_findings_per_llm_batch
    batch = findings[:cap_send]
    snip = gr.discovery_snippet_chars
    payload_findings = [
        {
            "id": f.id,
            "file_path": f.file_path,
            "line": f.line,
            "pattern_id": f.pattern_id,
            "snippet": redact_secrets_in_text((f.snippet or "")[:snip]),
            "severity": f.severity,
        }
        for f in batch
    ]
    note = (
        f"Note: at most {cap_send} findings were sent "
        f"({len(batch)} in this batch); prioritize within this set."
    )
    operator_docs = ""
    if repo_root is not None:
        operator_docs = format_repo_operator_context_section(
            profile, repo_root, dry_run=dry_run
        )
    user = f"""max_keep: {max_keep if max_keep is not None else len(batch)}
collection_context: optional monthly batching may apply downstream.

Governance excerpt:
{_governance_excerpt(governance_path, limit=profile.guardrails.discovery_governance_excerpt_chars)}

Repo operator / agent markdown (may be empty):
{operator_docs or "(none)"}

Findings (JSON array, ids are authoritative):
{json.dumps(payload_findings, indent=2)}

{note}
"""
    data = invoke_llm_json(profile, user, system_prompt=DISCOVERY_SYSTEM)
    if not isinstance(data, dict) or data.get("_error"):
        logger.info("discovery agent: LLM JSON missing or error; keeping scan order")
        return _apply_cap(findings, max_keep)

    raw_ids = data.get("finding_ids")
    if not isinstance(raw_ids, list):
        return _apply_cap(findings, max_keep)

    by_id = {f.id: f for f in findings}
    ordered: list[Finding] = []
    for x in raw_ids:
        if not isinstance(x, str):
            continue
        if x in by_id and x not in {f.id for f in ordered}:
            ordered.append(by_id[x])

    if not ordered:
        return _apply_cap(findings, max_keep)

    seen = {f.id for f in ordered}
    rest = [f for f in findings if f.id not in seen]
    merged = ordered + rest
    return _apply_cap(merged, max_keep)


def _apply_cap(findings: list[Finding], max_keep: int | None) -> list[Finding]:
    if max_keep is None or max_keep <= 0:
        return findings
    return findings[:max_keep]

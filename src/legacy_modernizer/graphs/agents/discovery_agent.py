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
    "- When governance or operator notes conflict with a finding, exclude it with a clear "
    "reason or rank it lower — do not ignore explicit constraints.\n"
    "- De-duplicate near-identical findings in the same file (same root issue); keep the "
    "strongest id and exclude duplicates with brief reasons.\n"
    "- Order finding_ids by **value/risk balance**: deprecations, security-sensitive paths, "
    "and high-traffic modules before cosmetic or duplicate hits.\n"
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
    snip = gr.discovery_snippet_chars
    operator_docs = ""
    if repo_root is not None:
        operator_docs = format_repo_operator_context_section(
            profile, repo_root, dry_run=dry_run
        )
    gov_excerpt = _governance_excerpt(
        governance_path, limit=profile.guardrails.discovery_governance_excerpt_chars
    )

    by_id = {f.id: f for f in findings}
    all_ordered_ids: list[str] = []
    seen_ordered: set[str] = set()

    # Process ALL findings in batches so the full set gets LLM ordering,
    # not just the first cap_send items.
    for batch_start in range(0, len(findings), cap_send):
        batch = findings[batch_start : batch_start + cap_send]
        batch_num = batch_start // cap_send + 1
        total_batches = (len(findings) + cap_send - 1) // cap_send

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
            f"Batch {batch_num}/{total_batches}: {len(batch)} findings in this request "
            f"(total {len(findings)} findings across all batches). "
            "Prioritize within this batch only."
        )
        user = f"""max_keep: {max_keep if max_keep is not None else len(findings)}
collection_context: optional monthly batching may apply downstream.

Governance excerpt:
{gov_excerpt}

Repo operator / agent markdown (may be empty):
{operator_docs or "(none)"}

Findings (JSON array, ids are authoritative):
{json.dumps(payload_findings, indent=2)}

{note}
"""
        data = invoke_llm_json(profile, user, system_prompt=DISCOVERY_SYSTEM)
        if not isinstance(data, dict) or data.get("_error"):
            logger.info(
                "discovery agent: LLM JSON error on batch %s/%s; appending in scan order",
                batch_num, total_batches,
            )
            for f in batch:
                if f.id not in seen_ordered:
                    seen_ordered.add(f.id)
                    all_ordered_ids.append(f.id)
            continue

        raw_ids = data.get("finding_ids")
        if not isinstance(raw_ids, list):
            for f in batch:
                if f.id not in seen_ordered:
                    seen_ordered.add(f.id)
                    all_ordered_ids.append(f.id)
            continue

        for x in raw_ids:
            if isinstance(x, str) and x in by_id and x not in seen_ordered:
                seen_ordered.add(x)
                all_ordered_ids.append(x)

        # Append any batch items the LLM excluded (preserving scan order for remainder)
        for f in batch:
            if f.id not in seen_ordered:
                seen_ordered.add(f.id)
                all_ordered_ids.append(f.id)

    ordered_findings = [by_id[fid] for fid in all_ordered_ids if fid in by_id]
    if not ordered_findings:
        return _apply_cap(findings, max_keep)
    return _apply_cap(ordered_findings, max_keep)


def _apply_cap(findings: list[Finding], max_keep: int | None) -> list[Finding]:
    if max_keep is None or max_keep <= 0:
        return findings
    return findings[:max_keep]

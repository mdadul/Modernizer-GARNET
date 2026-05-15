"""LLM-driven discovery agent: explores codebase from analysis_guidance."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from legacy_modernizer.backlog.models import BacklogTask, Finding
from legacy_modernizer.graphs.llm_utils import get_role_model_id, invoke_llm_json_with_middleware
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.scanner import _finding_id, _snippet_hash
from legacy_modernizer.tools.agent_tools import make_analysis_tools

logger = logging.getLogger(__name__)

# Categories the LLM may assign — kept in sync with BacklogTask.category Literal.
_VALID_CATEGORIES = {"legacy_refactor", "test_coverage", "security", "performance", "deprecation", "style"}
_VALID_SEVERITIES = {"info", "warning", "error"}
_VALID_PRIORITIES = {"high", "medium", "low"}


def _build_system_prompt(guidance: str, profile: RepoProfile) -> str:
    m = profile.modernization
    principles = "\n".join(f"- {p}" for p in m.principles if p.strip())
    max_tasks = profile.guardrails.intent_discovery_max_tasks
    lang = (profile.language or "this").strip()

    return f"""You are the Intent Discovery agent. Your job is to find legacy code and \
test-coverage gaps in a {lang} codebase that need to be modernized or tested.

## Operator goal
{guidance}

## Modernization principles
{principles}

## Your task
Use the available tools to explore the codebase. Search for:
1. Legacy patterns, deprecated API usage, and code that needs modernization
2. Files or modules with NO associated test files (test-coverage gaps)
3. Security-sensitive code paths using outdated patterns
4. Performance bottlenecks using legacy idioms

For EACH finding you must produce a structured agile ticket with ALL of the following fields.

## Output format
When done, respond with a JSON object:
{{
  "findings": [
    {{
      "file_path": "relative/path/to/file.py",
      "line": 42,
      "severity": "warning",
      "category": "legacy_refactor",
      "title": "Short imperative ticket title (≤ 80 chars)",
      "description": "One sentence: what legacy issue or gap exists and why it matters.",
      "rationale": "Why this finding is worth a ticket — business or technical risk.",
      "user_story": "As a developer, I want to [goal] so that [benefit].",
      "acceptance_criteria": [
        "Specific, verifiable done condition 1",
        "Specific, verifiable done condition 2",
        "Existing tests pass after the change."
      ],
      "technical_notes": [
        "Concrete implementation hint or API to use",
        "Pattern to follow or avoid"
      ],
      "estimate_points": 3,
      "priority_label": "medium"
    }}
  ]
}}

## Field rules
- `file_path`: repo-relative path from a tool result — never invented
- `line`: best line estimate (1 if unknown)
- `severity`: one of info / warning / error
- `category`: one of legacy_refactor / test_coverage / security / performance / deprecation / style
- `title`: imperative, ≤ 80 chars, no trailing period
- `description`: one sentence, plain English
- `user_story`: "As a [role], I want [goal] so that [benefit]." — concrete, not generic
- `acceptance_criteria`: 2–5 bullets, each verifiable and unambiguous
- `technical_notes`: 1–4 bullets: specific APIs, patterns, or constraints for the engineer
- `estimate_points`: integer 1–8 (story points); 1=trivial rename, 3=moderate refactor, 5=complex rewrite, 8=cross-cutting change
- `priority_label`: high / medium / low

## Hard rules
- Only include files you have actually read or searched and confirmed match the goal
- Never invent file paths; only use paths returned by tools
- Limit to the {max_tasks} most important findings (highest value / highest risk first)
- Exclude node_modules, dist, vendor, build, and generated files
- Never read files outside the repository root
- For test_coverage findings: confirm the production file exists and has no corresponding test file before reporting
"""


def _validate_finding(root: Path, guidance: str, raw: dict) -> tuple[Finding, dict] | None:
    """Validate raw LLM finding; returns (Finding, ticket_extras) or None."""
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
    finding = Finding(
        id=_finding_id(file_path, line, pattern_id, sh),
        file_path=file_path,
        line=line,
        pattern_id=pattern_id,
        snippet=snippet,
        snippet_hash=sh,
        severity=raw.get("severity", "warning") if raw.get("severity") in _VALID_SEVERITIES else "warning",
    )

    # Collect the structured ticket extras for the task layer to merge in
    ticket_extras = {
        "title": (raw.get("title") or "")[:80],
        "user_story": raw.get("user_story") or "",
        "acceptance_criteria": [
            str(c) for c in (raw.get("acceptance_criteria") or []) if c
        ][:6],
        "technical_notes": [
            str(n) for n in (raw.get("technical_notes") or []) if n
        ][:6],
        "rationale": raw.get("rationale") or "",
        "category": raw.get("category") if raw.get("category") in _VALID_CATEGORIES else "legacy_refactor",
        "estimate_points": int(raw.get("estimate_points") or 0),
        "priority_label": raw.get("priority_label") if raw.get("priority_label") in _VALID_PRIORITIES else "medium",
    }
    return finding, ticket_extras


def run_intent_discovery(
    root: Path,
    profile: RepoProfile,
    guidance: str,
    dry_run: bool,
) -> list[Finding]:
    import os
    if dry_run and not profile.subagents.run_llm_in_dry_run:
        logger.info("intent_discover: dry_run=True, run_llm_in_dry_run=False — skipping Bedrock")
        return []

    region = (profile.bedrock.region or "").strip() or os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    if not region:
        logger.error(
            "intent_discover: SKIPPED — no AWS region configured. "
            "Set `bedrock.region` in the profile YAML or export AWS_REGION=<region>. "
            "Without this, the LLM discovery agent cannot run and 0 findings will be produced."
        )
        return []

    system_prompt = _build_system_prompt(guidance, profile)
    user_prompt = f"Repository root: {root}\n\nFind all files matching the operator goal."
    tools = make_analysis_tools(root, profile)

    logger.info(
        "intent_discover: starting LLM agent (model=%s, max_rounds=%d, max_tasks=%d)",
        get_role_model_id(profile, "intent_discovery"),
        profile.guardrails.intent_discovery_max_tool_calls,
        profile.guardrails.intent_discovery_max_tasks,
    )

    result = invoke_llm_json_with_middleware(
        profile,
        user_prompt,
        tools,
        system_prompt=system_prompt,
        max_rounds=profile.guardrails.intent_discovery_max_tool_calls,
        model_id=get_role_model_id(profile, "intent_discovery"),
        role="discovery",
    )

    if result.get("_error"):
        logger.error("intent_discover: LLM agent returned error: %s", result["_error"])
        return []

    raw_findings = result.get("findings", [])[:profile.guardrails.intent_discovery_max_tasks]
    if not raw_findings:
        logger.warning(
            "intent_discover: LLM agent returned 0 findings. "
            "Check that the model responded with a valid JSON object containing a 'findings' key."
        )
    validated_pairs = [
        pair
        for r in raw_findings
        if (pair := _validate_finding(root, guidance, r)) is not None
    ]

    # Attach ticket extras to each Finding via a side-channel on the Finding's snippet
    # We store them in the backlog layer via a companion dict keyed by finding id.
    # Since Finding is a thin model, we inject extras into the meta via a module-level
    # cache that findings_to_tasks can optionally pick up.
    _INTENT_TICKET_EXTRAS.clear()
    findings: list[Finding] = []
    for finding, extras in validated_pairs:
        _INTENT_TICKET_EXTRAS[finding.id] = extras
        findings.append(finding)

    logger.info("intent_discover: %d/%d findings validated", len(findings), len(raw_findings))
    return findings


# Module-level cache: finding_id -> ticket extras from LLM structured output.
# findings_to_tasks reads this when available to enrich tasks with LLM-written ticket fields.
_INTENT_TICKET_EXTRAS: dict[str, dict] = {}

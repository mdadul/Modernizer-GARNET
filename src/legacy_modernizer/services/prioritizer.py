"""Convert findings to backlog tasks with dedupe keys."""

from __future__ import annotations

import hashlib
from typing import Literal

from legacy_modernizer.backlog.models import BacklogTask, Finding
from legacy_modernizer.profile import PatternSpec, RepoProfile
from legacy_modernizer.scanner import default_patterns


def _get_intent_extras(finding_id: str) -> dict:
    """Return LLM-generated ticket extras for an intent-discovery finding, or {}."""
    try:
        from legacy_modernizer.graphs.agents.intent_discovery_agent import _INTENT_TICKET_EXTRAS  # noqa: PLC0415
        return _INTENT_TICKET_EXTRAS.get(finding_id) or {}
    except Exception:
        return {}


def _priority_label(priority: int) -> Literal["high", "medium", "low"]:
    if priority <= 30:
        return "high"
    if priority <= 60:
        return "medium"
    return "low"


def _estimate_points(spec: PatternSpec | None, category: str) -> int:
    """Heuristic story-point estimate based on migration complexity."""
    if spec is None:
        return 2
    hints = len(spec.migration_hints)
    avoid = len(spec.avoid_in_fix)
    if category == "test_coverage":
        return 3
    if hints >= 4 or avoid >= 2:
        return 5
    if hints >= 2:
        return 3
    return 2


def _ticket_category(pattern_id: str, spec: PatternSpec | None) -> str:
    pid = pattern_id.lower()
    if pid.startswith("intent:") and ("test" in pid or "coverage" in pid or "untested" in pid):
        return "test_coverage"
    if spec is None:
        return "legacy_refactor"
    desc = (spec.description or "").lower()
    if any(w in desc for w in ("security", "injection", "xss", "csrf", "auth")):
        return "security"
    if any(w in desc for w in ("deprecated", "deprecated api", "removed in")):
        return "deprecation"
    if any(w in desc for w in ("performance", "slow", "n+1", "query")):
        return "performance"
    if any(w in desc for w in ("style", "lint", "noqa", "suppress")):
        return "style"
    return "legacy_refactor"


def _build_title(spec: PatternSpec | None, finding: Finding) -> str:
    if spec and spec.description:
        base = spec.description.rstrip(".")
        return f"Refactor: {base[:72]}" if len(base) > 72 else f"Refactor: {base}"
    # Fallback from finding snippet
    snippet = (finding.snippet or "").strip()[:60]
    if snippet:
        return f"Modernize legacy usage: {snippet}"
    return f"Modernize {finding.pattern_id} in {finding.file_path}"


def _build_user_story(spec: PatternSpec | None, finding: Finding, category: str) -> str:
    role = "developer"
    if category == "test_coverage":
        goal = f"add test coverage for `{finding.file_path}`"
        benefit = "regressions are caught automatically and the code is safe to refactor"
    elif spec and spec.modern_equivalent:
        goal = f"replace `{finding.pattern_id}` with `{spec.modern_equivalent}`"
        benefit = "the codebase follows modern practices and avoids deprecated APIs"
    elif spec and spec.description:
        goal = f"address: {spec.description[:80]}"
        benefit = "code quality and maintainability improve"
    else:
        goal = f"modernize `{finding.pattern_id}` usage in `{finding.file_path}`"
        benefit = "the code is easier to maintain and follows current standards"
    return f"As a {role}, I want to {goal} so that {benefit}."


def _build_acceptance_criteria(spec: PatternSpec | None, finding: Finding, category: str) -> list[str]:
    criteria: list[str] = []
    if category == "test_coverage":
        criteria = [
            f"`{finding.file_path}` has at least one unit or integration test covering its core logic.",
            "Tests pass in CI without modification to application code.",
            "Test file follows the project's existing test conventions.",
            "Code coverage for the file increases measurably.",
        ]
    elif spec:
        criteria.append(f"Legacy usage of `{finding.pattern_id}` at line {finding.line} is replaced.")
        if spec.modern_equivalent:
            criteria.append(f"Replacement uses `{spec.modern_equivalent}` or an equivalent modern API.")
        if spec.avoid_in_fix:
            criteria.append("Replacement does NOT use: " + ", ".join(f"`{a}`" for a in spec.avoid_in_fix) + ".")
        criteria.append("Existing tests pass after the change.")
        criteria.append("No new lint warnings or type errors introduced.")
    else:
        criteria = [
            f"Legacy pattern `{finding.pattern_id}` in `{finding.file_path}` is addressed.",
            "Existing tests pass after the change.",
            "Code review approves the approach.",
        ]
    return criteria


def findings_to_tasks(
    findings: list[Finding],
    profile: RepoProfile,
    *,
    collection_month: str | None = None,
    collection_week: str | None = None,
    max_new_tasks: int | None = None,
) -> list[BacklogTask]:
    """One task per finding; priority and description sourced from matching PatternSpec."""
    all_patterns = list(profile.patterns) or default_patterns(profile.language)
    pmap = {p.id: p.priority for p in all_patterns}
    pspec = {p.id: p for p in all_patterns}
    tasks: list[BacklogTask] = []
    for f in findings:
        payload = f"{f.file_path}|{f.line}|{f.pattern_id}|{f.snippet_hash}"
        content_hash = hashlib.sha256(payload.encode()).hexdigest()[:32]
        meta: dict = {}
        if collection_month:
            meta["collection_month"] = collection_month
        if collection_week:
            meta["target_week"] = collection_week
        spec = pspec.get(f.pattern_id)
        priority = pmap.get(f.pattern_id, 100)

        # Legacy flat fields (kept for backward compat)
        description = ""
        implementation_notes: list[str] = []
        if spec:
            parts = []
            if spec.description:
                parts.append(spec.description)
            if spec.modern_equivalent:
                parts.append(f"Replace with: {spec.modern_equivalent}")
            if spec.avoid_in_fix:
                parts.append("Do NOT use: " + ", ".join(spec.avoid_in_fix))
            description = " | ".join(parts)
            implementation_notes = list(spec.migration_hints)

        # Rich ticket fields — prefer LLM-generated content when available (intent findings)
        llm_extras = _get_intent_extras(f.id)
        category = (llm_extras.get("category") or _ticket_category(f.pattern_id, spec))  # type: ignore[assignment]
        pl = (llm_extras.get("priority_label") or _priority_label(priority))  # type: ignore[assignment]
        title = llm_extras.get("title") or _build_title(spec, f)
        user_story = llm_extras.get("user_story") or _build_user_story(spec, f, category)
        acceptance_criteria = llm_extras.get("acceptance_criteria") or _build_acceptance_criteria(spec, f, category)
        base_notes: list[str] = list(spec.migration_hints) if spec else []
        if spec and spec.modern_equivalent and spec.modern_equivalent not in " ".join(base_notes):
            base_notes.insert(0, f"Use `{spec.modern_equivalent}` as the modern replacement.")
        technical_notes: list[str] = llm_extras.get("technical_notes") or base_notes
        raw_est = llm_extras.get("estimate_points")
        estimate = int(raw_est) if raw_est else _estimate_points(spec, category)

        tasks.append(
            BacklogTask(
                task_id=f.id,
                status="queued",
                priority=priority,
                pattern_id=f.pattern_id,
                findings=[f],
                content_hash=content_hash,
                meta=meta,
                description=description,
                implementation_notes=implementation_notes,
                title=title,
                user_story=user_story,
                acceptance_criteria=acceptance_criteria,
                technical_notes=technical_notes,
                category=category,  # type: ignore[arg-type]
                estimate_points=estimate,
                priority_label=pl,
            )
        )
    tasks.sort(key=lambda t: (t.priority, t.task_id))
    if max_new_tasks is not None and max_new_tasks > 0:
        tasks = tasks[:max_new_tasks]
    return tasks

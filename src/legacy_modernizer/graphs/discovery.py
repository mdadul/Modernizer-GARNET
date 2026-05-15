"""LangGraph: discover pipeline."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph

from legacy_modernizer.backlog.json_store import JsonBacklogStore, stable_task_key
from legacy_modernizer.graphs.agents.discovery_agent import refine_findings_with_llm
from legacy_modernizer.graphs.agents.intent_discovery_agent import run_intent_discovery
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.scanner import default_patterns, scan_repo
from legacy_modernizer.services.prioritizer import findings_to_tasks

logger = logging.getLogger(__name__)


def _pattern_scan_node(state: dict[str, Any]) -> dict[str, Any]:
    profile: RepoProfile = state["profile"]
    patterns = list(profile.patterns) or default_patterns(profile.language)
    if not patterns:
        logger.warning(
            "pattern_scan: no patterns defined and no built-in patterns for language %r. "
            "Set `language` in the profile or add `patterns` entries to enable regex scanning.",
            profile.language,
        )
        return {**state, "findings": []}
    source = "profile" if profile.patterns else f"built-in ({profile.language})"
    root = Path(state["repo_root"])
    max_findings = getattr(profile.policies, "max_findings_per_discover", 500)
    snippet_chars = getattr(profile.guardrails, "discovery_snippet_chars", 240)
    scanned = scan_repo(root, patterns, max_findings=max_findings, snippet_chars=snippet_chars)
    logger.info("pattern_scan: %d findings from %d %s patterns", len(scanned), len(patterns), source)
    if not scanned:
        logger.warning(
            "pattern_scan: 0 findings — either no matches exist or ripgrep fell back to "
            "Python grep. Check logs above for ripgrep availability."
        )
    return {**state, "findings": scanned}


def _derive_guidance(profile: RepoProfile) -> str:
    """Build a discovery prompt from the profile when the operator hasn't set one."""
    lang = (profile.language or "auto").strip()
    if lang in ("auto", ""):
        lang = "this"
    m = profile.modernization
    parts: list[str] = [
        f"Scan the {lang} codebase and identify all legacy patterns, deprecated API usage,"
        " code quality issues, and modernization opportunities.",
        "Also identify files or modules that have NO corresponding test file and report them"
        " as test-coverage gap tickets — these are production files where automated tests are"
        " missing entirely.",
    ]
    if m.target_php and m.target_php != "8.2":
        parts.append(f"Target PHP version: {m.target_php}.")
    if m.framework:
        parts.append(f"Framework: {m.framework}.")
    if m.principles:
        parts.append("Modernization principles:\n" + "\n".join(f"- {p}" for p in m.principles[:5] if p.strip()))
    if profile.patterns:
        ids = ", ".join(p.id for p in profile.patterns[:8])
        parts.append(f"Known pattern IDs (already scanned deterministically): {ids}. Find additional issues beyond these.")
    return " ".join(parts)


def _intent_discover_node(state: dict[str, Any]) -> dict[str, Any]:
    existing = list(state.get("findings") or [])
    guidance = (state.get("analysis_guidance") or "").strip()
    profile: RepoProfile = state["profile"]
    if not guidance:
        guidance = _derive_guidance(profile)
        logger.info("intent_discover: no analysis_guidance set — derived from profile")
    intent_findings = run_intent_discovery(
        root=Path(state["repo_root"]),
        profile=profile,
        guidance=guidance,
        dry_run=state.get("dry_run", False),
    )
    existing_ids = {f.id for f in existing}
    new_findings = [f for f in intent_findings if f.id not in existing_ids]
    logger.info(
        "intent_discover: added %d findings (total %d)", len(new_findings), len(existing) + len(new_findings)
    )
    return {**state, "findings": existing + new_findings}


def _refine_findings_node(state: dict[str, Any]) -> dict[str, Any]:
    profile: RepoProfile = state["profile"]
    if not profile.agents.discovery_llm_enabled:
        return state
    findings = state.get("findings") or []
    if not findings:
        return state
    repo_root = Path(state["repo_root"])
    dry = bool(state.get("dry_run"))
    refined = refine_findings_with_llm(
        profile,
        findings,
        repo_root=repo_root,
        max_new_tasks=state.get("max_new_tasks"),
        dry_run=dry,
    )
    logger.info("discover.refine: %s -> %s findings", len(findings), len(refined))
    return {**state, "findings": refined}


def _merge_write_node(state: dict[str, Any]) -> dict[str, Any]:
    profile: RepoProfile = state["profile"]
    findings = state.get("findings") or []
    backlog_path = Path(state["backlog_path"])
    runs_path = Path(state["runs_path"]) if state.get("runs_path") else None
    store = JsonBacklogStore(backlog_path, runs_path)
    collection_month = state.get("collection_month") or None
    collection_week = state.get("collection_week") or None
    raw_max = state.get("max_new_tasks")
    max_new_int: int | None = None
    if isinstance(raw_max, int) and raw_max > 0:
        max_new_int = raw_max
    elif isinstance(raw_max, str) and raw_max.isdigit():
        v = int(raw_max)
        if v > 0:
            max_new_int = v
    incoming = findings_to_tasks(
        findings,
        profile,
        collection_month=collection_month if isinstance(collection_month, str) else None,
        collection_week=collection_week if isinstance(collection_week, str) else None,
        max_new_tasks=max_new_int,
    )
    merged = store.merge_tasks(incoming, stable_task_key)
    store.save(merged)
    logger.info("discover.merge_write: %s tasks in backlog", len(merged.tasks))
    return {**state, "envelope": merged}


def build_discover_graph() -> Any:
    g = StateGraph(dict)
    g.add_node("pattern_scan", _pattern_scan_node)
    g.add_node("intent_discover", _intent_discover_node)
    g.add_node("refine", _refine_findings_node)
    g.add_node("merge_write", _merge_write_node)
    g.add_edge(START, "pattern_scan")
    g.add_edge("pattern_scan", "intent_discover")
    g.add_edge("intent_discover", "refine")
    g.add_edge("refine", "merge_write")
    g.add_edge("merge_write", END)
    return g.compile()


def run_discover(
    repo_root: Path,
    profile: RepoProfile,
    backlog_path: Path,
    runs_path: Path,
    *,
    analysis_guidance: str = "",
    collection_month: str | None = None,
    collection_week: str | None = None,
    max_new_tasks: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    graph = build_discover_graph()
    payload: dict[str, Any] = {
        "repo_root": str(repo_root),
        "profile": profile,
        "backlog_path": str(backlog_path),
        "runs_path": str(runs_path),
        "dry_run": dry_run,
        "analysis_guidance": analysis_guidance,
    }
    if collection_month:
        payload["collection_month"] = collection_month
    if collection_week:
        payload["collection_week"] = collection_week
    if max_new_tasks is not None:
        payload["max_new_tasks"] = max_new_tasks
    return graph.invoke(payload)

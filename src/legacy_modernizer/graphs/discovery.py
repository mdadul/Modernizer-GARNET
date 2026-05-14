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
from legacy_modernizer.services.prioritizer import findings_to_tasks

logger = logging.getLogger(__name__)


def _intent_discover_node(state: dict[str, Any]) -> dict[str, Any]:
    guidance = (state.get("analysis_guidance") or "").strip()
    if not guidance:
        logger.warning("intent_discover: no analysis_guidance — skipping")
        return {**state, "findings": []}
    intent_findings = run_intent_discovery(
        root=Path(state["repo_root"]),
        profile=state["profile"],
        guidance=guidance,
        dry_run=state.get("dry_run", False),
    )
    logger.info("intent_discover: produced %d findings", len(intent_findings))
    return {**state, "findings": intent_findings}


def _refine_findings_node(state: dict[str, Any]) -> dict[str, Any]:
    profile: RepoProfile = state["profile"]
    if not profile.agents.discovery_llm_enabled:
        return state
    findings = state.get("findings") or []
    if not findings:
        return state
    repo_root = Path(state["repo_root"])
    dry = bool(state.get("dry_run"))
    gov_raw = profile.agents.governance_doc_path.strip()
    gov_path = Path(gov_raw) if gov_raw else None
    gov_file = gov_path if gov_path and gov_path.is_file() else None
    refined = refine_findings_with_llm(
        profile,
        findings,
        governance_path=gov_file,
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
    g.add_node("intent_discover", _intent_discover_node)
    g.add_node("refine", _refine_findings_node)
    g.add_node("merge_write", _merge_write_node)
    g.add_edge(START, "intent_discover")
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

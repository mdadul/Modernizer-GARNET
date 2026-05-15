"""Modernization supervisor: orchestrates planner→analyst→architect→engineer as @tools."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ModelRetryMiddleware
from langchain.tools import tool
from langchain_core.messages import HumanMessage

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.graphs.context_schema import ModernizationContext
from legacy_modernizer.graphs.llm_utils import _make_client, bedrock_config, get_role_model_id
from legacy_modernizer.graphs.repo_store import get_repo_store
from legacy_modernizer.graphs.subagents.analyst import run_analyst
from legacy_modernizer.graphs.subagents.architect import run_architect
from legacy_modernizer.graphs.subagents.engineer import run_engineer
from legacy_modernizer.graphs.subagents.planner import run_planner
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.impact import ImpactResult

logger = logging.getLogger(__name__)

SUPERVISOR_SYSTEM = """You are the Modernization Supervisor. Orchestrate the pipeline in order:
1. Call `planner_tool` — always first; maps scope and blast radius.
2. Call `analyst_tool` — always; risk assessment + go/no_go decision.
3. Call `architect_tool` only when analyst_tool output contains `"analyst_go": true`.
4. Call `engineer_tool` only after architect_tool succeeds.
Stop after engineer_tool completes (or after analyst says no_go).
"""


def build_supervisor(
    profile: RepoProfile,
    repo_root: Path,
    task: BacklogTask,
    impact: ImpactResult,
    *,
    dry_run: bool,
) -> tuple[Any, Any, ModernizationContext]:
    """Return (supervisor_agent, store, ctx) for use in _supervisor_node."""
    region, _ = bedrock_config(profile)
    store = get_repo_store(profile.name)
    ctx = ModernizationContext.from_task(profile, task, impact, dry_run=dry_run)

    @tool
    def planner_tool(description: str) -> str:
        """Map full codebase scope. Call this first on every task."""
        result = run_planner(profile, repo_root, task, impact, dry_run=dry_run)
        payload = result.get("planner_payload") or {}
        store.put(("pipeline", task.task_id), "planner_payload", payload)
        return json.dumps(payload)

    @tool
    def analyst_tool(planner_output: str) -> str:
        """Assess risk and decide go/no_go. Call after planner_tool."""
        pp_item = store.get(("pipeline", task.task_id), "planner_payload")
        pp = pp_item.value if pp_item else {}
        result = run_analyst(profile, repo_root, task, impact, dry_run=dry_run, planner_payload=pp)
        report = result.get("analyst_report") or {}
        analyst_go = result.get("analyst_go", True)
        store.put(("pipeline", task.task_id), "analyst_report", report)
        store.put(("pipeline", task.task_id), "analyst_go", analyst_go)
        return json.dumps({"analyst_report": report, "analyst_go": analyst_go})

    @tool
    def architect_tool(analyst_output: str) -> str:
        """Generate refactoring plan. Call only when analyst_go is true."""
        pp_item = store.get(("pipeline", task.task_id), "planner_payload")
        ar_item = store.get(("pipeline", task.task_id), "analyst_report")
        pp = pp_item.value if pp_item else {}
        ar = ar_item.value if ar_item else {}
        result = run_architect(
            profile, repo_root, task, impact, ar,
            dry_run=dry_run, planner_payload=pp, analyst_go=True,
        )
        payload = result.get("architect_payload") or {}
        store.put(("pipeline", task.task_id), "architect_payload", payload)
        return json.dumps(payload)

    @tool
    def engineer_tool(architect_output: str) -> str:
        """Implement file changes. Call after architect_tool."""
        ap_item = store.get(("pipeline", task.task_id), "architect_payload")
        ar_item = store.get(("pipeline", task.task_id), "analyst_report")
        ap = ap_item.value if ap_item else {}
        ar = ar_item.value if ar_item else {}
        result = run_engineer(
            profile, repo_root, task,
            analyst_report=ar,
            refactoring_plan=str(ap.get("refactoring_plan", "")),
            architect_payload=ap,
            dry_run=dry_run,
        )
        store.put(("pipeline", task.task_id), "engineer_output", result)
        return json.dumps({"file_changes_count": len(result.get("file_changes") or [])})

    model_id = get_role_model_id(profile, "planner") or profile.bedrock.model_id
    supervisor_model = _make_client(profile, region, model_id)._build_chat()

    supervisor_agent = create_agent(
        model=supervisor_model,
        tools=[planner_tool, analyst_tool, architect_tool, engineer_tool],
        system_prompt=SUPERVISOR_SYSTEM,
        middleware=[
            ModelRetryMiddleware(max_retries=3, backoff_factor=2.0, initial_delay=1.0),
            ModelCallLimitMiddleware(run_limit=20, exit_behavior="end"),
        ],
        context_schema=ModernizationContext,
        store=store,
    )
    return supervisor_agent, store, ctx

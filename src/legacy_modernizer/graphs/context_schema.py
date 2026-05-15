"""Typed runtime context for the modernization pipeline subagents."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from langchain.agents.middleware import ModelRequest, ModelResponse, dynamic_prompt, wrap_model_call

if TYPE_CHECKING:
    pass


@dataclass
class ModernizationContext:
    """Runtime context passed to supervisor and subagents via context_schema."""

    profile_name: str
    task_id: str
    finding_file: str
    finding_line: int
    finding_pattern_id: str
    finding_snippet: str
    blast_radius: float
    caller_count: int
    critical_path: bool
    dry_run: bool
    repo_root: str = ""
    planner_scope: str = ""
    planner_approach: str = ""
    analyst_go: bool = True
    analyst_risk: str = ""

    @classmethod
    def from_task(
        cls,
        profile: Any,
        task: Any,
        impact: Any,
        *,
        dry_run: bool = False,
    ) -> "ModernizationContext":
        finding = task.findings[0] if task.findings else None
        return cls(
            profile_name=profile.name,
            task_id=str(task.task_id),
            finding_file=finding.file_path if finding else "",
            finding_line=finding.line if finding else 0,
            finding_pattern_id=finding.pattern_id if finding else "",
            finding_snippet=finding.snippet if finding else "",
            blast_radius=float(impact.blast_radius),
            caller_count=len(impact.callers),
            critical_path=bool(impact.critical_path),
            dry_run=dry_run,
        )


@wrap_model_call
def inject_finding_context(request: ModelRequest, handler: Callable) -> ModelResponse:
    """Inject finding + impact as a context message before each model call."""
    ctx: ModernizationContext = request.runtime.context
    if not ctx.finding_file:
        return handler(request)
    block = (
        f"## Current task\n"
        f"- file: {ctx.finding_file}  line: {ctx.finding_line}\n"
        f"- pattern: {ctx.finding_pattern_id}\n"
        f"- snippet: {ctx.finding_snippet[:400]}\n"
        f"- blast_radius: {ctx.blast_radius}  callers: {ctx.caller_count}"
        f"  critical_path: {ctx.critical_path}\n"
    )
    if ctx.planner_scope:
        block += f"\n## Planner scope\n{ctx.planner_scope}\n"
    if ctx.analyst_risk:
        block += f"\n## Analyst risk notes\n{ctx.analyst_risk}\n"
    new_msg = {"role": "user", "content": block}
    return handler(request.override(messages=[new_msg, *request.messages]))


def make_role_dynamic_prompt(base_system: str, store_namespace: tuple, store_key: str):
    """Return a @dynamic_prompt that appends per-repo learned knowledge from store."""

    @dynamic_prompt
    def _prompt(request: ModelRequest) -> str:
        ctx: ModernizationContext = request.runtime.context
        text = base_system
        past = request.runtime.store.get(store_namespace, f"{ctx.profile_name}:{store_key}")
        if past and past.value:
            text += f"\n\n## Learned patterns from previous runs\n{past.value}"
        return text

    return _prompt

"""Route LLM tool calls to implementations with guardrails and per-agent call-count cap."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.tools.agent_tools import (
    execute_find_imports,
    execute_find_symbol,
    execute_list_directory_tree,
    execute_list_files,
    execute_read_file,
    execute_read_file_range,
    execute_run_linter,
    execute_search_code,
)

logger = logging.getLogger(__name__)

_EXECUTOR_MAP = {
    "read_file": execute_read_file,
    "read_file_range": execute_read_file_range,
    "search_code": execute_search_code,
    "list_files": execute_list_files,
    "list_directory_tree": execute_list_directory_tree,
    "find_imports": execute_find_imports,
    "find_symbol": execute_find_symbol,
    "run_linter": execute_run_linter,
}


class ToolExecutor:
    """Stateful executor that tracks call count and enforces per-agent cap."""

    def __init__(self, repo_root: Path, profile: RepoProfile) -> None:
        self.repo_root = repo_root
        self.profile = profile
        self.call_count = 0
        self.cap = profile.subagents.max_tool_calls_per_agent

    def __call__(self, tool_name: str, tool_input: dict[str, Any]) -> str:
        # Check cap BEFORE execution so the agent receives a clean stop signal
        # without consuming its last available call on a no-op.
        if self.call_count >= self.cap:
            logger.warning(
                "tool_executor: cap reached (%s/%s), blocking tool %r",
                self.call_count,
                self.cap,
                tool_name,
            )
            return (
                f"[tool call cap reached ({self.cap} calls used) — "
                "stop calling tools and produce your final JSON output now]"
            )

        fn = _EXECUTOR_MAP.get(tool_name)
        if fn is None:
            logger.warning("tool_executor: unknown tool %r", tool_name)
            return f"[unknown tool: {tool_name!r} — available: {', '.join(_EXECUTOR_MAP)}]"

        self.call_count += 1
        remaining = self.cap - self.call_count
        logger.debug(
            "tool_executor: %s call #%s/%s (remaining: %s)",
            tool_name, self.call_count, self.cap, remaining,
        )
        try:
            result = fn(tool_input, self.repo_root, self.profile)
            if remaining <= 2:
                result = f"{result}\n[WARNING: only {remaining} tool call(s) remaining]"
            return result
        except Exception as exc:  # noqa: BLE001
            logger.warning("tool_executor: %s raised: %s", tool_name, exc)
            return f"[tool execution error: {exc}]"

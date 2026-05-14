"""Dispatch LLM tool calls to BaseTool instances with per-agent call-count cap."""

from __future__ import annotations

import logging
import time

from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)


class ToolExecutor:
    """Stateful executor that tracks call count, enforces a per-agent cap,
    and dispatches calls by name to their ``BaseTool`` instances.

    Each tool already has ``repo_root`` and ``profile`` bound via its factory
    closure, so the executor only needs the tool list and the cap.
    """

    def __init__(self, tools: list[BaseTool], cap: int) -> None:
        self._tools: dict[str, BaseTool] = {t.name: t for t in tools}
        self.cap = cap
        self.call_count = 0

    def __call__(self, tool_name: str, tool_input: dict) -> str:
        if self.call_count >= self.cap:
            logger.warning(
                "tool_executor: cap reached (%s/%s), blocking tool %r",
                self.call_count, self.cap, tool_name,
            )
            return (
                f"[tool call cap reached ({self.cap} calls used) — "
                "stop calling tools and produce your final JSON output now]"
            )

        tool = self._tools.get(tool_name)
        if tool is None:
            available = ", ".join(self._tools)
            logger.warning("tool_executor: unknown tool %r", tool_name)
            return f"[unknown tool: {tool_name!r} — available: {available}]"

        self.call_count += 1
        remaining = self.cap - self.call_count
        logger.debug(
            "tool_executor: %s call #%s/%s (remaining: %s)",
            tool_name, self.call_count, self.cap, remaining,
        )

        t0 = time.monotonic()
        try:
            result = str(tool.invoke(tool_input))
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            logger.debug("tool_executor: %s completed in %dms", tool_name, elapsed_ms)
            if remaining <= 2:
                result = f"{result}\n[WARNING: only {remaining} tool call(s) remaining]"
            return result
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            logger.warning(
                "tool_executor: %s raised after %dms: %s", tool_name, elapsed_ms, exc
            )
            return f"[tool execution error: {exc}]"

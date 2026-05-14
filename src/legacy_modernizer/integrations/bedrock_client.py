"""AWS Bedrock via LangChain (ChatBedrockConverse) with retries, extended thinking, and tool use."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from botocore.config import Config
from langchain_aws import ChatBedrockConverse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)


def _extract_text_from_content(msg: AIMessage) -> str:
    """Extract text from AIMessage, skipping thinking blocks."""
    c = msg.content
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts: list[str] = []
        for block in c:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                # skip "thinking" type blocks; collect only "text" blocks
                if block.get("type") == "text":
                    parts.append(str(block.get("text", "")))
        return "".join(parts)
    return str(c)


def _message_text(msg: AIMessage) -> str:
    """Alias kept for backward compatibility."""
    return _extract_text_from_content(msg)


def _has_tool_calls(msg: AIMessage) -> bool:
    """Return True if the message contains tool_use blocks."""
    c = msg.content
    if isinstance(c, list):
        return any(
            isinstance(b, dict) and b.get("type") == "tool_use" for b in c
        )
    # LangChain also surfaces tool_calls on the message object
    return bool(getattr(msg, "tool_calls", None))


def _extract_tool_calls(msg: AIMessage) -> list[dict[str, Any]]:
    """Extract tool_use blocks from an AIMessage content list."""
    c = msg.content
    if isinstance(c, list):
        blocks = [b for b in c if isinstance(b, dict) and b.get("type") == "tool_use"]
        if blocks:
            return blocks
    # Fall back to LangChain's tool_calls attribute
    lc_calls = getattr(msg, "tool_calls", None) or []
    result: list[dict[str, Any]] = []
    for tc in lc_calls:
        result.append({
            "type": "tool_use",
            "id": tc.get("id", ""),
            "name": tc.get("name", ""),
            "input": tc.get("args", {}),
        })
    return result


class BedrockClient:
    """Bedrock chat completions through LangChain's Converse-backed model."""

    def __init__(
        self,
        region: str,
        model_id: str,
        max_tokens: int = 16000,
        *,
        read_timeout_sec: int | None = None,
        thinking_enabled: bool = False,
        thinking_budget_tokens: int = 8000,
    ) -> None:
        self.region = region
        self.model_id = model_id
        self.max_tokens = max_tokens
        self.read_timeout_sec = int(read_timeout_sec) if read_timeout_sec is not None else 180
        self.thinking_enabled = thinking_enabled
        self.thinking_budget_tokens = thinking_budget_tokens
        self._chat: ChatBedrockConverse | None = None

    def _build_chat(
        self, *, tools: list[BaseTool] | None = None
    ) -> ChatBedrockConverse:
        cfg = Config(
            read_timeout=self.read_timeout_sec,
            connect_timeout=min(30, max(10, self.read_timeout_sec // 4)),
        )
        extra_fields: dict[str, Any] = {}
        if self.thinking_enabled:
            extra_fields["thinking"] = {
                "type": "enabled",
                "budget_tokens": self.thinking_budget_tokens,
            }
        chat = ChatBedrockConverse(
            model=self.model_id,
            region_name=self.region,
            max_tokens=self.max_tokens,
            client_kwargs={"config": cfg},
            **({"additional_model_request_fields": extra_fields} if extra_fields else {}),
        )
        if tools:
            chat = chat.bind_tools(tools)
        return chat

    def _ensure_chat(self) -> ChatBedrockConverse:
        if self._chat is None:
            self._chat = self._build_chat()
        return self._chat

    @staticmethod
    def _make_system_message(system_prompt: str) -> SystemMessage:
        """Build a SystemMessage with prompt caching on the stable text block."""
        return SystemMessage(
            content=[
                {
                    "type": "text",
                    "text": system_prompt.strip(),
                    "cache_control": {"type": "ephemeral"},
                }
            ]
        )

    def invoke_text(
        self, user_prompt: str, system_prompt: str = "", max_attempts: int = 4
    ) -> str:
        """Single-turn completion; system sent as a cached SystemMessage."""
        last_err: Exception | None = None
        messages: list[Any] = []
        if system_prompt:
            messages.append(self._make_system_message(system_prompt))
        messages.append(HumanMessage(content=user_prompt))
        for attempt in range(max_attempts):
            try:
                chat = self._ensure_chat()
                msg = chat.invoke(messages)
                if not isinstance(msg, AIMessage):
                    return str(msg)
                return _extract_text_from_content(msg)
            except Exception as e:  # noqa: BLE001
                last_err = e
                wait = 2**attempt
                logger.warning("Bedrock invoke attempt %s failed: %s", attempt + 1, e)
                time.sleep(min(wait, 30))
        raise RuntimeError(f"Bedrock failed after {max_attempts} attempts") from last_err

    def invoke_with_tools(
        self,
        user_prompt: str,
        tools: list[BaseTool],
        tool_executor: Any,  # callable(tool_name: str, tool_input: dict) -> str
        max_rounds: int = 12,
        max_attempts: int = 3,
        system_prompt: str = "",
    ) -> str:
        """Multi-turn tool use loop with parallel tool execution.

        - System prompt sent as a cached SystemMessage (not concatenated into user prompt).
        - Multiple tool calls in a single LLM response are executed in parallel.
        """
        if not tools:
            return self.invoke_text(user_prompt, system_prompt=system_prompt, max_attempts=max_attempts)

        chat = self._build_chat(tools=tools)
        messages: list[Any] = []
        if system_prompt:
            messages.append(self._make_system_message(system_prompt))
        messages.append(HumanMessage(content=user_prompt))
        last_msg: AIMessage | None = None

        for round_num in range(max_rounds):
            last_err: Exception | None = None
            msg: AIMessage | None = None
            for attempt in range(max_attempts):
                try:
                    msg = chat.invoke(messages)
                    break
                except Exception as e:  # noqa: BLE001
                    last_err = e
                    wait = 2**attempt
                    logger.warning(
                        "Bedrock tool-use round %s attempt %s failed: %s",
                        round_num + 1,
                        attempt + 1,
                        e,
                    )
                    time.sleep(min(wait, 30))

            if msg is None:
                raise RuntimeError(
                    f"Bedrock tool-use failed after {max_attempts} attempts"
                ) from last_err

            last_msg = msg

            if not _has_tool_calls(msg):
                return _extract_text_from_content(msg)

            tool_calls = _extract_tool_calls(msg)
            messages.append(msg)

            # Execute all tool calls in this round in parallel
            results: dict[str, str] = {}
            with ThreadPoolExecutor(max_workers=min(len(tool_calls), 4)) as pool:
                future_map = {
                    pool.submit(
                        tool_executor,
                        tc.get("name", ""),
                        tc.get("input", {}),
                    ): tc
                    for tc in tool_calls
                }
                for future in as_completed(future_map):
                    tc = future_map[future]
                    tool_use_id = tc.get("id", f"call_{round_num}_{tc.get('name','')}")
                    try:
                        results[tool_use_id] = str(future.result())
                    except Exception as exc:  # noqa: BLE001
                        results[tool_use_id] = f"[tool error: {exc}]"
                        logger.warning("tool %r failed: %s", tc.get("name"), exc)

            for tc in tool_calls:
                tool_use_id = tc.get("id", f"call_{round_num}_{tc.get('name','')}")
                messages.append(
                    ToolMessage(
                        content=results.get(tool_use_id, "[missing result]"),
                        tool_call_id=tool_use_id,
                    )
                )

            logger.debug(
                "tool-use round %s: executed %s tool call(s) (parallel)",
                round_num + 1,
                len(tool_calls),
            )

        if last_msg is not None:
            return _extract_text_from_content(last_msg)
        return ""

"""Shared LLM JSON helpers for worker subagents."""

from __future__ import annotations

import logging
import os
from typing import Any

from langchain_core.tools import BaseTool
from langsmith import traceable

from legacy_modernizer.graphs.json_response import parse_llm_json_object
from legacy_modernizer.integrations.bedrock_client import BedrockClient
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.guardrails import clamp_text, redact_secrets_in_text

logger = logging.getLogger(__name__)


def _guardrail_user_prompt(profile: RepoProfile, user_prompt: str) -> str:
    """Clamp and lightly redact the user portion before sending to Bedrock."""
    raw = user_prompt.strip()
    return clamp_text(redact_secrets_in_text(raw), profile.guardrails.max_llm_user_chars)


def bedrock_config(profile: RepoProfile) -> tuple[str | None, str]:
    """Resolve AWS region (if any) and Bedrock model id."""
    region = profile.bedrock.region or (
        os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    )
    model_id = os.environ.get("BEDROCK_MODEL_ID") or profile.bedrock.model_id
    return region, model_id


def _make_client(profile: RepoProfile, region: str) -> BedrockClient:
    """Build a BedrockClient from profile settings."""
    thinking = profile.bedrock.thinking
    return BedrockClient(
        region=region,
        model_id=os.environ.get("BEDROCK_MODEL_ID") or profile.bedrock.model_id,
        max_tokens=profile.bedrock.max_tokens,
        read_timeout_sec=profile.guardrails.bedrock_timeout_sec,
        thinking_enabled=thinking.enabled,
        thinking_budget_tokens=thinking.budget_tokens,
    )


def invoke_llm_text(
    profile: RepoProfile,
    user_prompt: str,
    *,
    system_prompt: str | None = None,
) -> str:
    """Single-turn completion; return assistant plain text (no JSON parsing)."""
    region, _model_id = bedrock_config(profile)
    if not region:
        logger.warning("No AWS region; LLM text unavailable")
        return ""
    try:
        client = _make_client(profile, region)
        return client.invoke_text(
            _guardrail_user_prompt(profile, user_prompt),
            system_prompt=system_prompt or "",
        ).strip()
    except Exception as e:  # noqa: BLE001
        logger.warning("LLM text invoke failed: %s", e)
        return ""


def invoke_llm_json(
    profile: RepoProfile,
    user_prompt: str,
    *,
    system_prompt: str | None = None,
) -> dict[str, Any]:
    """Single-turn completion; parse first JSON object from response."""
    region, _model_id = bedrock_config(profile)
    if not region:
        logger.warning("No AWS region; LLM JSON stub")
        return {}
    try:
        client = _make_client(profile, region)
        text = client.invoke_text(
            _guardrail_user_prompt(profile, user_prompt),
            system_prompt=system_prompt or "",
        )
        parsed = parse_llm_json_object(text)
        if parsed is not None:
            return parsed
        logger.warning("LLM JSON: no object parsed from response (len=%s)", len(text))
        return {"_raw": text[:2000]}
    except Exception as e:  # noqa: BLE001
        logger.warning("LLM JSON parse failed: %s", e)
        return {"_error": str(e)}


@traceable(name="invoke_llm_with_tools")
def invoke_llm_with_tools(
    profile: RepoProfile,
    user_prompt: str,
    tools: list[BaseTool],
    *,
    system_prompt: str | None = None,
    max_rounds: int | None = None,
) -> str:
    """Agentic tool-use completion loop; returns final assistant text after all tool calls.

    Each ``BaseTool`` in ``tools`` already has ``repo_root`` and ``profile`` bound via its
    factory closure — the executor only needs the list and the call cap.

    Falls back to plain ``invoke_llm_text`` when tools list is empty or region unavailable.
    """
    from legacy_modernizer.tools.tool_executor import ToolExecutor  # local import to avoid cycle

    region, _model_id = bedrock_config(profile)
    if not region:
        logger.warning("No AWS region; falling back to plain LLM text (no tool use)")
        return invoke_llm_text(profile, user_prompt, system_prompt=system_prompt)
    if not tools:
        return invoke_llm_text(profile, user_prompt, system_prompt=system_prompt)

    effective_rounds = (
        max_rounds if max_rounds is not None else profile.subagents.max_tool_calls_per_agent
    )
    executor = ToolExecutor(tools=tools, cap=effective_rounds)

    try:
        client = _make_client(profile, region)
        return client.invoke_with_tools(
            user_prompt=_guardrail_user_prompt(profile, user_prompt),
            tools=tools,
            tool_executor=executor,
            max_rounds=effective_rounds,
            system_prompt=system_prompt or "",
        ).strip()
    except Exception as e:  # noqa: BLE001
        logger.warning("LLM tool-use invoke failed (%s); falling back to plain text", e)
        return invoke_llm_text(profile, user_prompt, system_prompt=system_prompt)


@traceable(name="invoke_llm_json_with_tools")
def invoke_llm_json_with_tools(
    profile: RepoProfile,
    user_prompt: str,
    tools: list[BaseTool],
    *,
    system_prompt: str | None = None,
    max_rounds: int | None = None,
) -> dict[str, Any]:
    """Tool-use completion that parses JSON from the final text response."""
    text = invoke_llm_with_tools(
        profile, user_prompt, tools, system_prompt=system_prompt, max_rounds=max_rounds
    )
    if not text:
        return {"_error": "empty_response"}
    parsed = parse_llm_json_object(text)
    if parsed is not None:
        return parsed
    logger.warning("LLM JSON (tool-use): no object parsed (len=%s)", len(text))
    return {"_raw": text[:2000]}


def invoke_llm_json_with_builtin_tools(
    profile: RepoProfile,
    user_prompt: str,
    repo_root: Any,  # Path
    *,
    system_prompt: str | None = None,
    read_only: bool = True,
    max_rounds: int | None = None,
) -> dict[str, Any]:
    """Tool-use completion using Anthropic's built-in bash + text_editor tools.

    Falls back to ``invoke_llm_json_with_tools`` (LangChain custom tools) if the
    Anthropic SDK client cannot be constructed (missing credentials, etc.).
    """
    from pathlib import Path as _Path

    region, _model_id = bedrock_config(profile)
    if not region:
        logger.warning("No AWS region; built-in tools unavailable")
        return {"_error": "no_region"}

    effective_rounds = (
        max_rounds if max_rounds is not None else profile.subagents.max_tool_calls_per_agent
    )

    try:
        from legacy_modernizer.integrations.anthropic_client import AnthropicBedrockClient

        thinking = profile.bedrock.thinking
        client = AnthropicBedrockClient(
            region=region,
            model_id=os.environ.get("BEDROCK_MODEL_ID") or profile.bedrock.model_id,
            max_tokens=profile.bedrock.max_tokens,
            read_timeout_sec=profile.guardrails.bedrock_timeout_sec,
            thinking_enabled=thinking.enabled,
            thinking_budget_tokens=thinking.budget_tokens,
        )
        text = client.invoke_with_builtin_tools(
            user_prompt=_guardrail_user_prompt(profile, user_prompt),
            system_prompt=system_prompt or "",
            repo_root=_Path(str(repo_root)),
            read_only=read_only,
            max_rounds=effective_rounds,
        ).strip()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "Built-in tools invoke failed (%s); falling back to LangChain tools", e
        )
        return {"_error": str(e)}

    if not text:
        return {"_error": "empty_response"}
    parsed = parse_llm_json_object(text)
    if parsed is not None:
        return parsed
    logger.warning("LLM JSON (built-in tools): no object parsed (len=%s)", len(text))
    return {"_raw": text[:2000]}


def maybe_repair_llm_json(
    profile: RepoProfile,
    first: dict[str, Any],
    *,
    system_prompt: str | None,
    original_task_hint: str,
) -> dict[str, Any]:
    """If ``first`` is a parse stub, one follow-up Bedrock call asking for valid JSON only."""
    if "_error" not in first and "_raw" not in first:
        return first
    excerpt = str(first.get("_raw", first.get("_error", "")))[:2800]
    repair_user = (
        f"{original_task_hint}\n\n"
        "[Repair request] Your previous reply was not a single parseable JSON object. "
        "Respond with **one** raw JSON object only (no markdown fences, no prose). "
        "Use the same schema the system prompt requires.\n\n"
        f"Unparseable excerpt:\n{excerpt}"
    )
    logger.info("LLM JSON: attempting one repair pass")
    return invoke_llm_json(profile, repair_user, system_prompt=system_prompt)

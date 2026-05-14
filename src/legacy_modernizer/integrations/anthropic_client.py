"""Anthropic SDK client with built-in bash/text_editor tools, prompt caching, and thinking."""

from __future__ import annotations

import logging
import shlex
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Max chars returned from any single bash or view call
_BASH_OUTPUT_LIMIT = 12_000
_VIEW_OUTPUT_LIMIT = 12_000

# Commands allowed in read-only mode (analysis agents: planner/analyst/architect)
_READONLY_CMDS = frozenset(
    {
        "rg",
        "ripgrep",
        "grep",
        "egrep",
        "fgrep",
        "find",
        "ls",
        "cat",
        "head",
        "tail",
        "wc",
        "stat",
        "file",
        "tree",
        "echo",
        "python",
        "python3",
        "php",
        "node",
    }
)


def _extract_text_blocks(content: list[Any]) -> str:
    """Pull plain text from a list of Anthropic content blocks."""
    parts: list[str] = []
    for block in content or []:
        if hasattr(block, "type"):
            if block.type == "text":
                parts.append(block.text)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))
    return "".join(parts)


class _BashExecutor:
    def __init__(self, repo_root: Path, *, read_only: bool, timeout: int = 30) -> None:
        self.repo_root = repo_root.resolve()
        self.read_only = read_only
        self.timeout = timeout

    def run(self, command: str) -> str:
        command = (command or "").strip()
        if not command:
            return "[empty command]"

        if self.read_only:
            try:
                parts = shlex.split(command)
            except ValueError:
                parts = command.split()
            cmd_name = Path(parts[0]).name if parts else ""
            if cmd_name not in _READONLY_CMDS:
                allowed = ", ".join(sorted(_READONLY_CMDS))
                return (
                    f"[read-only mode: '{cmd_name}' is not allowed. "
                    f"Allowed commands: {allowed}]"
                )

        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(self.repo_root),
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            out = proc.stdout or ""
            err = proc.stderr or ""
            combined = out + (f"\n[stderr]\n{err}" if err.strip() else "")
            if len(combined) > _BASH_OUTPUT_LIMIT:
                combined = combined[:_BASH_OUTPUT_LIMIT] + "\n… [output truncated]"
            return combined or "[no output]"
        except subprocess.TimeoutExpired:
            return f"[command timed out after {self.timeout}s]"
        except Exception as exc:  # noqa: BLE001
            return f"[bash error: {exc}]"


class _TextEditorExecutor:
    def __init__(self, repo_root: Path, *, read_only: bool) -> None:
        self.repo_root = repo_root.resolve()
        self.read_only = read_only

    def run(self, params: dict[str, Any]) -> str:
        command = params.get("command", "")
        path = str(params.get("path", "")).strip()

        if command == "view":
            return self._view(path, params.get("view_range"))
        if command == "str_replace":
            if self.read_only:
                return "[read-only mode: str_replace not allowed for analysis agents]"
            return self._str_replace(path, params.get("old_str", ""), params.get("new_str", ""))
        if command == "create":
            if self.read_only:
                return "[read-only mode: create not allowed for analysis agents]"
            return self._create(path, params.get("file_text", ""))
        if command == "insert":
            if self.read_only:
                return "[read-only mode: insert not allowed for analysis agents]"
            return self._insert(path, int(params.get("insert_line", 0)), params.get("new_str", ""))
        return f"[unknown text_editor command: {command!r}]"

    def _resolve(self, path: str) -> Path | None:
        if not path:
            return None
        p = (self.repo_root / path).resolve()
        try:
            p.relative_to(self.repo_root)
        except ValueError:
            return None
        return p

    def _view(self, path: str, view_range: list[int] | None) -> str:
        resolved = self._resolve(path)
        if resolved is None:
            return f"[path outside repo or empty: {path!r}]"
        if not resolved.exists():
            return f"[file not found: {path}]"
        if resolved.is_dir():
            entries = sorted(str(e.relative_to(self.repo_root)) for e in resolved.iterdir())
            return "\n".join(entries[:200])
        try:
            lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        except Exception as exc:  # noqa: BLE001
            return f"[read error: {exc}]"
        if view_range and len(view_range) == 2:
            start = max(0, view_range[0] - 1)
            end = view_range[1]
            lines = lines[start:end]
        content = "".join(lines)
        if len(content) > _VIEW_OUTPUT_LIMIT:
            content = content[:_VIEW_OUTPUT_LIMIT] + "\n… [truncated]"
        numbered = "".join(
            f"{i + (view_range[0] if view_range else 1):4d}\t{line}"
            for i, line in enumerate(lines)
        )
        return numbered[:_VIEW_OUTPUT_LIMIT] if view_range else content

    def _str_replace(self, path: str, old_str: str, new_str: str) -> str:
        resolved = self._resolve(path)
        if resolved is None:
            return f"[path outside repo: {path!r}]"
        if not resolved.exists():
            return f"[file not found: {path}]"
        try:
            text = resolved.read_text(encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            return f"[read error: {exc}]"
        if old_str not in text:
            return f"[str_replace failed: old_str not found in {path}]"
        count = text.count(old_str)
        if count > 1:
            return (
                f"[str_replace failed: old_str appears {count} times in {path} — "
                "make it more specific]"
            )
        new_text = text.replace(old_str, new_str, 1)
        try:
            resolved.write_text(new_text, encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            return f"[write error: {exc}]"
        return f"[str_replace applied to {path}]"

    def _create(self, path: str, file_text: str) -> str:
        resolved = self._resolve(path)
        if resolved is None:
            return f"[path outside repo: {path!r}]"
        try:
            resolved.parent.mkdir(parents=True, exist_ok=True)
            resolved.write_text(file_text, encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            return f"[create error: {exc}]"
        return f"[created {path}]"

    def _insert(self, path: str, insert_line: int, new_str: str) -> str:
        resolved = self._resolve(path)
        if resolved is None:
            return f"[path outside repo: {path!r}]"
        if not resolved.exists():
            return f"[file not found: {path}]"
        try:
            lines = resolved.read_text(encoding="utf-8").splitlines(keepends=True)
            lines.insert(insert_line, new_str if new_str.endswith("\n") else new_str + "\n")
            resolved.write_text("".join(lines), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            return f"[insert error: {exc}]"
        return f"[inserted at line {insert_line} in {path}]"


class AnthropicBedrockClient:
    """Anthropic SDK client (via AWS Bedrock) with built-in bash + text_editor tools.

    Features vs the LangChain BedrockClient:
    - Proper system message with prompt caching (cache_control: ephemeral)
    - Anthropic native bash_20250124 + text_editor_20250124 tool types
    - Parallel tool call execution (ThreadPoolExecutor)
    - Extended thinking support (thinking: enabled)
    """

    BETAS = ["computer-use-2025-01-24"]

    def __init__(
        self,
        region: str,
        model_id: str,
        max_tokens: int = 16000,
        *,
        read_timeout_sec: int = 180,
        thinking_enabled: bool = False,
        thinking_budget_tokens: int = 8000,
    ) -> None:
        from anthropic import AnthropicBedrock

        self.model_id = model_id
        self.max_tokens = max_tokens
        self.read_timeout_sec = read_timeout_sec
        self.thinking_enabled = thinking_enabled
        self.thinking_budget_tokens = thinking_budget_tokens
        self._client = AnthropicBedrock(
            aws_region=region,
            max_retries=3,
            timeout=float(read_timeout_sec),
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _builtin_tools(self) -> list[dict[str, Any]]:
        return [
            {"type": "bash_20250124", "name": "bash"},
            {"type": "text_editor_20250124", "name": "str_replace_editor"},
        ]

    def _system_block(self, system_prompt: str) -> list[dict[str, Any]]:
        """System message with prompt caching on the stable part."""
        if not system_prompt:
            return []
        return [
            {
                "type": "text",
                "text": system_prompt.strip(),
                "cache_control": {"type": "ephemeral"},
            }
        ]

    def _thinking_params(self) -> dict[str, Any]:
        if not self.thinking_enabled:
            return {}
        return {"thinking": {"type": "enabled", "budget_tokens": self.thinking_budget_tokens}}

    def _dispatch_tool(
        self,
        block: Any,
        bash_exec: _BashExecutor,
        editor_exec: _TextEditorExecutor,
    ) -> tuple[str, str]:
        """Execute one tool_use block; returns (tool_use_id, result_text)."""
        tool_id = block.id
        tool_name = block.name
        tool_input = block.input or {}
        try:
            if tool_name == "bash":
                result = bash_exec.run(str(tool_input.get("command", "")))
            elif tool_name == "str_replace_editor":
                result = editor_exec.run(tool_input)
            else:
                result = f"[unknown built-in tool: {tool_name}]"
        except Exception as exc:  # noqa: BLE001
            result = f"[tool error: {exc}]"
            logger.warning("AnthropicBedrockClient: tool %s failed: %s", tool_name, exc)
        return tool_id, result

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def invoke_with_builtin_tools(
        self,
        user_prompt: str,
        system_prompt: str,
        repo_root: Path,
        *,
        read_only: bool = True,
        max_rounds: int = 12,
        max_attempts: int = 3,
    ) -> str:
        """Run the tool loop using bash + text_editor built-in tools."""
        bash_exec = _BashExecutor(repo_root, read_only=read_only, timeout=30)
        editor_exec = _TextEditorExecutor(repo_root, read_only=read_only)
        system = self._system_block(system_prompt)
        tools = self._builtin_tools()
        thinking_params = self._thinking_params()

        messages: list[dict[str, Any]] = [{"role": "user", "content": user_prompt}]
        last_text = ""

        for round_num in range(max_rounds):
            last_err: Exception | None = None
            response = None
            for attempt in range(max_attempts):
                try:
                    kwargs: dict[str, Any] = {
                        "model": self.model_id,
                        "max_tokens": self.max_tokens,
                        "messages": messages,
                        "tools": tools,
                        "betas": self.BETAS,
                        **thinking_params,
                    }
                    if system:
                        kwargs["system"] = system
                    response = self._client.beta.messages.create(**kwargs)
                    break
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
                    wait = 2**attempt
                    logger.warning(
                        "AnthropicBedrock round %s attempt %s failed: %s",
                        round_num + 1,
                        attempt + 1,
                        exc,
                    )
                    time.sleep(min(wait, 30))

            if response is None:
                raise RuntimeError(
                    f"AnthropicBedrock failed after {max_attempts} attempts"
                ) from last_err

            # Collect plain text from this response
            last_text = _extract_text_blocks(response.content)

            if response.stop_reason == "end_turn":
                return last_text

            # Find tool_use blocks
            tool_blocks = [b for b in response.content if getattr(b, "type", None) == "tool_use"]
            if not tool_blocks:
                return last_text

            # Append assistant turn
            messages.append({"role": "assistant", "content": response.content})

            # Execute tool calls in parallel
            tool_results: list[dict[str, Any]] = [None] * len(tool_blocks)  # type: ignore[list-item]
            with ThreadPoolExecutor(max_workers=min(len(tool_blocks), 4)) as pool:
                future_to_idx = {
                    pool.submit(self._dispatch_tool, block, bash_exec, editor_exec): i
                    for i, block in enumerate(tool_blocks)
                }
                for future in as_completed(future_to_idx):
                    idx = future_to_idx[future]
                    try:
                        tool_id, result = future.result()
                    except Exception as exc:  # noqa: BLE001
                        tool_id = tool_blocks[idx].id
                        result = f"[dispatch error: {exc}]"
                    tool_results[idx] = {
                        "type": "tool_result",
                        "tool_use_id": tool_id,
                        "content": result,
                    }

            messages.append({"role": "user", "content": tool_results})
            logger.debug(
                "AnthropicBedrock round %s: executed %s tool call(s)",
                round_num + 1,
                len(tool_blocks),
            )

        return last_text

    def invoke_text(self, user_prompt: str, system_prompt: str = "", max_attempts: int = 4) -> str:
        """Single-turn text completion with prompt caching."""
        system = self._system_block(system_prompt)
        for attempt in range(max_attempts):
            try:
                kwargs: dict[str, Any] = {
                    "model": self.model_id,
                    "max_tokens": self.max_tokens,
                    "messages": [{"role": "user", "content": user_prompt}],
                    **self._thinking_params(),
                }
                if system:
                    kwargs["system"] = system
                response = self._client.messages.create(**kwargs)
                return _extract_text_blocks(response.content)
            except Exception as exc:  # noqa: BLE001
                wait = 2**attempt
                logger.warning(
                    "AnthropicBedrock text attempt %s failed: %s", attempt + 1, exc
                )
                if attempt < max_attempts - 1:
                    time.sleep(min(wait, 30))
        return ""

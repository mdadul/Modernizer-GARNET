"""Tool definitions and executors for LLM agent tool use (Bedrock Converse API format)."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Any

from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.guardrails import GuardrailError, assert_write_path_allowed

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Bedrock Converse-compatible tool schemas
# ---------------------------------------------------------------------------

READ_FILE_SCHEMA: dict[str, Any] = {
    "name": "read_file",
    "description": (
        "Read a file from the repository. Use this to inspect source code, "
        "config files, or any text file before making decisions."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Repository-relative path (e.g. src/Foo.php or lib/utils.py).",
            },
            "max_chars": {
                "type": "integer",
                "description": "Maximum characters to return (default 8000).",
                "default": 8000,
            },
        },
        "required": ["path"],
    },
}

SEARCH_CODE_SCHEMA: dict[str, Any] = {
    "name": "search_code",
    "description": (
        "Search for a pattern across the repository using ripgrep. "
        "Returns matching lines with file paths and line numbers."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "description": "Regex or literal search pattern.",
            },
            "file_glob": {
                "type": "string",
                "description": "Optional glob to restrict search (e.g. '*.py', '**/*.ts').",
                "default": "",
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum number of matching lines to return (default 30).",
                "default": 30,
            },
        },
        "required": ["pattern"],
    },
}

LIST_FILES_SCHEMA: dict[str, Any] = {
    "name": "list_files",
    "description": (
        "List files in a directory within the repository. "
        "Use to understand module structure before deciding which files to touch."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "directory": {
                "type": "string",
                "description": "Repository-relative directory path (default: '.').",
                "default": ".",
            },
            "glob_pattern": {
                "type": "string",
                "description": "Optional glob filter (e.g. '*.py', '**/*.ts').",
                "default": "",
            },
            "max_entries": {
                "type": "integer",
                "description": "Maximum number of entries to return (default 80).",
                "default": 80,
            },
        },
    },
}

FIND_IMPORTS_SCHEMA: dict[str, Any] = {
    "name": "find_imports",
    "description": (
        "Find all files in the repository that import or reference a given module or symbol. "
        "Useful to understand blast radius before touching an API."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "symbol": {
                "type": "string",
                "description": "Module name, class name, or function name to search for.",
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum number of matching lines to return (default 40).",
                "default": 40,
            },
        },
        "required": ["symbol"],
    },
}

RUN_LINTER_SCHEMA: dict[str, Any] = {
    "name": "run_linter",
    "description": (
        "Run a read-only linter or syntax-check command on a specific file. "
        "Use to validate generated code before finalizing file_changes. "
        "Only safe read-only commands are permitted (no rm, git, curl, etc.)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": (
                    "Shell command to run (e.g. 'php -l src/Foo.php', "
                    "'python -m py_compile src/foo.py', 'npx tsc --noEmit')."
                ),
            },
            "timeout_sec": {
                "type": "integer",
                "description": "Timeout in seconds (default 30, max 60).",
                "default": 30,
            },
        },
        "required": ["command"],
    },
}

# Grouped schema collections
ALL_TOOL_SCHEMAS: list[dict[str, Any]] = [
    READ_FILE_SCHEMA,
    SEARCH_CODE_SCHEMA,
    LIST_FILES_SCHEMA,
    FIND_IMPORTS_SCHEMA,
    RUN_LINTER_SCHEMA,
]

ANALYSIS_TOOL_SCHEMAS: list[dict[str, Any]] = [
    READ_FILE_SCHEMA,
    SEARCH_CODE_SCHEMA,
    LIST_FILES_SCHEMA,
    FIND_IMPORTS_SCHEMA,
]

ENGINEER_TOOL_SCHEMAS: list[dict[str, Any]] = [
    READ_FILE_SCHEMA,
    SEARCH_CODE_SCHEMA,
    RUN_LINTER_SCHEMA,
]

# ---------------------------------------------------------------------------
# Tool executor implementations
# ---------------------------------------------------------------------------

_LINTER_BLOCKED_TOKENS = frozenset([
    "rm", "mv", "cp", "wget", "curl", "git", "ssh", "scp", "sudo",
    "chmod", "chown", "mkfifo", "eval", "exec",
])
_LINTER_BLOCKED_CHARS = frozenset([">", ";", "&", "|"])


def _safe_linter_command(command: str) -> bool:
    """Return True if the command appears read-only and safe."""
    stripped = command.strip()
    if not stripped:
        return False
    first_token = stripped.split()[0].split("/")[-1]  # handle full paths like /usr/bin/php
    if first_token in _LINTER_BLOCKED_TOKENS:
        return False
    return not any(c in command for c in _LINTER_BLOCKED_CHARS)


def execute_read_file(inputs: dict[str, Any], repo_root: Path, profile: RepoProfile) -> str:
    raw_path = str(inputs.get("path", "")).strip()
    max_chars = int(inputs.get("max_chars", 8000))
    max_chars = min(max(1, max_chars), profile.guardrails.max_repo_read_bytes)
    if not raw_path:
        return "[error: path is required]"
    try:
        assert_write_path_allowed(raw_path, profile.guardrails)
    except GuardrailError as e:
        return f"[blocked by guardrail: {e}]"
    target = (repo_root / raw_path).resolve()
    try:
        target.relative_to(repo_root.resolve())
    except ValueError:
        return "[error: path outside repo root]"
    if not target.exists():
        return f"[file not found: {raw_path}]"
    if not target.is_file():
        return f"[not a regular file: {raw_path}]"
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
        if len(text) > max_chars:
            text = text[:max_chars] + f"\n… [truncated at {max_chars} chars]"
        return text
    except Exception as exc:  # noqa: BLE001
        return f"[read error: {exc}]"


def execute_search_code(inputs: dict[str, Any], repo_root: Path, profile: RepoProfile) -> str:
    pattern = str(inputs.get("pattern", "")).strip()
    file_glob = str(inputs.get("file_glob", "")).strip()
    max_results = min(int(inputs.get("max_results", 30)), 100)
    if not pattern:
        return "[error: pattern is required]"
    cmd: list[str] = [
        "rg", "--no-heading", "--line-number", "--max-count", "1",
        f"--max-filesize={profile.guardrails.max_repo_read_bytes}",
    ]
    if file_glob:
        cmd += ["--glob", file_glob]
    cmd += [pattern, str(repo_root)]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=20, cwd=str(repo_root)
        )
        lines = result.stdout.splitlines()
        if not lines:
            return f"[no matches for: {pattern!r}]"
        limited = lines[:max_results]
        suffix = (
            f"\n[showing {len(limited)}/{len(lines)} matches]"
            if len(lines) > max_results
            else ""
        )
        return "\n".join(limited) + suffix
    except FileNotFoundError:
        return "[error: ripgrep (rg) not found on PATH]"
    except subprocess.TimeoutExpired:
        return "[error: search timed out]"
    except Exception as exc:  # noqa: BLE001
        return f"[search error: {exc}]"


def execute_list_files(inputs: dict[str, Any], repo_root: Path, profile: RepoProfile) -> str:
    directory = str(inputs.get("directory", ".")).strip() or "."
    glob_pattern = str(inputs.get("glob_pattern", "")).strip()
    max_entries = min(int(inputs.get("max_entries", 80)), 300)
    target_dir = (repo_root / directory).resolve()
    try:
        target_dir.relative_to(repo_root.resolve())
    except ValueError:
        return "[error: directory outside repo root]"
    if not target_dir.exists():
        return f"[directory not found: {directory}]"
    try:
        if glob_pattern:
            entries = sorted(target_dir.glob(glob_pattern))
        else:
            entries = sorted(target_dir.iterdir())
        paths = [
            str(p.relative_to(repo_root))
            for p in entries[:max_entries]
            if p.exists()
        ]
        suffix = (
            f"\n[showing {len(paths)}/{len(entries)} entries]"
            if len(entries) > max_entries
            else ""
        )
        return "\n".join(paths) + suffix if paths else "[empty directory]"
    except Exception as exc:  # noqa: BLE001
        return f"[list error: {exc}]"


def execute_find_imports(inputs: dict[str, Any], repo_root: Path, profile: RepoProfile) -> str:
    symbol = str(inputs.get("symbol", "")).strip()
    max_results = min(int(inputs.get("max_results", 40)), 100)
    if not symbol:
        return "[error: symbol is required]"
    cmd = [
        "rg", "--no-heading", "--line-number", "--max-count", "1",
        f"--max-filesize={profile.guardrails.max_repo_read_bytes}",
        symbol, str(repo_root),
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=20, cwd=str(repo_root)
        )
        lines = result.stdout.splitlines()
        if not lines:
            return f"[no references found for: {symbol!r}]"
        limited = lines[:max_results]
        suffix = (
            f"\n[showing {len(limited)}/{len(lines)} hits]"
            if len(lines) > max_results
            else ""
        )
        return "\n".join(limited) + suffix
    except FileNotFoundError:
        return "[error: ripgrep (rg) not found on PATH]"
    except subprocess.TimeoutExpired:
        return "[error: search timed out]"
    except Exception as exc:  # noqa: BLE001
        return f"[find_imports error: {exc}]"


def execute_run_linter(inputs: dict[str, Any], repo_root: Path, profile: RepoProfile) -> str:
    command = str(inputs.get("command", "")).strip()
    timeout_sec = min(int(inputs.get("timeout_sec", 30)), 60)
    if not command:
        return "[error: command is required]"
    if not _safe_linter_command(command):
        return f"[blocked: command not permitted: {command!r}]"
    try:
        result = subprocess.run(
            command,
            shell=True,  # noqa: S602
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            cwd=str(repo_root),
        )
        output = (result.stdout + result.stderr).strip()
        rc = result.returncode
        status = "OK" if rc == 0 else f"exit={rc}"
        if not output:
            return f"[linter {status}: no output]"
        return f"[linter {status}]\n{output[:4000]}"
    except subprocess.TimeoutExpired:
        return f"[error: linter timed out after {timeout_sec}s]"
    except Exception as exc:  # noqa: BLE001
        return f"[linter error: {exc}]"

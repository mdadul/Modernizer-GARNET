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

READ_FILE_RANGE_SCHEMA: dict[str, Any] = {
    "name": "read_file_range",
    "description": (
        "Read a specific line range from a file. More efficient than read_file for large files "
        "when you only need a particular section (e.g. a function body or class definition). "
        "Use find_symbol first to get the line number, then read surrounding context here."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Repository-relative file path.",
            },
            "start_line": {
                "type": "integer",
                "description": "First line to read (1-indexed, inclusive).",
            },
            "end_line": {
                "type": "integer",
                "description": "Last line to read (inclusive). Maximum range: 300 lines.",
            },
        },
        "required": ["path", "start_line", "end_line"],
    },
}

SEARCH_CODE_SCHEMA: dict[str, Any] = {
    "name": "search_code",
    "description": (
        "Search for a pattern across the repository using ripgrep. "
        "Returns ALL matching lines (up to max_results) with file paths, line numbers, "
        "and optional surrounding context. Use this to find every call-site or usage."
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
                "description": "Optional glob to restrict search (e.g. '*.php', '**/*.ts').",
                "default": "",
            },
            "context_lines": {
                "type": "integer",
                "description": "Lines of context before/after each match (default 2, max 5).",
                "default": 2,
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum number of matching lines to return (default 40).",
                "default": 40,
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

LIST_DIRECTORY_TREE_SCHEMA: dict[str, Any] = {
    "name": "list_directory_tree",
    "description": (
        "Show the directory/file tree structure of the repository or a subdirectory. "
        "Use this as your FIRST tool call to orient yourself in the codebase — understand "
        "module layout, discover related directories, and identify files to read next."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "directory": {
                "type": "string",
                "description": "Repo-relative directory to show (default '.' = repo root).",
                "default": ".",
            },
            "max_depth": {
                "type": "integer",
                "description": "Maximum depth to expand directories (default 3, max 5).",
                "default": 3,
            },
            "extensions": {
                "type": "string",
                "description": (
                    "Comma-separated file extensions to include (e.g. 'php,py,ts'). "
                    "Empty = all files."
                ),
                "default": "",
            },
        },
    },
}

FIND_IMPORTS_SCHEMA: dict[str, Any] = {
    "name": "find_imports",
    "description": (
        "Find all files that import, require, or reference a given module or symbol. "
        "Uses language-aware import patterns (use/require/import) for accurate blast-radius "
        "analysis. Falls back to text search when no language-specific pattern matches."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "symbol": {
                "type": "string",
                "description": "Module name, class name, or function name to search for.",
            },
            "language": {
                "type": "string",
                "description": (
                    "Language hint: 'php', 'python', 'javascript', 'typescript', or '' for auto. "
                    "When blank the profile language is used."
                ),
                "default": "",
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

FIND_SYMBOL_SCHEMA: dict[str, Any] = {
    "name": "find_symbol",
    "description": (
        "Find where a function, class, or method is DEFINED in the codebase. "
        "Returns file path and line number. Use before read_file_range to locate "
        "the exact definition you want to inspect or modify."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "Function, class, or method name to locate.",
            },
            "kind": {
                "type": "string",
                "description": (
                    "Symbol kind to narrow search: 'function', 'class', 'method', or 'any' "
                    "(default 'any')."
                ),
                "default": "any",
            },
            "file_glob": {
                "type": "string",
                "description": "Optional glob to restrict search (e.g. '*.php', 'src/**/*.py').",
                "default": "",
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum results to return (default 20).",
                "default": 20,
            },
        },
        "required": ["name"],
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
    READ_FILE_RANGE_SCHEMA,
    SEARCH_CODE_SCHEMA,
    LIST_FILES_SCHEMA,
    LIST_DIRECTORY_TREE_SCHEMA,
    FIND_IMPORTS_SCHEMA,
    FIND_SYMBOL_SCHEMA,
    RUN_LINTER_SCHEMA,
]

ANALYSIS_TOOL_SCHEMAS: list[dict[str, Any]] = [
    READ_FILE_SCHEMA,
    READ_FILE_RANGE_SCHEMA,
    SEARCH_CODE_SCHEMA,
    LIST_FILES_SCHEMA,
    LIST_DIRECTORY_TREE_SCHEMA,
    FIND_IMPORTS_SCHEMA,
    FIND_SYMBOL_SCHEMA,
]

ENGINEER_TOOL_SCHEMAS: list[dict[str, Any]] = [
    READ_FILE_SCHEMA,
    READ_FILE_RANGE_SCHEMA,
    SEARCH_CODE_SCHEMA,
    LIST_DIRECTORY_TREE_SCHEMA,
    FIND_SYMBOL_SCHEMA,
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


def _resolve_safe_path(raw_path: str, repo_root: Path) -> Path | None:
    """Resolve a repo-relative path, returning None if it escapes repo_root."""
    target = (repo_root / raw_path.strip()).resolve()
    try:
        target.relative_to(repo_root.resolve())
        return target
    except ValueError:
        return None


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
    target = _resolve_safe_path(raw_path, repo_root)
    if target is None:
        return "[error: path outside repo root]"
    if not target.exists():
        return f"[file not found: {raw_path}]"
    if not target.is_file():
        return f"[not a regular file: {raw_path}]"
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
        total_lines = text.count("\n") + 1
        if len(text) > max_chars:
            text = text[:max_chars] + f"\n… [truncated at {max_chars} chars; file has {total_lines} lines]"
        return text
    except Exception as exc:  # noqa: BLE001
        return f"[read error: {exc}]"


def execute_read_file_range(inputs: dict[str, Any], repo_root: Path, profile: RepoProfile) -> str:
    raw_path = str(inputs.get("path", "")).strip()
    try:
        start_line = int(inputs.get("start_line", 1))
        end_line = int(inputs.get("end_line", start_line + 50))
    except (TypeError, ValueError):
        return "[error: start_line and end_line must be integers]"
    if not raw_path:
        return "[error: path is required]"
    # Cap range to 300 lines
    end_line = min(end_line, start_line + 299)
    if start_line < 1:
        start_line = 1
    try:
        assert_write_path_allowed(raw_path, profile.guardrails)
    except GuardrailError as e:
        return f"[blocked by guardrail: {e}]"
    target = _resolve_safe_path(raw_path, repo_root)
    if target is None:
        return "[error: path outside repo root]"
    if not target.exists():
        return f"[file not found: {raw_path}]"
    if not target.is_file():
        return f"[not a regular file: {raw_path}]"
    try:
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(lines)
        slice_lines = lines[start_line - 1 : end_line]
        numbered = "\n".join(
            f"{start_line + i:>5} | {ln}" for i, ln in enumerate(slice_lines)
        )
        header = f"[{raw_path} lines {start_line}-{min(end_line, total)} / {total} total]\n"
        return header + numbered
    except Exception as exc:  # noqa: BLE001
        return f"[read error: {exc}]"


def execute_search_code(inputs: dict[str, Any], repo_root: Path, profile: RepoProfile) -> str:
    pattern = str(inputs.get("pattern", "")).strip()
    file_glob = str(inputs.get("file_glob", "")).strip()
    context_lines = min(int(inputs.get("context_lines", 2)), 5)
    max_results = min(int(inputs.get("max_results", 40)), 200)
    if not pattern:
        return "[error: pattern is required]"
    cmd: list[str] = [
        "rg", "--no-heading", "--line-number",
        f"--context={context_lines}",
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
            f"\n[showing {len(limited)}/{len(lines)} lines — use file_glob or a narrower "
            "pattern to reduce results]"
            if len(lines) > max_results
            else f"\n[{len(limited)} result lines]"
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


def execute_list_directory_tree(
    inputs: dict[str, Any], repo_root: Path, profile: RepoProfile
) -> str:
    directory = str(inputs.get("directory", ".")).strip() or "."
    max_depth = min(int(inputs.get("max_depth", 3)), 5)
    extensions_raw = str(inputs.get("extensions", "")).strip()
    ext_filter: set[str] = set()
    if extensions_raw:
        ext_filter = {e.strip().lstrip(".").lower() for e in extensions_raw.split(",") if e.strip()}

    target_dir = (repo_root / directory).resolve()
    try:
        target_dir.relative_to(repo_root.resolve())
    except ValueError:
        return "[error: directory outside repo root]"
    if not target_dir.exists():
        return f"[directory not found: {directory}]"

    lines: list[str] = [f"{directory}/"]
    _tree_recurse(target_dir, repo_root, lines, prefix="", depth=0, max_depth=max_depth,
                  ext_filter=ext_filter, counter=[0], limit=400)
    if len(lines) >= 400:
        lines.append("  … [truncated — use a subdirectory or add extensions filter]")
    return "\n".join(lines)


def _tree_recurse(
    directory: Path,
    repo_root: Path,
    lines: list[str],
    prefix: str,
    depth: int,
    max_depth: int,
    ext_filter: set[str],
    counter: list[int],
    limit: int,
) -> None:
    if depth >= max_depth or counter[0] >= limit:
        return
    try:
        entries = sorted(directory.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    except PermissionError:
        return
    dirs = [e for e in entries if e.is_dir() and not e.name.startswith(".")]
    files = [e for e in entries if e.is_file()]
    if ext_filter:
        files = [f for f in files if f.suffix.lstrip(".").lower() in ext_filter]

    all_shown = dirs + files
    for i, entry in enumerate(all_shown):
        if counter[0] >= limit:
            break
        is_last = i == len(all_shown) - 1
        connector = "└── " if is_last else "├── "
        child_prefix = prefix + ("    " if is_last else "│   ")
        name = entry.name + ("/" if entry.is_dir() else "")
        lines.append(f"{prefix}{connector}{name}")
        counter[0] += 1
        if entry.is_dir():
            _tree_recurse(entry, repo_root, lines, child_prefix, depth + 1, max_depth,
                          ext_filter, counter, limit)


def _import_patterns_for_language(symbol: str, language: str) -> list[str]:
    """Return language-aware regex patterns that match import/use/require of symbol."""
    lang = language.lower().strip()
    esc = symbol.replace("\\", "\\\\")
    if lang == "php":
        return [
            rf"use\b.*{esc}",
            rf"(require|include)(_once)?\s+['\"].*{esc}",
            rf"new\s+{esc}\b",
        ]
    if lang == "python":
        return [
            rf"from\s+\S*{esc}\S*\s+import",
            rf"import\s+\S*{esc}",
        ]
    if lang in ("javascript", "typescript"):
        return [
            rf"from\s+['\"].*{esc}['\"]",
            rf"require\(['\"].*{esc}['\"]",
            rf"import\s+.*{esc}",
        ]
    # Generic fallback
    return [esc]


def execute_find_imports(inputs: dict[str, Any], repo_root: Path, profile: RepoProfile) -> str:
    symbol = str(inputs.get("symbol", "")).strip()
    max_results = min(int(inputs.get("max_results", 40)), 150)
    language_hint = str(inputs.get("language", "")).strip()
    if not symbol:
        return "[error: symbol is required]"

    # Resolve effective language
    effective_lang = language_hint or getattr(profile, "language", "") or ""
    patterns = _import_patterns_for_language(symbol, effective_lang)

    all_lines: list[str] = []
    seen_files: set[str] = set()

    for pat in patterns:
        cmd = [
            "rg", "--no-heading", "--line-number",
            f"--max-filesize={profile.guardrails.max_repo_read_bytes}",
            pat, str(repo_root),
        ]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=20, cwd=str(repo_root)
            )
            for ln in result.stdout.splitlines():
                file_part = ln.split(":")[0] if ":" in ln else ""
                if file_part not in seen_files:
                    seen_files.add(file_part)
                    all_lines.append(ln)
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
            pass

    if not all_lines:
        # Fallback: plain text search
        cmd = [
            "rg", "--no-heading", "--line-number",
            f"--max-filesize={profile.guardrails.max_repo_read_bytes}",
            symbol, str(repo_root),
        ]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=20, cwd=str(repo_root)
            )
            all_lines = result.stdout.splitlines()
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception) as exc:
            return f"[find_imports error: {exc}]"

    if not all_lines:
        return f"[no references found for: {symbol!r}]"

    limited = all_lines[:max_results]
    suffix = (
        f"\n[showing {len(limited)}/{len(all_lines)} hits]"
        if len(all_lines) > max_results
        else f"\n[{len(limited)} hit(s)]"
    )
    return "\n".join(limited) + suffix


def _symbol_definition_patterns(name: str, kind: str) -> list[str]:
    """Return regex patterns that match definition sites for the symbol."""
    esc = name.replace("\\", "\\\\")
    k = kind.lower().strip()
    patterns: list[str] = []
    if k in ("class", "any"):
        patterns += [
            rf"^class\s+{esc}[\s({{:]",   # Python / JS
            rf"class\s+{esc}\b",           # PHP / generic
        ]
    if k in ("function", "any"):
        patterns += [
            rf"^def\s+{esc}\s*\(",         # Python
            rf"function\s+{esc}\s*\(",     # JS / PHP
            rf"public\s+(static\s+)?function\s+{esc}\s*\(",  # PHP methods
            rf"(const|let|var)\s+{esc}\s*=\s*(async\s+)?(\(|function)",  # JS arrow
        ]
    if k in ("method", "any"):
        patterns += [
            rf"def\s+{esc}\s*\(",          # Python method
            rf"(public|private|protected|static|async)\s+\w*\s*function\s+{esc}\s*\(",
        ]
    if not patterns:
        patterns = [rf"\b{esc}\b"]
    return patterns


def execute_find_symbol(inputs: dict[str, Any], repo_root: Path, profile: RepoProfile) -> str:
    name = str(inputs.get("name", "")).strip()
    kind = str(inputs.get("kind", "any")).strip()
    file_glob = str(inputs.get("file_glob", "")).strip()
    max_results = min(int(inputs.get("max_results", 20)), 60)
    if not name:
        return "[error: name is required]"

    patterns = _symbol_definition_patterns(name, kind)
    all_lines: list[str] = []
    seen: set[str] = set()

    for pat in patterns:
        cmd = [
            "rg", "--no-heading", "--line-number",
            f"--max-filesize={profile.guardrails.max_repo_read_bytes}",
        ]
        if file_glob:
            cmd += ["--glob", file_glob]
        cmd += [pat, str(repo_root)]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=15, cwd=str(repo_root)
            )
            for ln in result.stdout.splitlines():
                if ln not in seen:
                    seen.add(ln)
                    all_lines.append(ln)
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
            pass

    if not all_lines:
        return f"[no definition found for symbol: {name!r} (kind={kind!r})]"

    limited = all_lines[:max_results]
    suffix = (
        f"\n[showing {len(limited)}/{len(all_lines)} results]"
        if len(all_lines) > max_results
        else ""
    )
    return "\n".join(limited) + suffix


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

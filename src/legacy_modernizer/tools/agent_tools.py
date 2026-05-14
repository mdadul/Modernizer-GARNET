"""LangChain tool definitions for LLM agent use.

Each tool is built by a factory function that closes over ``repo_root`` and ``profile``.
The Pydantic input schemas define exactly what the LLM sees; runtime dependencies are
invisible to the model and validated at execution time via the ``args_schema``.
"""

from __future__ import annotations

import logging
import shlex
import subprocess
from pathlib import Path

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.guardrails import GuardrailError, assert_write_path_allowed

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Allowlist for run_linter
# ---------------------------------------------------------------------------

_ALLOWED_LINTER_EXECUTABLES = frozenset([
    # PHP
    "php",
    # Python
    "python", "python3", "py_compile", "flake8", "mypy", "pylint", "ruff", "pyflakes",
    # JavaScript / TypeScript
    "node", "npx", "tsc", "eslint", "biome",
    # Ruby
    "ruby", "rubocop",
    # Go
    "go", "golint", "staticcheck",
    # Rust
    "rustc", "cargo",
    # Shell / config
    "shellcheck", "hadolint", "yamllint", "jsonlint", "xmllint",
])

_ALLOWED_TEST_EXECUTABLES = frozenset([
    # Python
    "pytest", "python", "python3",
    # PHP
    "php", "phpunit", "pest",
    # JavaScript / TypeScript
    "jest", "vitest", "mocha", "jasmine", "node", "npx", "yarn", "npm", "pnpm",
    # Ruby
    "rspec", "ruby", "minitest",
    # Go
    "go",
    # Rust
    "cargo",
    # Generic
    "make",
])

# ---------------------------------------------------------------------------
# Input schemas (Pydantic) — what the LLM sees for each tool
# ---------------------------------------------------------------------------


class ReadFileInput(BaseModel):
    path: str = Field(description="Repository-relative path (e.g. src/Foo.php or lib/utils.py).")
    max_chars: int = Field(
        default=8000,
        description="Maximum characters to return (default 8000).",
    )


class ReadFileRangeInput(BaseModel):
    path: str = Field(description="Repository-relative file path.")
    start_line: int = Field(description="First line to read (1-indexed, inclusive).")
    end_line: int = Field(description="Last line to read (inclusive). Maximum range: 300 lines.")


class SearchCodeInput(BaseModel):
    pattern: str = Field(description="Regex or literal search pattern.")
    file_glob: str = Field(
        default="",
        description="Optional glob to restrict search (e.g. '*.php', '**/*.ts').",
    )
    context_lines: int = Field(
        default=2,
        description="Lines of context before/after each match (default 2, max 5).",
    )
    max_results: int = Field(
        default=40,
        description="Maximum number of matching lines to return (default 40).",
    )


class ListFilesInput(BaseModel):
    directory: str = Field(
        default=".",
        description="Repository-relative directory path (default: '.').",
    )
    glob_pattern: str = Field(
        default="",
        description="Optional glob filter (e.g. '*.py', '**/*.ts').",
    )
    max_entries: int = Field(
        default=80,
        description="Maximum number of entries to return (default 80).",
    )


class ListDirectoryTreeInput(BaseModel):
    directory: str = Field(
        default=".",
        description="Repo-relative directory to show (default '.' = repo root).",
    )
    max_depth: int = Field(
        default=3,
        description="Maximum depth to expand directories (default 3, max 5).",
    )
    extensions: str = Field(
        default="",
        description=(
            "Comma-separated file extensions to include (e.g. 'php,py,ts'). "
            "Empty = all files."
        ),
    )


class FindImportsInput(BaseModel):
    symbol: str = Field(description="Module name, class name, or function name to search for.")
    language: str = Field(
        default="",
        description=(
            "Language hint: 'php', 'python', 'javascript', 'typescript', or '' for auto. "
            "When blank the profile language is used."
        ),
    )
    max_results: int = Field(
        default=40,
        description="Maximum number of matching lines to return (default 40).",
    )


class FindSymbolInput(BaseModel):
    name: str = Field(description="Function, class, or method name to locate.")
    kind: str = Field(
        default="any",
        description=(
            "Symbol kind to narrow search: 'function', 'class', 'method', or 'any' "
            "(default 'any')."
        ),
    )
    file_glob: str = Field(
        default="",
        description="Optional glob to restrict search (e.g. '*.php', 'src/**/*.py').",
    )
    max_results: int = Field(
        default=20,
        description="Maximum results to return (default 20).",
    )


class RunLinterInput(BaseModel):
    command: str = Field(
        description=(
            "Linter command to run (e.g. 'php -l src/Foo.php', "
            "'python -m py_compile src/foo.py', 'ruff check src/foo.py', "
            "'npx tsc --noEmit'). Must start with an allowed executable."
        )
    )
    timeout_sec: int = Field(default=30, description="Timeout in seconds (default 30, max 60).")


class RunTestsInput(BaseModel):
    command: str = Field(
        description=(
            "Test command to run (e.g. 'pytest tests/test_foo.py -v', "
            "'php vendor/bin/phpunit tests/FooTest.php', "
            "'npx jest src/__tests__/foo.test.ts', "
            "'go test ./pkg/foo/...'). Must start with an allowed executable."
        )
    )
    timeout_sec: int = Field(
        default=60,
        description="Timeout in seconds (default 60, max 120). Tests run longer than linters.",
    )


# ---------------------------------------------------------------------------
# Path / safety helpers
# ---------------------------------------------------------------------------


def _resolve_safe_path(raw_path: str, repo_root: Path) -> Path | None:
    """Resolve a repo-relative path; return None if it escapes repo_root."""
    target = (repo_root / raw_path.strip()).resolve()
    try:
        target.relative_to(repo_root.resolve())
        return target
    except ValueError:
        return None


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
            _tree_recurse(
                entry, repo_root, lines, child_prefix,
                depth + 1, max_depth, ext_filter, counter, limit,
            )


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
    return [esc]


def _symbol_definition_patterns(name: str, kind: str) -> list[str]:
    """Return regex patterns that match definition sites for the symbol."""
    esc = name.replace("\\", "\\\\")
    k = kind.lower().strip()
    patterns: list[str] = []
    if k in ("class", "any"):
        patterns += [
            rf"^class\s+{esc}[\s({{:]",
            rf"class\s+{esc}\b",
        ]
    if k in ("function", "any"):
        patterns += [
            rf"^def\s+{esc}\s*\(",
            rf"function\s+{esc}\s*\(",
            rf"public\s+(static\s+)?function\s+{esc}\s*\(",
            rf"(const|let|var)\s+{esc}\s*=\s*(async\s+)?(\(|function)",
        ]
    if k in ("method", "any"):
        patterns += [
            rf"def\s+{esc}\s*\(",
            rf"(public|private|protected|static|async)\s+\w*\s*function\s+{esc}\s*\(",
        ]
    if not patterns:
        patterns = [rf"\b{esc}\b"]
    return patterns


# ---------------------------------------------------------------------------
# Core implementation functions (private)
# ---------------------------------------------------------------------------


def _impl_read_file(path: str, max_chars: int, *, repo_root: Path, profile: RepoProfile) -> str:
    max_chars = min(max(1, max_chars), profile.guardrails.max_repo_read_bytes)
    raw_path = path.strip()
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
        truncated = len(text) > max_chars
        if truncated:
            text = text[:max_chars]
        header = f"[{raw_path} — {total_lines} lines total"
        header += f", showing first {max_chars} chars]" if truncated else "]"
        suffix = (
            f"\n… [truncated at {max_chars} chars; use read_file_range to read further]"
            if truncated else ""
        )
        return header + "\n" + text + suffix
    except Exception as exc:  # noqa: BLE001
        return f"[read error: {exc}]"


def _impl_read_file_range(
    path: str, start_line: int, end_line: int, *, repo_root: Path, profile: RepoProfile
) -> str:
    raw_path = path.strip()
    if not raw_path:
        return "[error: path is required]"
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


def _impl_search_code(
    pattern: str,
    file_glob: str,
    context_lines: int,
    max_results: int,
    *,
    repo_root: Path,
    profile: RepoProfile,
) -> str:
    if not pattern:
        return "[error: pattern is required]"
    context_lines = min(context_lines, 5)
    max_results = min(max_results, 200)
    cmd: list[str] = [
        "rg", "--no-heading", "--line-number", "--smart-case",
        f"--context={context_lines}",
        f"--max-filesize={profile.guardrails.max_repo_read_bytes}",
    ]
    if file_glob:
        cmd += ["--glob", file_glob]
    cmd += [pattern, "."]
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


def _impl_list_files(
    directory: str,
    glob_pattern: str,
    max_entries: int,
    *,
    repo_root: Path,
    profile: RepoProfile,  # noqa: ARG001
) -> str:
    directory = directory.strip() or "."
    max_entries = min(max_entries, 300)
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
            str(p.relative_to(repo_root)) + ("/" if p.is_dir() else "")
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


def _impl_list_directory_tree(
    directory: str,
    max_depth: int,
    extensions: str,
    *,
    repo_root: Path,
    profile: RepoProfile,  # noqa: ARG001
) -> str:
    directory = directory.strip() or "."
    max_depth = min(max_depth, 5)
    ext_filter: set[str] = set()
    if extensions:
        ext_filter = {e.strip().lstrip(".").lower() for e in extensions.split(",") if e.strip()}

    target_dir = (repo_root / directory).resolve()
    try:
        target_dir.relative_to(repo_root.resolve())
    except ValueError:
        return "[error: directory outside repo root]"
    if not target_dir.exists():
        return f"[directory not found: {directory}]"

    lines: list[str] = [f"{directory}/"]
    _tree_recurse(
        target_dir, repo_root, lines, prefix="", depth=0, max_depth=max_depth,
        ext_filter=ext_filter, counter=[0], limit=400,
    )
    if len(lines) >= 400:
        lines.append("  … [truncated — use a subdirectory or add extensions filter]")
    return "\n".join(lines)


def _impl_find_imports(
    symbol: str,
    language: str,
    max_results: int,
    *,
    repo_root: Path,
    profile: RepoProfile,
) -> str:
    if not symbol:
        return "[error: symbol is required]"
    max_results = min(max_results, 150)
    effective_lang = language or getattr(profile, "language", "") or ""
    patterns = _import_patterns_for_language(symbol, effective_lang)

    all_lines: list[str] = []
    seen: set[str] = set()

    for pat in patterns:
        cmd = [
            "rg", "--no-heading", "--line-number", "--smart-case",
            f"--max-filesize={profile.guardrails.max_repo_read_bytes}",
            pat, ".",
        ]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=20, cwd=str(repo_root)
            )
            for ln in result.stdout.splitlines():
                if ln not in seen:
                    seen.add(ln)
                    all_lines.append(ln)
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):  # noqa: BLE001
            pass

    if not all_lines:
        cmd = [
            "rg", "--no-heading", "--line-number",
            f"--max-filesize={profile.guardrails.max_repo_read_bytes}",
            symbol, ".",
        ]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=20, cwd=str(repo_root)
            )
            all_lines = result.stdout.splitlines()
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception) as exc:  # noqa: BLE001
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


def _impl_find_symbol(
    name: str,
    kind: str,
    file_glob: str,
    max_results: int,
    *,
    repo_root: Path,
    profile: RepoProfile,
) -> str:
    if not name:
        return "[error: name is required]"
    max_results = min(max_results, 60)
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
        cmd += [pat, "."]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=15, cwd=str(repo_root)
            )
            for ln in result.stdout.splitlines():
                if ln not in seen:
                    seen.add(ln)
                    all_lines.append(ln)
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):  # noqa: BLE001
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


def _impl_run_linter(
    command: str, timeout_sec: int, *, repo_root: Path, profile: RepoProfile  # noqa: ARG001
) -> str:
    command = command.strip()
    timeout_sec = min(timeout_sec, 60)
    if not command:
        return "[error: command is required]"
    try:
        argv = shlex.split(command)
    except ValueError as exc:
        return f"[error: could not parse command: {exc}]"
    if not argv:
        return "[error: empty command after parsing]"

    executable = Path(argv[0]).name
    if executable not in _ALLOWED_LINTER_EXECUTABLES:
        allowed = ", ".join(sorted(_ALLOWED_LINTER_EXECUTABLES))
        return (
            f"[blocked: {executable!r} is not in the allowed linter list. "
            f"Allowed: {allowed}]"
        )
    try:
        result = subprocess.run(
            argv,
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
    except FileNotFoundError:
        return f"[error: executable {executable!r} not found on PATH]"
    except subprocess.TimeoutExpired:
        return f"[error: linter timed out after {timeout_sec}s]"
    except Exception as exc:  # noqa: BLE001
        return f"[linter error: {exc}]"


def _impl_run_tests(
    command: str, timeout_sec: int, *, repo_root: Path, profile: RepoProfile  # noqa: ARG001
) -> str:
    command = command.strip()
    timeout_sec = min(timeout_sec, 120)
    if not command:
        return "[error: command is required]"
    try:
        argv = shlex.split(command)
    except ValueError as exc:
        return f"[error: could not parse command: {exc}]"
    if not argv:
        return "[error: empty command after parsing]"

    executable = Path(argv[0]).name
    if executable not in _ALLOWED_TEST_EXECUTABLES:
        allowed = ", ".join(sorted(_ALLOWED_TEST_EXECUTABLES))
        return (
            f"[blocked: {executable!r} is not in the allowed test-runner list. "
            f"Allowed: {allowed}]"
        )
    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            cwd=str(repo_root),
        )
        output = (result.stdout + result.stderr).strip()
        rc = result.returncode
        status = "PASSED" if rc == 0 else f"FAILED (exit={rc})"
        if not output:
            return f"[tests {status}: no output]"
        return f"[tests {status}]\n{output[:6000]}"
    except FileNotFoundError:
        return f"[error: executable {executable!r} not found on PATH]"
    except subprocess.TimeoutExpired:
        return f"[error: test run timed out after {timeout_sec}s]"
    except Exception as exc:  # noqa: BLE001
        return f"[test error: {exc}]"


# ---------------------------------------------------------------------------
# Individual tool factories — each closes over repo_root and profile
# ---------------------------------------------------------------------------


def _make_read_file_tool(repo_root: Path, profile: RepoProfile) -> BaseTool:
    @tool(args_schema=ReadFileInput)
    def read_file(path: str, max_chars: int = 8000) -> str:
        """Read a file from the repository. Use this to inspect source code,
        config files, or any text file before making decisions."""
        return _impl_read_file(path, max_chars, repo_root=repo_root, profile=profile)

    return read_file  # type: ignore[return-value]


def _make_read_file_range_tool(repo_root: Path, profile: RepoProfile) -> BaseTool:
    @tool(args_schema=ReadFileRangeInput)
    def read_file_range(path: str, start_line: int, end_line: int) -> str:
        """Read a specific line range from a file. More efficient than read_file for large
        files when you only need a particular section (e.g. a function body or class
        definition). Use find_symbol first to get the line number, then read context here."""
        return _impl_read_file_range(
            path, start_line, end_line, repo_root=repo_root, profile=profile
        )

    return read_file_range  # type: ignore[return-value]


def _make_search_code_tool(repo_root: Path, profile: RepoProfile) -> BaseTool:
    @tool(args_schema=SearchCodeInput)
    def search_code(
        pattern: str,
        file_glob: str = "",
        context_lines: int = 2,
        max_results: int = 40,
    ) -> str:
        """Search for a pattern across the repository using ripgrep. Returns ALL matching
        lines (up to max_results) with file paths, line numbers, and optional surrounding
        context. Use this to find every call-site or usage."""
        return _impl_search_code(
            pattern, file_glob, context_lines, max_results,
            repo_root=repo_root, profile=profile,
        )

    return search_code  # type: ignore[return-value]


def _make_list_files_tool(repo_root: Path, profile: RepoProfile) -> BaseTool:
    @tool(args_schema=ListFilesInput)
    def list_files(directory: str = ".", glob_pattern: str = "", max_entries: int = 80) -> str:
        """List files in a directory within the repository. Directories are shown with a
        trailing '/'. Use to understand module structure before deciding which files to touch."""
        return _impl_list_files(
            directory, glob_pattern, max_entries, repo_root=repo_root, profile=profile
        )

    return list_files  # type: ignore[return-value]


def _make_list_directory_tree_tool(repo_root: Path, profile: RepoProfile) -> BaseTool:
    @tool(args_schema=ListDirectoryTreeInput)
    def list_directory_tree(
        directory: str = ".", max_depth: int = 3, extensions: str = ""
    ) -> str:
        """Show the directory/file tree structure of the repository or a subdirectory.
        Use this as your FIRST tool call to orient yourself in the codebase — understand
        module layout, discover related directories, and identify files to read next."""
        return _impl_list_directory_tree(
            directory, max_depth, extensions, repo_root=repo_root, profile=profile
        )

    return list_directory_tree  # type: ignore[return-value]


def _make_find_imports_tool(repo_root: Path, profile: RepoProfile) -> BaseTool:
    @tool(args_schema=FindImportsInput)
    def find_imports(symbol: str, language: str = "", max_results: int = 40) -> str:
        """Find all files that import, require, or reference a given module or symbol.
        Uses language-aware import patterns (use/require/import) for accurate blast-radius
        analysis. Falls back to text search when no language-specific pattern matches."""
        return _impl_find_imports(
            symbol, language, max_results, repo_root=repo_root, profile=profile
        )

    return find_imports  # type: ignore[return-value]


def _make_find_symbol_tool(repo_root: Path, profile: RepoProfile) -> BaseTool:
    @tool(args_schema=FindSymbolInput)
    def find_symbol(
        name: str, kind: str = "any", file_glob: str = "", max_results: int = 20
    ) -> str:
        """Find where a function, class, or method is DEFINED in the codebase. Returns
        file path and line number. Use before read_file_range to locate the exact
        definition you want to inspect or modify."""
        return _impl_find_symbol(
            name, kind, file_glob, max_results, repo_root=repo_root, profile=profile
        )

    return find_symbol  # type: ignore[return-value]


def _make_run_linter_tool(repo_root: Path, profile: RepoProfile) -> BaseTool:
    @tool(args_schema=RunLinterInput)
    def run_linter(command: str, timeout_sec: int = 30) -> str:
        """Run a read-only linter or syntax-check command on a specific file. Use to
        validate generated code before finalizing file_changes. Only an explicit allowlist
        of safe executables is permitted: php, python/python3, ruff, mypy, flake8, pylint,
        node, npx, tsc, eslint, biome, ruby, rubocop, go, shellcheck, hadolint, and more."""
        return _impl_run_linter(command, timeout_sec, repo_root=repo_root, profile=profile)

    return run_linter  # type: ignore[return-value]


def _make_run_tests_tool(repo_root: Path, profile: RepoProfile) -> BaseTool:
    @tool(args_schema=RunTestsInput)
    def run_tests(command: str, timeout_sec: int = 60) -> str:
        """Run an existing test suite command to verify code changes are correct. Use after
        generating file_changes to confirm no regressions. Supports pytest, phpunit, jest,
        vitest, mocha, rspec, go test, cargo test, and more. Timeout up to 120 seconds."""
        return _impl_run_tests(command, timeout_sec, repo_root=repo_root, profile=profile)

    return run_tests  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Tool group factories — return ready-to-use BaseTool lists
# ---------------------------------------------------------------------------


def make_analysis_tools(repo_root: Path, profile: RepoProfile) -> list[BaseTool]:
    """Tools for Planner / Analyst / Architect: read and search, no linter."""
    return [
        _make_read_file_tool(repo_root, profile),
        _make_read_file_range_tool(repo_root, profile),
        _make_search_code_tool(repo_root, profile),
        _make_list_files_tool(repo_root, profile),
        _make_list_directory_tree_tool(repo_root, profile),
        _make_find_imports_tool(repo_root, profile),
        _make_find_symbol_tool(repo_root, profile),
    ]


def make_engineer_tools(repo_root: Path, profile: RepoProfile) -> list[BaseTool]:
    """Tools for Engineer: read/search subset plus run_linter and run_tests."""
    return [
        _make_read_file_tool(repo_root, profile),
        _make_read_file_range_tool(repo_root, profile),
        _make_search_code_tool(repo_root, profile),
        _make_list_directory_tree_tool(repo_root, profile),
        _make_find_symbol_tool(repo_root, profile),
        _make_find_imports_tool(repo_root, profile),
        _make_run_linter_tool(repo_root, profile),
        _make_run_tests_tool(repo_root, profile),
    ]


def make_all_tools(repo_root: Path, profile: RepoProfile) -> list[BaseTool]:
    """All available tools."""
    return [
        *make_analysis_tools(repo_root, profile),
        _make_run_linter_tool(repo_root, profile),
    ]


# ---------------------------------------------------------------------------
# Public helper: direct linter call (used by engineer.py outside tool loop)
# ---------------------------------------------------------------------------


def execute_run_linter(command: str, timeout_sec: int, repo_root: Path, profile: RepoProfile) -> str:
    """Run a linter command directly (not through the tool loop)."""
    return _impl_run_linter(command, timeout_sec, repo_root=repo_root, profile=profile)


def execute_run_tests(command: str, timeout_sec: int, repo_root: Path, profile: RepoProfile) -> str:
    """Run a test command directly (not through the tool loop)."""
    return _impl_run_tests(command, timeout_sec, repo_root=repo_root, profile=profile)

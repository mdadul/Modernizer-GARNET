"""Deterministic scanner that converts PatternSpec entries into Findings.

Falls back to a pure-Python grep when ripgrep (rg) is not on PATH.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
from fnmatch import fnmatch
from pathlib import Path

from legacy_modernizer.backlog.models import Finding
from legacy_modernizer.profile import PatternSpec

logger = logging.getLogger(__name__)

# Built-in patterns used when the profile defines none.
_BUILTIN_PATTERNS: dict[str, list[PatternSpec]] = {
    "python": [
        PatternSpec(
            id="bare_except",
            description="Bare `except:` swallows all errors including KeyboardInterrupt.",
            regex=r"except\s*:",
            include_globs=["**/*.py"],
            exclude_globs=["**/.venv/**", "**/venv/**", "**/.tox/**"],
            severity="error",
            priority=20,
            modern_equivalent="except Exception as exc: (or a narrower type)",
            migration_hints=[
                "Replace bare `except:` with `except Exception as exc:` and log the error.",
                "Catch the narrowest exception type that applies.",
            ],
        ),
        PatternSpec(
            id="broad_except",
            description="`except Exception:` catches everything; prefer specific exception types.",
            regex=r"except Exception:",
            include_globs=["**/*.py"],
            exclude_globs=["**/.venv/**", "**/venv/**", "**/.tox/**", "**/tests/**"],
            severity="warning",
            priority=40,
            modern_equivalent="Catch the narrowest exception type; log with exc_info=True.",
            migration_hints=[
                "Identify the actual exception type raised and catch only that.",
                "Always log exc_info=True when catching broad exceptions.",
            ],
        ),
        PatternSpec(
            id="noqa_suppression",
            description="`# noqa` suppresses a lint rule without explanation.",
            regex=r"# noqa",
            include_globs=["**/*.py"],
            exclude_globs=["**/.venv/**", "**/venv/**"],
            severity="info",
            priority=80,
            modern_equivalent="Fix the underlying lint violation rather than suppressing it.",
            migration_hints=[
                "Review the flagged rule and fix the code to comply.",
                "If suppression is truly necessary, add an inline comment explaining why.",
            ],
        ),
        PatternSpec(
            id="untyped_any",
            description="`Any` annotation defeats static type checking.",
            regex=r":\s*Any\b|-> Any\b|, Any\]|\[Any\b",
            include_globs=["**/*.py"],
            exclude_globs=["**/.venv/**", "**/venv/**", "**/tests/**"],
            severity="info",
            priority=70,
            modern_equivalent="Replace `Any` with a concrete type, TypeVar, or Protocol.",
            migration_hints=[
                "Inspect all callers to infer the actual type.",
                "Introduce a TypeVar for generic containers.",
            ],
        ),
        PatternSpec(
            id="type_ignore",
            description="`# type: ignore` suppresses mypy without explanation.",
            regex=r"# type:\s*ignore",
            include_globs=["**/*.py"],
            exclude_globs=["**/.venv/**", "**/venv/**"],
            severity="info",
            priority=75,
            modern_equivalent="Fix the underlying type error or use cast() with a comment.",
            migration_hints=[
                "Run mypy locally to see the full error message.",
                "Use `cast()` with a comment if the suppression is intentional.",
            ],
        ),
    ],
    "php": [
        PatternSpec(
            id="mysql_deprecated",
            description="Deprecated `mysql_*` extension removed in PHP 7.",
            regex=r"\bmysql_(?:connect|query|fetch|close|select_db|real_escape_string)\b",
            include_globs=["**/*.php"],
            exclude_globs=["**/vendor/**"],
            severity="error",
            priority=10,
            modern_equivalent="Use PDO or MySQLi with prepared statements.",
            migration_hints=[
                "Replace mysql_connect() with new PDO() or new mysqli().",
                "Use prepared statements to prevent SQL injection.",
            ],
        ),
        PatternSpec(
            id="error_suppression",
            description="Error-suppression operator `@` hides failures silently.",
            regex=r"@\s*\w+\s*\(",
            include_globs=["**/*.php"],
            exclude_globs=["**/vendor/**"],
            severity="warning",
            priority=30,
            modern_equivalent="Use try/catch blocks and proper error handling.",
            migration_hints=[
                "Remove the `@` operator and wrap the call in try/catch.",
                "Log errors explicitly rather than suppressing them.",
            ],
        ),
        PatternSpec(
            id="global_variable",
            description="`global` keyword couples functions to global state.",
            regex=r"\bglobal\s+\$\w+",
            include_globs=["**/*.php"],
            exclude_globs=["**/vendor/**"],
            severity="warning",
            priority=50,
            modern_equivalent="Pass dependencies via constructor or function parameter.",
            migration_hints=[
                "Extract the global into a service class and inject it.",
                "Use dependency injection containers if available.",
            ],
        ),
        PatternSpec(
            id="var_dump_debug",
            description="`var_dump` / `print_r` left in production code.",
            regex=r"\b(?:var_dump|print_r|var_export)\s*\(",
            include_globs=["**/*.php"],
            exclude_globs=["**/vendor/**", "**/tests/**"],
            severity="warning",
            priority=60,
            modern_equivalent="Use a PSR-3 logger (Monolog) for debug output.",
            migration_hints=["Replace with $logger->debug() calls.", "Remove entirely if debug-only."],
        ),
        PatternSpec(
            id="todo_comment",
            description="TODO/FIXME/HACK comment marks unfinished work.",
            regex=r"#\s*(?:TODO|FIXME|HACK|XXX)\b|//\s*(?:TODO|FIXME|HACK|XXX)\b",
            include_globs=["**/*.php"],
            exclude_globs=["**/vendor/**"],
            severity="info",
            priority=90,
            modern_equivalent="Track in the issue tracker; remove comment once addressed.",
            migration_hints=["Create a ticket for each TODO and link it in a comment.", "Remove stale TODOs that are no longer actionable."],
        ),
    ],
}


def default_patterns(language: str) -> list[PatternSpec]:
    """Return built-in patterns for the given language (normalised to lowercase)."""
    lang = (language or "").strip().lower()
    return list(_BUILTIN_PATTERNS.get(lang, []))


def _snippet_hash(snippet: str) -> str:
    return hashlib.sha256(snippet.encode("utf-8")).hexdigest()[:16]


def _finding_id(file_path: str, line: int, pattern_id: str, snippet_hash: str) -> str:
    raw = f"{file_path}:{line}:{pattern_id}:{snippet_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _glob_matches_path(path_str: str, globs: list[str]) -> bool:
    """Return True if path_str matches any of the given globs."""
    for g in globs:
        # Strip leading **/ for simple suffix matching
        g_norm = g.lstrip("*/")
        if fnmatch(path_str, g) or fnmatch(path_str, f"*/{g_norm}") or fnmatch(Path(path_str).name, g_norm):
            return True
    return False


def _python_grep(
    root: Path,
    spec: PatternSpec,
    *,
    max_findings: int,
    snippet_chars: int,
    seen: set[str],
    findings: list[Finding],
) -> None:
    """Pure-Python fallback when ripgrep is not available."""
    try:
        pattern = re.compile(spec.regex)
    except re.error as e:
        logger.warning("pattern_scan: invalid regex %r for %s: %s", spec.regex, spec.id, e)
        return

    include_globs = spec.include_globs or ["**/*"]
    exclude_globs = spec.exclude_globs or []

    for abs_path in root.rglob("*"):
        if len(findings) >= max_findings:
            return
        if not abs_path.is_file():
            continue
        rel = str(abs_path.relative_to(root))

        if not _glob_matches_path(rel, include_globs):
            continue
        if exclude_globs and _glob_matches_path(rel, exclude_globs):
            continue

        try:
            text = abs_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        for line_no, line in enumerate(text.splitlines(), start=1):
            if len(findings) >= max_findings:
                return
            if pattern.search(line):
                snippet = line.strip()[:snippet_chars]
                sh = _snippet_hash(snippet)
                fid = _finding_id(rel, line_no, spec.id, sh)
                if fid in seen:
                    continue
                seen.add(fid)
                findings.append(
                    Finding(
                        id=fid,
                        file_path=rel,
                        line=line_no,
                        pattern_id=spec.id,
                        snippet=snippet,
                        snippet_hash=sh,
                        severity=spec.severity,
                    )
                )


def scan_repo(
    repo_root: Path,
    patterns: list[PatternSpec],
    *,
    max_findings: int = 500,
    snippet_chars: int = 240,
) -> list[Finding]:
    """Scan repo for each PatternSpec. Uses ripgrep when available, Python fallback otherwise."""
    findings: list[Finding] = []
    seen: set[str] = set()
    rg_available: bool | None = None  # None = not yet tested

    for spec in patterns:
        if len(findings) >= max_findings:
            break

        # Try ripgrep first (fast); fall back to Python grep if rg is absent.
        if rg_available is not False:
            cmd = ["rg", "--json", "--line-number", spec.regex]
            for glob in (spec.include_globs or []):
                cmd += ["--glob", glob]
            for glob in (spec.exclude_globs or []):
                cmd += ["--glob", f"!{glob}"]
            cmd.append(".")

            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=30, cwd=str(repo_root)
                )
                rg_available = True
            except FileNotFoundError:
                logger.warning(
                    "pattern_scan: ripgrep (rg) not found on PATH — switching to Python fallback. "
                    "Install ripgrep for faster scans: https://github.com/BurntSushi/ripgrep"
                )
                rg_available = False
            except subprocess.TimeoutExpired:
                continue

        if rg_available is False:
            _python_grep(
                repo_root, spec,
                max_findings=max_findings,
                snippet_chars=snippet_chars,
                seen=seen,
                findings=findings,
            )
            continue

        for raw_line in result.stdout.splitlines():
            if len(findings) >= max_findings:
                break
            try:
                record = json.loads(raw_line)
            except json.JSONDecodeError:
                continue
            if record.get("type") != "match":
                continue

            data = record["data"]
            file_path = data["path"]["text"]
            line_no = data["line_number"]
            snippet = data["lines"]["text"].strip()[:snippet_chars]

            sh = _snippet_hash(snippet)
            fid = _finding_id(file_path, line_no, spec.id, sh)
            if fid in seen:
                continue
            seen.add(fid)

            findings.append(
                Finding(
                    id=fid,
                    file_path=file_path,
                    line=line_no,
                    pattern_id=spec.id,
                    snippet=snippet,
                    snippet_hash=sh,
                    severity=spec.severity,
                )
            )

    return findings

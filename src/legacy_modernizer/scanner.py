"""Regex + glob scanner for configured patterns."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterable
from pathlib import Path

from legacy_modernizer.backlog.models import Finding
from legacy_modernizer.profile import PatternSpec, RepoProfile

logger = logging.getLogger(__name__)


def _matches_glob(path: Path, root: Path, globs: Iterable[str]) -> bool:
    rel = path.relative_to(root).as_posix()
    from fnmatch import fnmatch

    return any(fnmatch(rel, g) for g in globs)


SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        "dist",
        "build",
        ".tox",
        ".mypy_cache",
        ".gradle",
        "target",
        ".idea",
        ".next",
        ".nuxt",
        ".output",
        ".turbo",
        ".parcel-cache",
        "Pods",
        ".dart_tool",
        "bower_components",
        ".cache",
        "coverage",
    }
)


def _should_skip_path(path: Path, root: Path) -> bool:
    try:
        rel = path.relative_to(root)
    except ValueError:
        return True
    return any(part in SKIP_DIR_NAMES for part in rel.parts)


def _iter_files(repo_root: Path, include: list[str], exclude: list[str]) -> Iterable[Path]:
    for p in repo_root.rglob("*"):
        if not p.is_file():
            continue
        if _should_skip_path(p, repo_root):
            continue
        if not _matches_glob(p, repo_root, include):
            continue
        if exclude and _matches_glob(p, repo_root, exclude):
            continue
        yield p


def _snippet_hash(snippet: str) -> str:
    return hashlib.sha256(snippet.encode("utf-8")).hexdigest()[:16]


def _finding_id(file_path: str, line: int, pattern_id: str, snippet_hash: str) -> str:
    raw = f"{file_path}:{line}:{pattern_id}:{snippet_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def scan_pattern(repo_root: Path, pattern: PatternSpec, max_matches: int) -> list[Finding]:
    findings: list[Finding] = []
    try:
        rx = re.compile(pattern.regex)
    except re.error as e:
        logger.warning("Invalid regex for pattern %s: %s", pattern.id, e)
        return findings

    count = 0
    for file_path in _iter_files(repo_root, pattern.include_globs, pattern.exclude_globs):
        if count >= max_matches:
            break
        try:
            text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = file_path.relative_to(repo_root).as_posix()
        line_start = 1
        for line in text.splitlines():
            if count >= max_matches:
                break
            m = rx.search(line)
            if m:
                snippet = line.strip()[:500]
                sh = _snippet_hash(snippet)
                fid = _finding_id(rel, line_start, pattern.id, sh)
                findings.append(
                    Finding(
                        id=fid,
                        file_path=rel,
                        line=line_start,
                        pattern_id=pattern.id,
                        snippet=snippet,
                        snippet_hash=sh,
                        severity=pattern.severity,
                    )
                )
                count += 1
            line_start += 1
    return findings


def scan_repo(repo_root: Path, profile: RepoProfile) -> list[Finding]:
    cap = profile.policies.max_findings_per_discover
    all_findings: list[Finding] = []
    for pattern in profile.patterns:
        if len(all_findings) >= cap:
            break
        remaining = cap - len(all_findings)
        all_findings.extend(scan_pattern(repo_root, pattern, remaining))
    return all_findings

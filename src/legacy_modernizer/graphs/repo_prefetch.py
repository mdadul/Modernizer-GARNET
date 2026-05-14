"""Deterministic repo reads / search to widen Engineer context (bounded)."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from pathlib import Path

from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.tools import read_repo_file_for_agent

logger = logging.getLogger(__name__)


def _snippet_search_token(snippet: str) -> str | None:
    """Pick a conservative identifier-like token from a code snippet for rg."""
    for m in re.finditer(r"\b[A-Za-z_][A-Za-z0-9_]{2,40}\b", snippet):
        tok = m.group(0)
        if tok.lower() in {"the", "and", "for", "new", "return", "public", "function", "class"}:
            continue
        return tok
    return None


def run_bounded_rg(
    repo_root: Path,
    profile: RepoProfile,
    pattern: str,
    *,
    max_lines: int,
    max_bytes: int,
) -> str:
    """Run ripgrep in repo_root with hard caps; return empty if rg missing or error."""
    if not shutil.which("rg"):
        logger.warning("repo_prefetch: ripgrep (rg) not on PATH; skipping search")
        return ""
    proc = subprocess.run(
        [
            "rg",
            "--line-number",
            "--no-heading",
            "--max-count",
            str(max(1, max_lines)),
            "--glob",
            "!**/vendor/**",
            "--glob",
            "!**/.git/**",
            pattern,
            ".",
        ],
        cwd=str(repo_root.resolve()),
        capture_output=True,
        text=True,
        timeout=45,
    )
    if proc.returncode not in (0, 1):
        logger.warning("repo_prefetch: rg failed: %s", (proc.stderr or "")[:400])
        return ""
    out = proc.stdout or ""
    if len(out.encode("utf-8")) > max_bytes:
        truncated = out.encode("utf-8")[:max_bytes].decode("utf-8", errors="replace")
        out = truncated + "\n… _(rg truncated)_\n"
    return out


def _find_test_file(repo_root: Path, rel_path: str) -> Path | None:
    """Heuristically locate the test file for a source file."""
    stem = Path(rel_path).stem
    parent = Path(rel_path).parent
    suffix = Path(rel_path).suffix
    candidates = [
        # Python
        repo_root / "tests" / f"test_{stem}.py",
        repo_root / parent / f"test_{stem}.py",
        repo_root / parent / f"{stem}_test.py",
        repo_root / "tests" / parent / f"test_{stem}.py",
        # PHP
        repo_root / "tests" / f"{stem}Test.php",
        repo_root / "tests" / parent / f"{stem}Test.php",
        # TypeScript / JavaScript
        repo_root / parent / f"{stem}.test{suffix}",
        repo_root / parent / f"{stem}.spec{suffix}",
        repo_root / "__tests__" / f"{stem}.test{suffix}",
    ]
    return next((p for p in candidates if p.exists()), None)


def build_engineer_prefetch_block(
    profile: RepoProfile,
    repo_root: Path,
    architect_paths: list[str],
    snippet: str,
    *,
    finding_rel: str | None = None,
) -> str:
    """Return markdown-ish text for the Engineer user prompt; respects tool call budget."""
    budget = max(1, profile.guardrails.max_tool_calls_per_task)
    max_chars = max(2000, profile.guardrails.engineer_prefetch_max_chars)
    parts: list[str] = []
    used = 0
    calls = 0

    def add_block(title: str, body: str) -> None:
        nonlocal used, calls
        if calls >= budget or not body.strip():
            return
        chunk = f"### {title}\n```\n{body.strip()}\n```\n"
        if used + len(chunk) > max_chars:
            return
        parts.append(chunk)
        used += len(chunk)
        calls += 1

    for rel in architect_paths[:16]:
        if calls >= budget:
            break
        rel = rel.strip()
        if not rel:
            continue
        try:
            body = read_repo_file_for_agent(profile, repo_root, rel)
        except Exception as e:  # noqa: BLE001
            logger.debug("prefetch skip %s: %s", rel, e)
            continue
        add_block(f"File `{rel}`", body[: min(80_000, profile.guardrails.max_repo_read_bytes)])

    tok = _snippet_search_token(snippet)
    if tok and calls < budget:
        rg_out = run_bounded_rg(
            repo_root,
            profile,
            re.escape(tok),
            max_lines=min(40, budget * 5),
            max_bytes=max_chars - used - 200,
        )
        if rg_out.strip():
            add_block(f"rg `{tok}` (first hits)", rg_out)

    # Fetch up to 2 test files (finding file first, then architect files)
    test_candidates = ([finding_rel] if finding_rel else []) + list(architect_paths[:8])
    test_files_added = 0
    for rel in test_candidates:
        if test_files_added >= 2 or calls >= budget:
            break
        test_path = _find_test_file(repo_root, rel)
        if test_path is None:
            continue
        test_rel = str(test_path.relative_to(repo_root))
        if any(f"File `{test_rel}`" in p for p in parts):
            continue
        try:
            body = read_repo_file_for_agent(profile, repo_root, test_rel)
        except Exception as e:  # noqa: BLE001
            logger.debug("prefetch skip test %s: %s", test_rel, e)
            continue
        add_block(f"Related tests `{test_rel}`", body[:4000])
        test_files_added += 1

    if not parts:
        return ""
    return "## Gathered context (deterministic prefetch)\n\n" + "\n".join(parts)

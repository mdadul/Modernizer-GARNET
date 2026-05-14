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


def build_engineer_prefetch_block(
    profile: RepoProfile,
    repo_root: Path,
    architect_paths: list[str],
    snippet: str,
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

    if not parts:
        return ""
    return "## Gathered context (deterministic prefetch)\n\n" + "\n".join(parts)

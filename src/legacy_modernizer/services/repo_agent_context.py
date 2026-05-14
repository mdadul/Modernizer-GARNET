"""Load repo-local operator markdown (skills, rules, AGENTS.md) for LLM prompts.

Contract — search roots (relative to ``repo_root``):

- When ``profile.repo_operator_context.globs`` is empty, the loader expands these
  defaults (deduplicated, sorted):

  - ``.agents/skills/**/SKILL.md`` — common Cursor / agent skill entrypoints
  - ``.agents/**/*.md`` — other agent markdown under ``.agents/``
  - ``AGENTS.md`` — repo-level agent instructions
  - ``.cursor/rules/**/*.md`` — Cursor project rules

Caps:

- ``repo_operator_context.max_files`` — max distinct files read after matching
- ``repo_operator_context.per_file_max_chars`` — per-file body cap before join
- ``repo_operator_context.max_total_chars`` — hard cap on the returned block

Policy:

- Only regular files under ``repo_root`` (resolved); path must not escape
  ``repo_root``.
- Paths matching ``guardrails.blocked_path_substrings`` (case-insensitive) are
  skipped (same policy as ``read_repo_file_bounded``).
- Files that look binary (NUL in the first probe) are skipped.

Dry run:

- If ``dry_run`` is true and ``profile.subagents.run_llm_in_dry_run`` is false,
  returns an empty string (callers skip LLM; avoid large reads).
- If ``dry_run`` is true and ``run_llm_in_dry_run`` is true, uses reduced
  ``max_files`` / ``max_total_chars`` / ``per_file_max_chars`` so Bedrock
  prompts stay small in dry-run test invocations.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from legacy_modernizer.core.exceptions import GuardrailError
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.guardrails import assert_write_path_allowed, redact_secrets_in_text

logger = logging.getLogger(__name__)

_DEFAULT_GLOBS: tuple[str, ...] = (
    ".agents/skills/**/SKILL.md",
    ".agents/**/*.md",
    "AGENTS.md",
    ".cursor/rules/**/*.md",
)

_PROBE = 8192


def _default_globs() -> tuple[str, ...]:
    return _DEFAULT_GLOBS


def _is_probably_text(path: Path) -> bool:
    try:
        chunk = path.read_bytes()[:_PROBE]
    except OSError:
        return False
    return b"\x00" not in chunk


def _under_repo(repo_root: Path, candidate: Path) -> bool:
    root = repo_root.resolve()
    try:
        target = candidate.resolve()
    except OSError:
        return False
    return target == root or root in target.parents


def _glob_matches(repo_root: Path, pattern: str) -> list[Path]:
    """Expand a glob relative to ``repo_root`` (recursive ``**`` supported)."""
    if ".." in pattern or pattern.startswith("/"):
        logger.warning("repo_agent_context: ignored unsafe glob %r", pattern)
        return []
    try:
        paths = sorted({p for p in repo_root.glob(pattern) if p.is_file()})
    except OSError as e:
        logger.info("repo_agent_context: glob %r failed: %s", pattern, e)
        return []
    out: list[Path] = []
    for p in paths:
        if not _under_repo(repo_root, p):
            continue
        out.append(p)
    return out


def _effective_limits(
    profile: RepoProfile,
    *,
    dry_run: bool,
) -> tuple[int, int, int]:
    """Return (max_files, max_total_chars, per_file_max_chars)."""
    cfg = profile.repo_operator_context
    mf, tc, pfc = cfg.max_files, cfg.max_total_chars, cfg.per_file_max_chars
    if dry_run and not profile.subagents.run_llm_in_dry_run:
        return (0, 0, 0)
    if dry_run and profile.subagents.run_llm_in_dry_run:
        return (min(mf, 8), min(tc, 8000), min(pfc, 4000))
    return (mf, tc, pfc)


def _collect_paths(repo_root: Path, profile: RepoProfile) -> list[Path]:
    cfg = profile.repo_operator_context
    globs = tuple(cfg.globs) if cfg.globs else _default_globs()
    seen: set[Path] = set()
    ordered: list[Path] = []
    for pat in globs:
        for p in _glob_matches(repo_root, pat):
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                ordered.append(p)
    return ordered


def _read_file_excerpt(
    repo_root: Path,
    path: Path,
    per_file_max: int,
    *,
    profile: RepoProfile,
) -> str | None:
    rel = path.relative_to(repo_root.resolve()).as_posix()
    try:
        assert_write_path_allowed(rel, profile.guardrails)
    except GuardrailError:
        return None
    if not _is_probably_text(path):
        return None
    try:
        raw = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if per_file_max > 0 and len(raw) > per_file_max:
        raw = raw[:per_file_max] + "\n\n… _(truncated: repo_operator_context.per_file_max_chars)_\n"
    return raw


@dataclass(frozen=True)
class RepoAgentContextLoad:
    """Structured result for tests and diagnostics."""

    excerpts: list[tuple[str, str]]
    """(repo-relative posix path, body) pairs in read order."""
    truncated_total: bool
    """True if ``max_total_chars`` cut the aggregate output."""


def load_repo_operator_context(
    repo_root: Path,
    profile: RepoProfile,
    *,
    dry_run: bool = False,
) -> RepoAgentContextLoad:
    """Read and concatenate labeled markdown excerpts from configured globs."""
    max_files, max_total, per_file = _effective_limits(profile, dry_run=dry_run)
    if max_files <= 0 or max_total <= 0:
        return RepoAgentContextLoad(excerpts=[], truncated_total=False)

    root = repo_root.resolve()
    candidates = _collect_paths(root, profile)
    excerpts: list[tuple[str, str]] = []
    total = 0
    truncated_total = False
    for path in candidates:
        if len(excerpts) >= max_files:
            break
        body = _read_file_excerpt(root, path, per_file, profile=profile)
        if not body:
            continue
        rel = path.relative_to(root).as_posix()
        header = f"### Repo file: `{rel}`\n\n"
        sep = "\n\n---\n\n"
        block = header + body + sep
        if total + len(block) > max_total:
            remain = max_total - total - len(header) - len(sep)
            if remain <= 0:
                truncated_total = True
                break
            trimmed = body[:remain] + "\n\n… _(truncated: repo_operator_context.max_total_chars)_\n"
            excerpts.append((rel, trimmed))
            total += len(header) + len(trimmed) + len(sep)
            truncated_total = True
            break
        excerpts.append((rel, body))
        total += len(block)
    return RepoAgentContextLoad(excerpts=excerpts, truncated_total=truncated_total)


def format_repo_operator_context_section(
    profile: RepoProfile,
    repo_root: Path,
    *,
    dry_run: bool = False,
) -> str:
    """Return a markdown section for LLM user prompts, or empty string if none."""
    load = load_repo_operator_context(repo_root, profile, dry_run=dry_run)
    if not load.excerpts:
        return ""
    inner = "".join(
        f"### Repo file: `{rel}`\n\n{body}\n\n---\n\n" for rel, body in load.excerpts
    )
    return redact_secrets_in_text(
        "## Repo operator skills & agent documentation\n\n"
        "_The following excerpts come from repo-local markdown (skills, rules, "
        "AGENTS.md). Follow them when they do not conflict with the profile._\n\n"
        f"{inner}"
    ).rstrip()

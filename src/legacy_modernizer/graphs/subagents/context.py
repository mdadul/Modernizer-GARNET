"""Read bounded file context around a finding for subagents."""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def read_surrounding_context(
    repo_root: Path,
    rel_path: str,
    line_1based: int,
    max_chars: int,
) -> str:
    """Return a slice of the file around `line_1based` (1-based), capped by max_chars."""
    path = (repo_root / rel_path).resolve()
    if repo_root not in path.parents and path != repo_root:
        logger.warning("Context read skipped (path outside repo): %s", rel_path)
        return ""
    if not path.is_file():
        return ""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        logger.warning("Could not read %s: %s", rel_path, e)
        return ""
    lines = text.splitlines(keepends=True)
    if not lines:
        return ""
    idx = max(0, min(line_1based - 1, len(lines) - 1))
    # expand outward until max_chars
    lo = hi = idx
    size = len(lines[idx])
    while size < max_chars and (lo > 0 or hi < len(lines) - 1):
        if lo > 0:
            lo -= 1
            size += len(lines[lo])
        if size >= max_chars:
            break
        if hi < len(lines) - 1:
            hi += 1
            size += len(lines[hi])
    chunk = "".join(lines[lo : hi + 1])
    header = f"--- File: {rel_path} (lines {lo + 1}-{hi + 1} of {len(lines)}) ---\n"
    out = header + chunk
    if len(out) > max_chars:
        return out[:max_chars] + "\n... [truncated]"
    return out

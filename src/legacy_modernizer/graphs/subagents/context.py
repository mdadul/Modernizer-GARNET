"""Read bounded file context around a finding for subagents."""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# Width of the line-number column (right-aligned, padded with spaces).
_LINENUM_WIDTH = 5


def read_surrounding_context(
    repo_root: Path,
    rel_path: str,
    line_1based: int,
    max_chars: int,
) -> str:
    """Return a line-numbered slice of the file centred on ``line_1based``.

    The window expands symmetrically outward from the anchor line until the
    accumulated character budget reaches *max_chars*.  Line numbers are
    prepended so LLMs can reference precise line ranges in follow-up tool
    calls (e.g. ``read_file_range``).  The anchor line is marked with ``>``
    so the finding location is immediately visible.

    Returns an empty string when the file is missing, unreadable, or resolves
    outside the repository root.
    """
    resolved_root = repo_root.resolve()
    path = (repo_root / rel_path).resolve()
    try:
        path.relative_to(resolved_root)
    except ValueError:
        logger.warning("Context read skipped (path outside repo): %s", rel_path)
        return ""

    if not path.is_file():
        return ""

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        logger.warning("Could not read %s: %s", rel_path, e)
        return ""

    lines = text.splitlines(keepends=False)
    if not lines:
        return ""

    total = len(lines)
    idx = max(0, min(line_1based - 1, total - 1))

    # Each displayed line costs: LINENUM_WIDTH + len(" |") + content + len("\n").
    _prefix = _LINENUM_WIDTH + 3

    lo = hi = idx
    size = _prefix + len(lines[idx])

    # Expand symmetrically: alternate lo and hi so context is balanced around
    # the anchor.  Both sides carry the same overshoot guard.
    while size < max_chars:
        expanded = False
        if lo > 0:
            lo -= 1
            size += _prefix + len(lines[lo])
            expanded = True
            if size >= max_chars:
                break
        if hi < total - 1:
            hi += 1
            size += _prefix + len(lines[hi])
            expanded = True
            if size >= max_chars:
                break
        if not expanded:
            break

    # Build numbered output; mark the anchor line with ">".
    numbered: list[str] = []
    for i in range(lo, hi + 1):
        lineno = i + 1
        marker = ">" if lineno == line_1based else " "
        numbered.append(f"{lineno:>{_LINENUM_WIDTH}}{marker}| {lines[i]}")

    header = f"--- {rel_path} [lines {lo + 1}–{hi + 1} of {total}] ---\n"
    out = header + "\n".join(numbered)

    if len(out) <= max_chars:
        return out

    # Truncate at the last complete line boundary to avoid a half-line.
    truncated = out[:max_chars]
    last_nl = truncated.rfind("\n")
    if last_nl > len(header):
        truncated = truncated[:last_nl]
    return truncated + "\n... [truncated]"

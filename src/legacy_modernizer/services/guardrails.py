"""Production guardrails: path policy, prompt size limits, safe truncation."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from legacy_modernizer.core.exceptions import GuardrailError
from legacy_modernizer.profile import GuardrailsConfig

__all__ = [
    "assert_write_path_allowed",
    "clamp_text",
    "redact_secrets_in_text",
    "read_repo_file_bounded",
]


def clamp_text(text: str, max_chars: int) -> str:
    """Truncate with a clear marker (character count, not grapheme-aware)."""
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    marker = "\n\n… _(truncated by guardrails.max_llm_user_chars)_\n"
    if len(marker) >= max_chars:
        marker = "\n[truncated]\n"
    if len(marker) >= max_chars:
        return text[:max_chars]
    head = max_chars - len(marker)
    return text[:head] + marker


_AWS_KEYISH = re.compile(
    r"(AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|"
    r"aws_secret_access_key|xox[baprs]-[0-9a-z-]{10,}|"
    r"-----BEGIN [A-Z ]+PRIVATE KEY-----)",
    re.IGNORECASE,
)


def redact_secrets_in_text(text: str) -> str:
    """Best-effort redaction for snippets in LLM prompts (not a full DLP solution)."""
    return _AWS_KEYISH.sub("[REDACTED]", text)


def assert_write_path_allowed(relative_path: str, cfg: GuardrailsConfig) -> None:
    """Reject paths that look like secrets, env, or SSH material."""
    rel = PurePosixPath(relative_path).as_posix().lower()
    if rel.startswith("../") or "/../" in rel:
        raise GuardrailError(f"Path traversal not allowed: {relative_path!r}")
    for needle in cfg.blocked_path_substrings:
        n = needle.lower().strip()
        if not n:
            continue
        if n in rel:
            raise GuardrailError(
                f"Refusing path matching guardrail substring {needle!r}: {relative_path!r}"
            )


def read_repo_file_bounded(
    repo_root: Path,
    relative: str,
    max_bytes: int,
    *,
    guardrails: GuardrailsConfig,
) -> str:
    """Read a repo-relative file for agent tools; raises GuardrailError if disallowed."""
    assert_write_path_allowed(relative, guardrails)
    root = repo_root.resolve()
    target = (root / relative).resolve()
    if root not in target.parents and target != root:
        raise GuardrailError("Path escapes repo_root")
    if not target.is_file():
        raise GuardrailError(f"Not a file: {relative!r}")
    data = target.read_bytes()[: max_bytes + 1]
    if len(data) > max_bytes:
        return data[:max_bytes].decode("utf-8", errors="replace") + "\n… _(truncated)_\n"
    return data.decode("utf-8", errors="replace")

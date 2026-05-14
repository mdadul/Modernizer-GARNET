"""Stable, guardrailed primitives for agent-style callers (bounded reads)."""

from __future__ import annotations

from pathlib import Path

from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.guardrails import read_repo_file_bounded

__all__ = ["read_repo_file_for_agent"]


def read_repo_file_for_agent(profile: RepoProfile, repo_root: Path, relative: str) -> str:
    """Read a repo file with path policy and byte cap from ``profile.guardrails``."""
    return read_repo_file_bounded(
        repo_root,
        relative,
        profile.guardrails.max_repo_read_bytes,
        guardrails=profile.guardrails,
    )

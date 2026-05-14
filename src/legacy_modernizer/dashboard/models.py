"""Pydantic models for the web dashboard (repos + pattern intents)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field


def _iso_now() -> str:
    return datetime.now(tz=UTC).isoformat()


class PatternIntent(BaseModel):
    """User-defined legacy smell vs target modern practice (journey UX)."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    legacy_label: str = ""
    modern_approach: str = ""
    notes: str = ""


class StoredRepo(BaseModel):
    """A repository the operator added from the web UI."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    name: str
    repo_root: str
    profile_path: str
    backlog_path: str | None = None
    runs_log_path: str | None = None
    github_repository: str | None = None
    """Set when the repo was imported from GitHub (owner/repo)."""
    analysis_guidance: str = ""
    """Free-form operator notes: legacy smells, targets, constraints (shown in analysis stream)."""
    pattern_intents: list[PatternIntent] = Field(default_factory=list)
    """Deprecated in UI; kept for backward compatibility with stored JSON."""
    created_at: str = Field(default_factory=_iso_now)
    updated_at: str = Field(default_factory=_iso_now)


class StoredRepoCreate(BaseModel):
    name: str
    repo_root: str
    profile_path: str
    backlog_path: str | None = None
    runs_log_path: str | None = None


class StoredRepoPatch(BaseModel):
    name: str | None = None
    repo_root: str | None = None
    profile_path: str | None = None
    backlog_path: str | None = None
    runs_log_path: str | None = None
    github_repository: str | None = None
    analysis_guidance: str | None = None
    pattern_intents: list[PatternIntent] | None = None


class StoredRepoFromGitHub(BaseModel):
    """Import a repository from a GitHub URL (clone + generated profile)."""

    github_url: str
    display_name: str | None = None
    git_ref: str | None = Field(
        default=None,
        description="Optional branch or tag; defaults to the repo default branch from the API.",
    )

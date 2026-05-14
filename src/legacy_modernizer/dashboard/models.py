"""Pydantic models for the web dashboard (repos + pattern intents)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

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
    pattern_doc_paths: list[str] = Field(
        default_factory=list,
        description=(
            "Optional Markdown paths (repo-relative or absolute under workspace) for governance."
        ),
    )
    governance_output_path: str | None = Field(
        default=None,
        description="If set, first-start / governance jobs write the checklist Markdown here.",
    )
    agent_collection_month: str | None = Field(
        default=None,
        description="YYYY-MM passed to discover/worker when started from the dashboard.",
    )
    agent_collection_week: str | None = Field(
        default=None,
        description="ISO week label for discover stamping (e.g. 2026-W20).",
    )
    agent_worker_target_week: str | None = Field(
        default=None,
        description="ISO week filter for worker-only picks.",
    )
    agent_max_new_tasks: int | None = Field(
        default=None,
        description="Cap for discover when invoked from the dashboard (None = no cap).",
    )
    agent_autonomous_enabled: bool = Field(
        default=False,
        description="When true, the background scheduler runs discover+worker on an interval.",
    )
    agent_interval_seconds: int = Field(
        default=3600,
        ge=60,
        le=86400 * 7,
        description="Minimum seconds between autonomous scheduler cycles for this repo.",
    )
    agent_last_cycle_at: str | None = Field(
        default=None,
        description="ISO timestamp of the last autonomous or dashboard agent cycle completion.",
    )
    agent_last_failed_at: str | None = Field(
        default=None,
        description=(
            "ISO timestamp of the last failed agent job; autonomous scheduler "
            "applies a short cooldown before retrying."
        ),
    )
    # --- Macro orchestration quotas (UTC day / ISO week buckets) ---
    agent_quota_day_utc: str | None = Field(
        default=None,
        description="UTC calendar date (YYYY-MM-DD) for daily counters.",
    )
    agent_quota_week_iso: str | None = Field(
        default=None,
        description="ISO week label (e.g. 2026-W20) for weekly discover counter.",
    )
    agent_quota_discover_day: int = Field(default=0, ge=0)
    agent_quota_discover_week: int = Field(default=0, ge=0)
    agent_quota_worker_tasks_day: int = Field(default=0, ge=0)
    agent_quota_pr_review_day: int = Field(
        default=0,
        ge=0,
        description="PR review sweep completions counted for the UTC day bucket.",
    )
    agent_orchestration_max_discover_per_day: int | None = Field(
        default=None,
        ge=0,
        description="Override profile orchestration limit; None = use profile YAML.",
    )
    agent_orchestration_max_discover_per_week: int | None = Field(
        default=None,
        ge=0,
        description="Override profile weekly discover cap.",
    )
    agent_orchestration_max_worker_tasks_per_day: int | None = Field(
        default=None,
        ge=0,
        description="Override profile worker tasks/day cap.",
    )
    agent_orchestration_max_pr_review_cycles_per_day: int | None = Field(
        default=None,
        ge=0,
        description="Override profile PR review cycles/day cap.",
    )
    agent_webhook_last_at: str | None = Field(
        default=None,
        description="ISO timestamp of last accepted GitHub webhook (ops signal).",
    )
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
    pattern_doc_paths: list[str] | None = None
    governance_output_path: str | None = None
    agent_collection_month: str | None = None
    agent_collection_week: str | None = None
    agent_worker_target_week: str | None = None
    agent_max_new_tasks: int | None = None
    agent_autonomous_enabled: bool | None = None
    agent_interval_seconds: int | None = None
    agent_last_cycle_at: str | None = None
    agent_last_failed_at: str | None = None
    agent_quota_day_utc: str | None = None
    agent_quota_week_iso: str | None = None
    agent_quota_discover_day: int | None = None
    agent_quota_discover_week: int | None = None
    agent_quota_worker_tasks_day: int | None = None
    agent_quota_pr_review_day: int | None = None
    agent_orchestration_max_discover_per_day: int | None = None
    agent_orchestration_max_discover_per_week: int | None = None
    agent_orchestration_max_worker_tasks_per_day: int | None = None
    agent_orchestration_max_pr_review_cycles_per_day: int | None = None
    agent_webhook_last_at: str | None = None


class RecoverStaleBody(BaseModel):
    """POST /api/dashboard/repos/{id}/recover-stale — re-queue stale in_progress tasks."""

    older_than_minutes: int = Field(default=90, ge=1, le=10_080)


class AgentJobStartBody(BaseModel):
    """POST /api/dashboard/repos/{id}/agent-jobs"""

    kind: Literal[
        "first_start",
        "run_cycle",
        "discover",
        "worker",
        "governance",
        "pr_review",
    ] = "first_start"
    dry_run: bool = False
    skip_governance: bool = Field(
        default=False,
        description=(
            "If false and governance_output_path is set, write governance before discover."
        ),
    )
    skip_discover: bool = Field(
        default=False,
        description="If true with run_cycle, only run worker.",
    )
    pr_number: int | None = Field(
        default=None,
        ge=1,
        description="For pr_review: explicit PR number; if unset, latest backlog pr_url is used.",
    )


class StoredRepoFromGitHub(BaseModel):
    """Import a repository from a GitHub URL (clone + generated profile)."""

    github_url: str
    display_name: str | None = None
    git_ref: str | None = Field(
        default=None,
        description="Optional branch or tag; defaults to the repo default branch from the API.",
    )

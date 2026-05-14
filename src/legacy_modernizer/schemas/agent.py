"""Pydantic models for agent job request bodies."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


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

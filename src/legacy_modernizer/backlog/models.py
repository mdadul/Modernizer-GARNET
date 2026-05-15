"""Backlog and finding data structures."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Finding(BaseModel):
    id: str
    file_path: str
    line: int
    pattern_id: str
    snippet: str
    snippet_hash: str
    severity: str = "warning"


class BacklogTask(BaseModel):
    task_id: str
    status: Literal["queued", "in_progress", "done", "blocked", "error"] = "queued"
    priority: int = 100
    pattern_id: str = ""
    findings: list[Finding] = Field(default_factory=list)
    content_hash: str = ""
    last_error: str | None = None
    pr_url: str | None = None
    branch_name: str | None = None
    meta: dict = Field(default_factory=dict)
    description: str = ""
    """Human-readable statement of what this task should accomplish and why."""
    implementation_notes: list[str] = Field(default_factory=list)
    """Concrete steps or patterns the engineer should apply (from PatternSpec.migration_hints)."""

    # --- Agile ticket fields ---
    title: str = ""
    """Short imperative title (≤ 80 chars) for the ticket."""
    user_story: str = ""
    """As a [role], I want [goal] so that [benefit]."""
    acceptance_criteria: list[str] = Field(default_factory=list)
    """Bullet list of verifiable done conditions."""
    technical_notes: list[str] = Field(default_factory=list)
    """Implementation hints beyond migration_hints: patterns, APIs, constraints."""
    category: Literal["legacy_refactor", "test_coverage", "security", "performance", "deprecation", "style"] = "legacy_refactor"
    """Ticket category to support triage and sprint planning."""
    estimate_points: int = 0
    """Story-point estimate (0 = unset)."""
    priority_label: Literal["high", "medium", "low"] = "medium"
    """Human-readable priority label derived from numeric priority."""


class BacklogEnvelope(BaseModel):
    version: int = 1
    updated_at: str = ""
    tasks: list[BacklogTask] = Field(default_factory=list)


class WorkerRunRecord(BaseModel):
    run_id: str
    task_id: str
    started_at: str
    outcome: str
    pr_url: str | None = None
    log_ref: str | None = None
    failure_stage: str | None = None
    detail: str | None = None

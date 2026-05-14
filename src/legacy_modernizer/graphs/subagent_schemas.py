"""Validated LLM payloads for worker subagents (Analyst / Architect / Engineer)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class FailureMode(BaseModel):
    model_config = {"extra": "ignore"}

    mode: str = ""
    mitigation: str = ""


class AnalystReportPayload(BaseModel):
    model_config = {"extra": "ignore"}

    risk_notes: str = ""
    failure_modes: list[FailureMode] = Field(default_factory=list)
    go_recommendation: str = "go"
    rationale: str = ""
    modernization_alignment: str = ""
    modernization_opportunities: list[str] = Field(default_factory=list)


class CodePattern(BaseModel):
    model_config = {"extra": "ignore"}

    file: str = ""
    before: str = ""
    after: str = ""
    explanation: str = ""


class ArchitectStructuredPayload(BaseModel):
    model_config = {"extra": "ignore"}

    files_to_touch: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    modernization_steps: list[str] = Field(default_factory=list)
    target_apis: list[str] = Field(default_factory=list)
    subtasks: list[str] = Field(
        default_factory=list,
        description="Ordered implementation checklist for the Engineer.",
    )
    test_strategy: str = Field(
        default="",
        description="How to verify the change is correct (unit tests, integration, manual steps).",
    )
    rollback_notes: str = Field(
        default="",
        description="What to check/revert if the change causes issues in production.",
    )
    code_patterns: list[CodePattern] = Field(
        default_factory=list,
        description="Concrete before/after code examples the Engineer should apply.",
    )


class EngineerFileChange(BaseModel):
    model_config = {"extra": "ignore"}

    path: str
    content: str


class EngineerOutputPayload(BaseModel):
    model_config = {"extra": "ignore"}

    file_changes: list[EngineerFileChange] = Field(default_factory=list)
    summary: str = ""
    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description=(
            "Self-assessed confidence 0-1: 1.0=fully correct, ≥0.7=mostly done, "
            "<0.5=partial implementation requiring human review."
        ),
    )


def parse_analyst_report(data: dict[str, Any]) -> AnalystReportPayload:
    raw_fm = data.get("failure_modes") or []
    fm: list[dict[str, Any]] = []
    if isinstance(raw_fm, list):
        for item in raw_fm:
            if isinstance(item, dict):
                fm.append(item)
    merged = {**data, "failure_modes": fm}
    return AnalystReportPayload.model_validate(merged)


def parse_architect_payload(data: dict[str, Any]) -> ArchitectStructuredPayload:
    return ArchitectStructuredPayload.model_validate(data)


def engineer_changes_as_dicts(payload: EngineerOutputPayload) -> list[dict[str, str]]:
    return [{"path": c.path, "content": c.content} for c in payload.file_changes]


def parse_engineer_output(data: dict[str, Any]) -> EngineerOutputPayload:
    fc = data.get("file_changes")
    if not isinstance(fc, list):
        fc = []
    rows: list[dict[str, Any]] = []
    for item in fc:
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            content = item.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            rows.append({"path": item["path"], "content": content})
    raw_conf = data.get("confidence")
    try:
        confidence = float(raw_conf) if raw_conf is not None else 0.0
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))
    return EngineerOutputPayload.model_validate(
        {"file_changes": rows, "summary": data.get("summary", ""), "confidence": confidence}
    )

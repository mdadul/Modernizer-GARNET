"""Multi-repository registry (YAML): checkout, profile, optional pattern docs."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class RegistryRepoEntry(BaseModel):
    """One repo the platform may modernize — independent paths and profile per repo."""

    id: str = Field(..., description="Stable id for logs and UI keys.")
    enabled: bool = True
    repo_root: str = Field(..., description="Absolute or workspace-relative git checkout root.")
    profile: str = Field(..., description="Path to RepoProfile YAML for this repo.")
    pattern_docs: list[str] = Field(
        default_factory=list,
        description="Markdown paths: per-repo pattern notes (dos/don'ts context for agents).",
    )
    notes: str = ""


class RegistryFile(BaseModel):
    version: Literal[1] = 1
    repos: list[RegistryRepoEntry] = Field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> RegistryFile:
        p = Path(path)
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Registry must be a mapping: {p}")
        return cls.model_validate(raw)

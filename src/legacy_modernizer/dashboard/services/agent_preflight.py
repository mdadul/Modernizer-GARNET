"""Lightweight checks before starting dashboard agent jobs (no heavy I/O)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from legacy_modernizer.dashboard.store import get_repo_store
from legacy_modernizer.http_paths import optional_allowed_path, resolve_allowed_path, workspace_root
from legacy_modernizer.profile import RepoProfile


def _resolve_paths(
    profile: RepoProfile,
    backlog: Path | None,
    runs: Path | None,
) -> tuple[Path, Path]:
    b = backlog or Path(profile.persistence.backlog_path)
    r = runs or Path(profile.persistence.runs_log_path)
    return b.resolve(), r.resolve()


def agent_preflight_payload(repo_id: str) -> dict[str, Any]:
    store = get_repo_store()
    store.load()
    stored = store.get(repo_id)
    if stored is None:
        raise ValueError(f"Unknown repository id: {repo_id}")

    warnings: list[str] = []
    errors: list[str] = []

    try:
        resolve_allowed_path(stored.repo_root, must_exist=True, is_dir=True)
        prof_path = resolve_allowed_path(stored.profile_path, must_exist=True, is_dir=False)
    except HTTPException as e:
        errors.append(str(e.detail))
        return {"ok": False, "errors": errors, "warnings": warnings, "bedrock_configured": False}

    try:
        prof = RepoProfile.load(prof_path)
    except Exception as e:  # noqa: BLE001
        errors.append(f"Invalid profile YAML: {e}")
        return {"ok": False, "errors": errors, "warnings": warnings, "bedrock_configured": False}

    region = (prof.bedrock.region or "").strip() or os.environ.get("AWS_REGION", "")
    bedrock_ok = bool(region)
    if (prof.agents.discovery_llm_enabled or prof.agents.governance_llm_enabled) and not bedrock_ok:
        warnings.append("LLM steps may be skipped until `bedrock.region` or `AWS_REGION` is set.")

    backlog_path, _runs_path = _resolve_paths(
        prof,
        optional_allowed_path(stored.backlog_path),
        optional_allowed_path(stored.runs_log_path),
    )
    try:
        if workspace_root() is not None:
            resolve_allowed_path(str(backlog_path), must_exist=False)
    except HTTPException as e:
        errors.append(str(e.detail))

    if not errors and not backlog_path.parent.is_dir():
        warnings.append(f"Backlog parent directory does not exist yet: {backlog_path.parent}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "bedrock_configured": bedrock_ok,
        "profile_name": prof.name,
        "tasks_per_invocation": prof.policies.tasks_per_invocation,
    }

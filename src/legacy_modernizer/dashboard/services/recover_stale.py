"""Re-queue stale in_progress tasks for a dashboard repo (HTTP replacement for CLI)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.recovery import recover_stale_from_store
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


def recover_stale_for_repo(repo_id: str, older_than_minutes: int) -> dict[str, Any]:
    store = get_repo_store()
    store.load()
    stored = store.get(repo_id)
    if stored is None:
        raise ValueError(f"Unknown repository id: {repo_id}")
    resolve_allowed_path(stored.repo_root, must_exist=True, is_dir=True)
    prof_path = resolve_allowed_path(stored.profile_path, must_exist=True, is_dir=False)
    prof = RepoProfile.load(prof_path)
    backlog_path, runs_path = _resolve_paths(
        prof,
        optional_allowed_path(stored.backlog_path),
        optional_allowed_path(stored.runs_log_path),
    )
    if workspace_root() is not None:
        resolve_allowed_path(str(backlog_path), must_exist=False)
    js = JsonBacklogStore(backlog_path, runs_path)
    n = recover_stale_from_store(js, older_than_minutes)
    return {"recovered_tasks": n, "backlog": str(backlog_path)}

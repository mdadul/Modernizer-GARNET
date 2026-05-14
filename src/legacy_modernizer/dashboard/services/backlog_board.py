"""Load backlog tasks and Kanban-style grouping for the dashboard UI."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Literal

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.dashboard.models import StoredRepo
from legacy_modernizer.dashboard.store import get_repo_store
from legacy_modernizer.http_paths import optional_allowed_path, resolve_allowed_path, workspace_root
from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)

KanbanColumn = Literal["todo", "doing", "review", "done", "attention"]


def _resolve_paths(
    profile: RepoProfile,
    backlog: Path | None,
    runs: Path | None,
) -> tuple[Path, Path]:
    b = backlog or Path(profile.persistence.backlog_path)
    r = runs or Path(profile.persistence.runs_log_path)
    return b.resolve(), r.resolve()


def kanban_column(task: BacklogTask) -> KanbanColumn:
    """Map persisted worker status to UI columns (PR open ≈ review)."""
    if task.status == "done":
        return "done"
    if task.status in ("blocked", "error"):
        return "attention"
    if task.status == "queued":
        return "todo"
    if task.status == "in_progress":
        return "review" if task.pr_url else "doing"
    return "todo"


def _task_payload(task: BacklogTask) -> dict[str, Any]:
    first = task.findings[0] if task.findings else None
    headline = (
        f"{first.file_path}:{first.line} · {task.pattern_id}"
        if first
        else (task.pattern_id or task.task_id[:12])
    )
    return {
        "task_id": task.task_id,
        "status": task.status,
        "kanban_column": kanban_column(task),
        "pattern_id": task.pattern_id,
        "priority": task.priority,
        "findings_count": len(task.findings),
        "pr_url": task.pr_url,
        "branch_name": task.branch_name,
        "last_error": task.last_error,
        "headline": headline,
        "meta": task.meta,
    }


def _task_detail_payload(task: BacklogTask) -> dict[str, Any]:
    row = _task_payload(task)
    row["findings"] = [f.model_dump(mode="json") for f in task.findings]
    row["content_hash"] = task.content_hash
    return row


def _dashboard_backlog_paths(repo_id: str) -> tuple[StoredRepo, Path, Path, RepoProfile]:
    store = get_repo_store()
    store.load()
    stored = store.get(repo_id)
    if stored is None:
        raise ValueError("Repository not found")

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
        resolve_allowed_path(str(runs_path), must_exist=False)
    return stored, backlog_path, runs_path, prof


def _read_worker_runs_for_task(runs_path: Path, task_id: str) -> list[dict[str, Any]]:
    """Return worker run JSONL rows for this task_id in file order (oldest first)."""
    if not runs_path.is_file():
        return []
    matches: list[dict[str, Any]] = []
    try:
        with runs_path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    logger.warning("Skipping invalid JSON line in %s", runs_path)
                    continue
                if rec.get("task_id") == task_id:
                    matches.append(rec)
    except OSError as exc:
        logger.warning("Could not read runs log %s: %s", runs_path, exc)
        return []
    return matches


def load_backlog_board(repo_id: str) -> dict[str, Any]:
    """Return backlog tasks + paths for the Kanban UI (read-only)."""
    _, backlog_path, runs_path, _ = _dashboard_backlog_paths(repo_id)

    if not backlog_path.is_file():
        return {
            "tasks": [],
            "updated_at": "",
            "backlog_path": str(backlog_path),
            "runs_log_path": str(runs_path),
            "hint": "No backlog file yet — run Live analysis (discovery) to populate tasks.",
        }

    env = JsonBacklogStore(backlog_path, runs_path).load()
    tasks = [_task_payload(t) for t in env.tasks]
    return {
        "tasks": tasks,
        "updated_at": env.updated_at,
        "backlog_path": str(backlog_path),
        "runs_log_path": str(runs_path),
        "hint": "",
    }


def load_task_detail(repo_id: str, task_id: str) -> dict[str, Any]:
    """Return one backlog task with findings plus worker run history from runs.jsonl."""
    _, backlog_path, runs_path, _ = _dashboard_backlog_paths(repo_id)
    if not backlog_path.is_file():
        raise FileNotFoundError(str(backlog_path))

    env = JsonBacklogStore(backlog_path, runs_path).load()
    task = next((t for t in env.tasks if t.task_id == task_id), None)
    if task is None:
        raise KeyError(task_id)

    return {
        "task": _task_detail_payload(task),
        "worker_runs": _read_worker_runs_for_task(runs_path, task_id),
        "runs_log_path": str(runs_path),
    }

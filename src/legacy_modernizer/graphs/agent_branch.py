"""Agent branch naming from profile template + task metadata."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.integrations.github_client import git_branch_exists
from legacy_modernizer.profile import RepoProfile


def _slug(s: str, max_len: int = 40) -> str:
    x = re.sub(r"[^a-zA-Z0-9._-]+", "-", s.strip()).strip("-").lower()
    return (x[:max_len] or "pattern").rstrip("-.") or "pattern"


def _iso_week() -> str:
    return datetime.now(UTC).strftime("%G-W%V")


def _date_compact() -> str:
    return datetime.now(UTC).strftime("%Y%m%d")


def format_agent_branch(profile: RepoProfile, task: BacklogTask, repo_root: Path) -> str:
    """Return a unique local branch name (<= ~200 chars) for this task."""
    prefix = profile.github.branch_prefix.strip() or "agent/modernize"
    task_short = task.task_id[:10]
    pattern_slug = _slug(task.pattern_id or "pat")
    tpl = (profile.github.branch_name_template or "").strip()
    if tpl:
        name = tpl.format(
            prefix=prefix,
            task_short=task_short,
            pattern_slug=pattern_slug,
            iso_week=_iso_week(),
            date=_date_compact(),
        )
    else:
        name = f"{prefix}-{task_short}"
    name = re.sub(r"[/\\]+", "-", name).strip("-")
    if not name:
        name = f"{prefix}-{task_short}"
    if len(name) > 200:
        name = name[:200].rstrip("-.")

    base = name
    n = 0
    while git_branch_exists(repo_root, name):
        n += 1
        suffix = f"-{n}"
        name = (base[: 200 - len(suffix)] + suffix).rstrip("-")
        if n > 50:
            name = f"{base[:160]}-{task_short[:8]}"
            break
    return name

"""Periodic discover+worker for repos with ``agent_autonomous_enabled``."""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from legacy_modernizer.dashboard.services import agent_jobs
from legacy_modernizer.dashboard.services.agent_jobs import _resolve_paths
from legacy_modernizer.dashboard.services.orchestration import decide_autonomous_job
from legacy_modernizer.dashboard.store import get_repo_store
from legacy_modernizer.http_paths import optional_allowed_path, resolve_allowed_path, workspace_root
from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)

_POLL_SEC = 45.0
"""Seconds between scheduler ticks (load catalog, maybe start jobs)."""

AUTONOMOUS_FAIL_COOLDOWN_SEC = 900.0
"""After a failed agent job, wait this long before autonomous starts another run_cycle."""

_scheduler_thread: threading.Thread | None = None


def _parse_iso(s: str | None) -> datetime | None:
    if not s or not str(s).strip():
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=UTC)
        return d.astimezone(UTC)
    except ValueError:
        return None


def scheduler_status_for_health() -> dict[str, Any]:
    """Lightweight snapshot for ``GET /api/health`` (no side effects beyond store load)."""
    store = get_repo_store()
    store.load()
    autonomous = [r for r in store.list() if r.agent_autonomous_enabled]
    busy = sum(1 for r in autonomous if agent_jobs.is_repo_agent_busy(r.id))
    return {
        "autonomous_scheduler_poll_seconds": _POLL_SEC,
        "autonomous_repos_enabled": len(autonomous),
        "autonomous_repos_busy": busy,
    }


def _tick() -> None:
    store = get_repo_store()
    store.load()
    now = datetime.now(tz=UTC)
    for repo in store.list():
        if not repo.agent_autonomous_enabled:
            continue
        if agent_jobs.is_repo_agent_busy(repo.id):
            logger.info(
                "autonomous_tick_skip repo_id=%s repo_name=%s reason=job_busy",
                repo.id,
                repo.name,
            )
            continue
        fail_at = _parse_iso(repo.agent_last_failed_at)
        if fail_at is not None:
            since_fail = (now - fail_at).total_seconds()
            if since_fail < AUTONOMOUS_FAIL_COOLDOWN_SEC:
                remaining = AUTONOMOUS_FAIL_COOLDOWN_SEC - since_fail
                logger.info(
                    "autonomous_tick_skip repo_id=%s repo_name=%s reason=cooldown_after_failure "
                    "remaining_seconds=%.0f",
                    repo.id,
                    repo.name,
                    remaining,
                )
                continue
        interval = max(60, int(repo.agent_interval_seconds or 3600))
        last = _parse_iso(repo.agent_last_cycle_at) or _parse_iso(repo.created_at)
        if last is not None:
            elapsed = (now - last).total_seconds()
            if elapsed < interval:
                remaining = interval - elapsed
                logger.info(
                    "autonomous_tick_skip repo_id=%s repo_name=%s reason=interval "
                    "elapsed_seconds=%.0f interval_seconds=%s remaining_seconds=%.0f",
                    repo.id,
                    repo.name,
                    elapsed,
                    interval,
                    remaining,
                )
                continue
        try:
            _ = resolve_allowed_path(repo.repo_root, must_exist=True, is_dir=True)
            prof_path = resolve_allowed_path(repo.profile_path, must_exist=True, is_dir=False)
            prof = RepoProfile.load(prof_path)
            backlog_path, runs_path = _resolve_paths(
                prof,
                optional_allowed_path(repo.backlog_path),
                optional_allowed_path(repo.runs_log_path),
            )
            if workspace_root() is not None:
                for p in (backlog_path, runs_path):
                    resolve_allowed_path(str(p), must_exist=False)
        except HTTPException as e:
            logger.warning(
                "autonomous_tick_skip repo_id=%s repo_name=%s reason=path_error detail=%s",
                repo.id,
                repo.name,
                e.detail,
            )
            continue
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "autonomous_tick_skip repo_id=%s repo_name=%s reason=profile_error detail=%s",
                repo.id,
                repo.name,
                e,
            )
            continue

        decided = decide_autonomous_job(repo, prof, backlog_path, runs_path)
        if decided is None:
            logger.info(
                "autonomous_tick_skip repo_id=%s repo_name=%s reason=quota_or_no_job",
                repo.id,
                repo.name,
            )
            continue

        try:
            agent_jobs.start_agent_job(repo.id, decided)
            logger.info(
                "autonomous_scheduler_started_job repo_id=%s repo_name=%s kind=%s skip_discover=%s",
                repo.id,
                repo.name,
                decided.kind,
                decided.skip_discover,
            )
        except (RuntimeError, ValueError) as e:
            logger.warning(
                "autonomous_tick_skip repo_id=%s repo_name=%s reason=start_failed detail=%s",
                repo.id,
                repo.name,
                e,
            )


def _loop() -> None:
    while True:
        try:
            _tick()
        except Exception:  # noqa: BLE001
            logger.exception("autonomous_scheduler_tick_failed")
        time.sleep(_POLL_SEC)


def start_autonomous_scheduler() -> None:
    global _scheduler_thread
    if _scheduler_thread is not None and _scheduler_thread.is_alive():
        return
    t = threading.Thread(target=_loop, name="modernizer-autonomous", daemon=True)
    _scheduler_thread = t
    t.start()
    logger.info("Autonomous agent scheduler started (poll every %ss)", _POLL_SEC)

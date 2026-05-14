"""Periodic discover+worker for repos with ``agent_autonomous_enabled``."""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime

from legacy_modernizer.dashboard.models import AgentJobStartBody
from legacy_modernizer.dashboard.services import agent_jobs
from legacy_modernizer.dashboard.store import get_repo_store

logger = logging.getLogger(__name__)

_POLL_SEC = 45.0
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


def _tick() -> None:
    store = get_repo_store()
    store.load()
    now = datetime.now(tz=UTC)
    for repo in store.list():
        if not repo.agent_autonomous_enabled:
            continue
        if agent_jobs.is_repo_agent_busy(repo.id):
            continue
        interval = max(60, int(repo.agent_interval_seconds or 3600))
        last = _parse_iso(repo.agent_last_cycle_at) or _parse_iso(repo.created_at)
        if last is not None:
            elapsed = (now - last).total_seconds()
            if elapsed < interval:
                continue
        try:
            agent_jobs.start_agent_job(
                repo.id,
                AgentJobStartBody(
                    kind="run_cycle",
                    dry_run=False,
                    skip_governance=False,
                    skip_discover=False,
                ),
            )
            logger.info("Autonomous scheduler started run_cycle for repo id=%s", repo.id)
        except (RuntimeError, ValueError) as e:
            logger.warning("Autonomous tick skipped for %s: %s", repo.id, e)


def _loop() -> None:
    while True:
        try:
            _tick()
        except Exception:  # noqa: BLE001
            logger.exception("autonomous scheduler tick failed")
        time.sleep(_POLL_SEC)


def start_autonomous_scheduler() -> None:
    global _scheduler_thread
    if _scheduler_thread is not None and _scheduler_thread.is_alive():
        return
    t = threading.Thread(target=_loop, name="modernizer-autonomous", daemon=True)
    _scheduler_thread = t
    t.start()
    logger.info("Autonomous agent scheduler started (poll every %ss)", _POLL_SEC)

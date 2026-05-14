"""Backlog recovery for crashed workers and stale task claims."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import BacklogEnvelope, WorkerRunRecord

logger = logging.getLogger(__name__)


def fail_stuck_in_progress_tasks(
    store: JsonBacklogStore,
    *,
    run_id: str,
    error_message: str,
) -> list[str]:
    """Mark in_progress tasks as error; append run records. Returns affected task_ids."""
    env = store.load()
    stuck = [t for t in env.tasks if t.status == "in_progress"]
    if not stuck:
        return []
    started = datetime.now(UTC).isoformat()
    msg = error_message[:2000]
    for t in stuck:
        t.status = "error"
        t.last_error = msg
    store.save(env)
    for t in stuck:
        store.append_run(
            WorkerRunRecord(
                run_id=run_id,
                task_id=t.task_id,
                started_at=started,
                outcome="error",
                pr_url=None,
                failure_stage="worker_graph",
                detail=msg,
            )
        )
    logger.warning("Marked %s in_progress task(s) as error after worker failure", len(stuck))
    return [t.task_id for t in stuck]


def recover_stale_in_progress_tasks(
    envelope: BacklogEnvelope,
    *,
    max_age_minutes: int,
) -> tuple[BacklogEnvelope, int]:
    """Re-queue `in_progress` tasks whose claim is older than max_age_minutes (or missing claim)."""
    cutoff = datetime.now(UTC) - timedelta(minutes=max(1, max_age_minutes))
    n = 0
    now = datetime.now(UTC).isoformat()
    for t in envelope.tasks:
        if t.status != "in_progress":
            continue
        raw = (t.meta or {}).get("claimed_at")
        stale = True
        if raw and isinstance(raw, str):
            try:
                ts = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=UTC)
                stale = ts < cutoff
            except ValueError:
                stale = True
        if stale:
            t.status = "queued"
            meta = dict(t.meta or {})
            meta.pop("claimed_at", None)
            meta["recovered_at"] = now
            t.meta = meta
            t.last_error = None
            n += 1
    return envelope, n


def recover_stale_from_store(store: JsonBacklogStore, max_age_minutes: int) -> int:
    env = store.load()
    env2, n = recover_stale_in_progress_tasks(env, max_age_minutes=max_age_minutes)
    if n:
        store.save(env2)
    return n

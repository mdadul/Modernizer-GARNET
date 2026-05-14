"""Backlog recovery helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import BacklogEnvelope, BacklogTask
from legacy_modernizer.backlog.recovery import (
    fail_stuck_in_progress_tasks,
    recover_stale_in_progress_tasks,
)


def test_fail_stuck_marks_in_progress_as_error(tmp_path: Path) -> None:
    p = tmp_path / "b.json"
    t = BacklogTask(task_id="a", status="in_progress", pattern_id="p")
    env = BacklogEnvelope(tasks=[t])
    store = JsonBacklogStore(p, tmp_path / "runs.jsonl")
    store.save(env)
    ids = fail_stuck_in_progress_tasks(store, run_id="r1", error_message="boom")
    assert ids == ["a"]
    env2 = store.load()
    assert env2.tasks[0].status == "error"
    assert "boom" in (env2.tasks[0].last_error or "")


def test_recover_stale_requeues_old_claim(tmp_path: Path) -> None:
    old = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    t = BacklogTask(
        task_id="x",
        status="in_progress",
        pattern_id="p",
        meta={"claimed_at": old},
    )
    env, n = recover_stale_in_progress_tasks(BacklogEnvelope(tasks=[t]), max_age_minutes=60)
    assert n == 1
    assert env.tasks[0].status == "queued"
    assert "claimed_at" not in (env.tasks[0].meta or {})


def test_recover_stale_keeps_recent_claim() -> None:
    recent = datetime.now(UTC).isoformat()
    t = BacklogTask(
        task_id="x",
        status="in_progress",
        pattern_id="p",
        meta={"claimed_at": recent},
    )
    env, n = recover_stale_in_progress_tasks(BacklogEnvelope(tasks=[t]), max_age_minutes=120)
    assert n == 0
    assert env.tasks[0].status == "in_progress"

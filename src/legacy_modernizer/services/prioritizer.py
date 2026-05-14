"""Convert findings to backlog tasks with dedupe keys."""

from __future__ import annotations

import hashlib

from legacy_modernizer.backlog.models import BacklogTask, Finding
from legacy_modernizer.profile import RepoProfile


def findings_to_tasks(
    findings: list[Finding],
    profile: RepoProfile,
    *,
    collection_month: str | None = None,
    collection_week: str | None = None,
    max_new_tasks: int | None = None,
) -> list[BacklogTask]:
    """One task per finding (MVP); optional caps and intake metadata (month and/or ISO week)."""
    pmap = {p.id: p.priority for p in profile.patterns}
    tasks: list[BacklogTask] = []
    for f in findings:
        payload = f"{f.file_path}|{f.line}|{f.pattern_id}|{f.snippet_hash}"
        content_hash = hashlib.sha256(payload.encode()).hexdigest()[:32]
        pattern_priority = pmap.get(f.pattern_id, 100)
        meta: dict = {}
        if collection_month:
            meta["collection_month"] = collection_month
        if collection_week:
            meta["target_week"] = collection_week
        tasks.append(
            BacklogTask(
                task_id=f.id,
                status="queued",
                priority=pattern_priority,
                pattern_id=f.pattern_id,
                findings=[f],
                content_hash=content_hash,
                meta=meta,
            )
        )
    tasks.sort(key=lambda t: (t.priority, t.task_id))
    if max_new_tasks is not None and max_new_tasks > 0:
        tasks = tasks[:max_new_tasks]
    return tasks

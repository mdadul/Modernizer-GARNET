"""JSON backlog persistence with optimistic version stamp."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from legacy_modernizer.backlog.models import BacklogEnvelope, BacklogTask, WorkerRunRecord

logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class JsonBacklogStore:
    """Read/write backlog.json and append worker_runs.jsonl."""

    def __init__(self, backlog_path: Path, runs_path: Path | None = None) -> None:
        self.backlog_path = backlog_path
        self.runs_path = runs_path

    def load(self) -> BacklogEnvelope:
        if not self.backlog_path.exists():
            return BacklogEnvelope()
        data = json.loads(self.backlog_path.read_text(encoding="utf-8"))
        return BacklogEnvelope.model_validate(data)

    def save(self, envelope: BacklogEnvelope) -> None:
        self.backlog_path.parent.mkdir(parents=True, exist_ok=True)
        envelope.updated_at = _utc_now()
        tmp = self.backlog_path.with_suffix(self.backlog_path.suffix + ".tmp")
        tmp.write_text(
            envelope.model_dump_json(indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.backlog_path)

    def append_run(self, record: WorkerRunRecord) -> None:
        if self.runs_path is None:
            return
        self.runs_path.parent.mkdir(parents=True, exist_ok=True)
        line = record.model_dump_json() + "\n"
        with self.runs_path.open("a", encoding="utf-8") as f:
            f.write(line)

    def merge_tasks(
        self,
        incoming: list[BacklogTask],
        merge_key: Callable[[BacklogTask], str],
    ) -> BacklogEnvelope:
        """Merge incoming tasks by stable key; preserve in_progress/done/blocked."""
        current = self.load()
        by_key: dict[str, BacklogTask] = {}
        for t in current.tasks:
            by_key[merge_key(t)] = t
        for t in incoming:
            k = merge_key(t)
            if k in by_key:
                existing = by_key[k]
                if existing.status in ("in_progress", "done", "blocked"):
                    continue
                by_key[k] = t
            else:
                by_key[k] = t
        return BacklogEnvelope(tasks=list(by_key.values()))


def stable_task_key(task: BacklogTask) -> str:
    return task.task_id

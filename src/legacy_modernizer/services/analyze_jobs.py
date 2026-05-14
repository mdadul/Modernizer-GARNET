"""Background discovery jobs (threaded runner + event buffer for SSE replay)."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Literal

from legacy_modernizer.services.repo_analysis import iter_repo_analysis_events
from legacy_modernizer.services.store import get_repo_store

JobStatus = Literal["queued", "running", "completed", "failed"]

_MAX_BUFFER = 1200
_MAX_JOBS = 64
_MAX_CONCURRENT_RUNNING = 6

_job_slot = threading.Semaphore(_MAX_CONCURRENT_RUNNING)


@dataclass
class AnalyzeJob:
    """Single-node in-memory job (buffer is replayed to late SSE subscribers)."""

    id: str
    repo_id: str
    dry_run: bool
    created_at: float = field(default_factory=lambda: time.time())
    status: JobStatus = "queued"
    error: str | None = None
    summary: dict[str, Any] | None = None
    _buffer: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=_MAX_BUFFER))
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _thread: threading.Thread | None = None

    def append_event(self, payload: dict[str, Any]) -> None:
        with self._lock:
            self._buffer.append(payload)

    def snapshot_events(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._buffer)

    def event_count(self) -> int:
        with self._lock:
            return len(self._buffer)

    def read_events_after(self, start_index: int) -> tuple[list[dict[str, Any]], int, JobStatus]:
        """Return new events since start_index, new length, and current status."""
        with self._lock:
            buf = list(self._buffer)
            st: JobStatus = self.status
        n = len(buf)
        return buf[start_index:n], n, st


_jobs: dict[str, AnalyzeJob] = {}
_registry_lock = threading.Lock()


def _prune_jobs_unlocked() -> None:
    while len(_jobs) > _MAX_JOBS:
        finished = [
            (j.created_at, jid)
            for jid, j in _jobs.items()
            if j.status in ("completed", "failed")
        ]
        if not finished:
            break
        _, victim = min(finished)
        del _jobs[victim]


def get_analyze_job(job_id: str) -> AnalyzeJob | None:
    with _registry_lock:
        return _jobs.get(job_id)


def list_all_analyze_jobs() -> list[AnalyzeJob]:
    with _registry_lock:
        return list(_jobs.values())


def start_analyze_job(repo_id: str, dry_run: bool) -> AnalyzeJob:
    if not _job_slot.acquire(blocking=False):
        msg = "Too many analyses running; retry shortly."
        raise RuntimeError(msg)
    store = get_repo_store()
    store.load()
    if store.get(repo_id) is None:
        _job_slot.release()
        msg = "Repository not found"
        raise ValueError(msg)

    with _registry_lock:
        _prune_jobs_unlocked()

    job = AnalyzeJob(id=uuid.uuid4().hex, repo_id=repo_id, dry_run=dry_run, status="queued")

    def _run() -> None:
        try:
            job.status = "running"
            try:
                for ev in iter_repo_analysis_events(repo_id, dry_run):
                    job.append_event(ev)
                    if ev.get("type") == "summary" and isinstance(ev.get("data"), dict):
                        job.summary = ev["data"]  # type: ignore[assignment]
                    if ev.get("type") == "error" and isinstance(ev.get("message"), str):
                        job.error = ev["message"]
                snap = job.snapshot_events()
                if not snap or snap[-1].get("type") != "done":
                    job.append_event({"type": "done"})
                job.status = "failed" if job.error else "completed"
            except Exception as e:  # noqa: BLE001
                job.status = "failed"
                job.error = str(e)
                job.append_event({"type": "error", "message": str(e)})
                job.append_event({"type": "done"})
        finally:
            _job_slot.release()

    t = threading.Thread(target=_run, name=f"analyze-{job.id}", daemon=True)
    job._thread = t
    with _registry_lock:
        _jobs[job.id] = job
    t.start()
    return job

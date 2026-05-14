"""Clone jobs: background git clone with SSE progress streaming."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Literal

JobStatus = Literal["queued", "running", "completed", "failed"]

_MAX_BUFFER = 200
_MAX_JOBS = 32

_jobs: dict[str, CloneJob] = {}
_registry_lock = threading.Lock()


@dataclass
class CloneJob:
    id: str
    status: JobStatus = "queued"
    error: str | None = None
    repo: dict[str, Any] | None = None
    setup: dict[str, Any] | None = None
    created_at: float = field(default_factory=time.time)
    _buffer: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=_MAX_BUFFER))
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def append_event(self, payload: dict[str, Any]) -> None:
        with self._lock:
            self._buffer.append(payload)

    def snapshot_events(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._buffer)

    def read_events_after(self, start_index: int) -> tuple[list[dict[str, Any]], int, JobStatus]:
        with self._lock:
            buf = list(self._buffer)
            st = self.status
        n = len(buf)
        return buf[start_index:n], n, st


def get_clone_job(job_id: str) -> CloneJob | None:
    with _registry_lock:
        return _jobs.get(job_id)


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


def start_clone_job(
    *,
    github_url: str,
    display_name: str | None,
    git_ref: str | None,
) -> CloneJob:
    from legacy_modernizer.services.github_setup import provision_repo_from_github_streaming

    job = CloneJob(id=uuid.uuid4().hex)

    def _run() -> None:
        try:
            job.status = "running"
            for event in provision_repo_from_github_streaming(
                github_url=github_url,
                display_name=display_name,
                git_ref=git_ref,
            ):
                job.append_event(event)
                if event.get("type") == "repo_ready":
                    job.repo = event.get("repo")
                    job.setup = event.get("setup")
                elif event.get("type") == "error":
                    job.error = event.get("message", "Unknown error")
            job.status = "failed" if job.error else "completed"
        except Exception as e:  # noqa: BLE001
            job.status = "failed"
            job.error = str(e)
            job.append_event({"type": "error", "message": str(e)})
        finally:
            job.append_event({"type": "done"})

    t = threading.Thread(target=_run, name=f"clone-{job.id}", daemon=True)
    with _registry_lock:
        _prune_jobs_unlocked()
        _jobs[job.id] = job
    t.start()
    return job

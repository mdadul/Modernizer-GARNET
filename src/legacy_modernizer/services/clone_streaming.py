"""Async SSE stream for clone job progress."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from legacy_modernizer.services.clone_jobs import get_clone_job


def _sse(data: dict) -> str:
    return f"data: {json.dumps(data, default=str)}\n\n"


async def stream_clone_job(job_id: str) -> AsyncIterator[str]:
    job = get_clone_job(job_id)
    if job is None:
        yield _sse({"type": "error", "message": "Clone job not found"})
        yield _sse({"type": "done"})
        return

    idx = 0
    while True:
        chunk, n, status = job.read_events_after(idx)
        for ev in chunk:
            yield _sse(ev)
        idx = n
        if chunk and chunk[-1].get("type") == "done":
            return
        if status in ("completed", "failed"):
            snap = job.snapshot_events()
            if snap and snap[-1].get("type") == "done":
                return
            yield _sse({"type": "done"})
            return
        await asyncio.sleep(0.1)

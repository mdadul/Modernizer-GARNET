"""Async Server-Sent Event streams for discovery (inline and background jobs)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from legacy_modernizer.dashboard.services.analyze_jobs import get_analyze_job
from legacy_modernizer.dashboard.services.repo_analysis import (
    iter_repo_analysis_events,
    sse_line,
)


async def stream_inline_analysis(repo_id: str, dry_run: bool) -> AsyncIterator[str]:
    """Inline analysis: same events as background jobs, paced for the browser."""
    for payload in iter_repo_analysis_events(repo_id, dry_run):
        yield sse_line(payload)
        if payload.get("type") == "done":
            break
        await asyncio.sleep(0.05)


async def stream_job_analysis(repo_id: str, job_id: str) -> AsyncIterator[str]:
    """Follow a background job; replay buffered events then tail new ones."""
    job = get_analyze_job(job_id)
    if job is None or job.repo_id != repo_id:
        yield sse_line({"type": "error", "message": "Unknown job or repository mismatch"})
        yield sse_line({"type": "done"})
        return

    idx = 0
    while True:
        chunk, n, status = job.read_events_after(idx)
        for ev in chunk:
            yield sse_line(ev)
        idx = n
        if chunk and chunk[-1].get("type") == "done":
            return
        if status in ("completed", "failed"):
            snap = job.snapshot_events()
            if snap and snap[-1].get("type") == "done":
                return
            yield sse_line({"type": "done"})
            return
        await asyncio.sleep(0.12)

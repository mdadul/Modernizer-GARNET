"""Global jobs endpoints — active snapshot and multiplexed SSE stream."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from legacy_modernizer.services.agent_jobs import list_all_agent_jobs
from legacy_modernizer.services.analyze_jobs import list_all_analyze_jobs

router = APIRouter()

_RECENT_WINDOW_SECS = 90
_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}


def sse_line(data: dict[str, Any]) -> str:
    return f"data: {json.dumps(data, default=str)}\n\n"


@router.get("/jobs/active")
def active_jobs() -> list[dict[str, Any]]:
    cutoff = time.time() - _RECENT_WINDOW_SECS
    result: list[dict[str, Any]] = []
    for j in list_all_agent_jobs():
        if j.status in ("queued", "running") or j.created_at >= cutoff:
            result.append({
                "job_id": j.id,
                "repo_id": j.repo_id,
                "kind": j.kind,
                "status": j.status,
                "created_at": j.created_at,
            })
    for j in list_all_analyze_jobs():
        if j.status in ("queued", "running") or j.created_at >= cutoff:
            result.append({
                "job_id": j.id,
                "repo_id": j.repo_id,
                "kind": "analyze",
                "status": j.status,
                "created_at": j.created_at,
            })
    result.sort(key=lambda x: x["created_at"], reverse=True)
    return result


@router.get("/jobs/stream")
async def jobs_stream() -> StreamingResponse:
    async def gen():
        cursors: dict[str, int] = {}
        last_ping = time.monotonic()

        # Flush immediately so Vite proxy / browser don't stall waiting for first byte
        yield sse_line({"type": "ping"})

        while True:
            cutoff = time.time() - _RECENT_WINDOW_SECS

            for j in list_all_agent_jobs():
                if j.status not in ("queued", "running") and j.created_at < cutoff:
                    continue
                cursor = cursors.get(j.id, 0)
                new_events, new_len, st = j.read_events_after(cursor)
                for ev in new_events:
                    yield sse_line({
                        **ev,
                        "_job_id": j.id,
                        "_repo_id": j.repo_id,
                        "_kind": j.kind,
                        "_status": st,
                    })
                cursors[j.id] = new_len

            for j in list_all_analyze_jobs():
                if j.status not in ("queued", "running") and j.created_at < cutoff:
                    continue
                cursor = cursors.get(j.id, 0)
                new_events, new_len, st = j.read_events_after(cursor)
                for ev in new_events:
                    yield sse_line({
                        **ev,
                        "_job_id": j.id,
                        "_repo_id": j.repo_id,
                        "_kind": "analyze",
                        "_status": st,
                    })
                cursors[j.id] = new_len

            now = time.monotonic()
            if now - last_ping >= 5.0:
                yield sse_line({"type": "ping"})
                last_ping = now

            await asyncio.sleep(0.3)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)

"""Dashboard routes: autonomous agent jobs + preflight."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from legacy_modernizer.dashboard.models import AgentJobStartBody, RecoverStaleBody
from legacy_modernizer.dashboard.services import agent_jobs
from legacy_modernizer.dashboard.services.agent_jobs import get_agent_job, sse_line
from legacy_modernizer.dashboard.services.agent_preflight import agent_preflight_payload
from legacy_modernizer.dashboard.services.recover_stale import recover_stale_for_repo

router = APIRouter()


@router.get("/repos/{repo_id}/agent-preflight")
def get_agent_preflight(repo_id: str) -> dict[str, Any]:
    try:
        return agent_preflight_payload(repo_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/repos/{repo_id}/recover-stale")
def post_recover_stale(repo_id: str, body: RecoverStaleBody) -> dict[str, Any]:
    try:
        return recover_stale_for_repo(repo_id, body.older_than_minutes)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/repos/{repo_id}/agent-jobs")
def start_agent_job(repo_id: str, body: AgentJobStartBody) -> dict[str, Any]:
    try:
        job = agent_jobs.start_agent_job(repo_id, body)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    return {
        "job_id": job.id,
        "poll_url": f"/api/dashboard/repos/{repo_id}/agent-jobs/{job.id}",
        "stream_url": f"/api/dashboard/repos/{repo_id}/agent-jobs/{job.id}/stream",
    }


@router.get("/repos/{repo_id}/agent-jobs/{job_id}")
def get_agent_job_status(repo_id: str, job_id: str) -> dict[str, Any]:
    job = get_agent_job(job_id)
    if job is None or job.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "id": job.id,
        "repo_id": job.repo_id,
        "kind": job.kind,
        "dry_run": job.dry_run,
        "status": job.status,
        "error": job.error,
        "summary": job.summary,
        "event_count": len(job.snapshot_events()),
    }


@router.get("/repos/{repo_id}/agent-jobs/{job_id}/stream")
async def agent_job_stream(repo_id: str, job_id: str) -> StreamingResponse:
    job = get_agent_job(job_id)
    if job is None or job.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Job not found")

    async def gen():
        idx = 0
        import asyncio

        while True:
            chunk, new_len, st = job.read_events_after(idx)
            for ev in chunk:
                yield sse_line(ev)
            idx = new_len
            if st in ("completed", "failed"):
                break
            await asyncio.sleep(0.2)

    return StreamingResponse(gen(), media_type="text/event-stream")

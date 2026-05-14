"""HTTP routes: discovery analysis (SSE + background jobs)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from legacy_modernizer.dashboard.services.analyze_jobs import get_analyze_job, start_analyze_job
from legacy_modernizer.dashboard.services.discovery_streaming import (
    stream_inline_analysis,
    stream_job_analysis,
)

router = APIRouter()


@router.get("/repos/{repo_id}/analyze-stream")
async def analyze_stream(repo_id: str, dry_run: bool = True) -> StreamingResponse:
    gen = stream_inline_analysis(repo_id, dry_run=dry_run)
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/repos/{repo_id}/analyze-jobs")
def start_analyze_job_endpoint(repo_id: str, dry_run: bool = True) -> dict[str, Any]:
    """Start discovery in a daemon thread; follow progress via SSE or GET status."""
    try:
        job = start_analyze_job(repo_id, dry_run=dry_run)
    except ValueError:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Repository not found (id={repo_id}). "
                "It is not in the dashboard store on this API process—try GET "
                f"/api/dashboard/repos/{repo_id} or refresh the repo list and register again."
            ),
        ) from None
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    return {
        "job_id": job.id,
        "repo_id": job.repo_id,
        "status": job.status,
        "stream_url": f"/api/dashboard/repos/{repo_id}/analyze-jobs/{job.id}/stream",
        "poll_url": f"/api/dashboard/repos/{repo_id}/analyze-jobs/{job.id}",
    }


@router.get("/repos/{repo_id}/analyze-jobs/{job_id}")
def get_analyze_job_status(repo_id: str, job_id: str) -> dict[str, Any]:
    job = get_analyze_job(job_id)
    if job is None or job.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job.id,
        "repo_id": job.repo_id,
        "status": job.status,
        "error": job.error,
        "summary": job.summary,
        "event_count": job.event_count(),
        "created_at": job.created_at,
    }


@router.get("/repos/{repo_id}/analyze-jobs/{job_id}/stream")
async def analyze_job_stream(repo_id: str, job_id: str) -> StreamingResponse:
    gen = stream_job_analysis(repo_id, job_id)
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

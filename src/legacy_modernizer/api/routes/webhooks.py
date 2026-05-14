"""GitHub App / webhook receiver (optional): bump repo signal and enqueue PR review sweeps."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from legacy_modernizer.core.config import settings
from legacy_modernizer.schemas.agent import AgentJobStartBody
from legacy_modernizer.schemas.repo import StoredRepoPatch
from legacy_modernizer.services import agent_jobs
from legacy_modernizer.services.store import get_repo_store

logger = logging.getLogger(__name__)

router = APIRouter(tags=["github-webhook"])


def _verify_github_signature(secret: str, payload: bytes, sig_header: str | None) -> bool:
    if not secret or not sig_header or not sig_header.startswith("sha256="):
        return False
    want = sig_header[7:]
    mac = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(mac, want)


@router.post("/webhook")
async def github_webhook(request: Request) -> dict[str, Any]:
    secret = settings.modernizer_github_webhook_secret.strip()
    if not secret:
        raise HTTPException(
            status_code=503,
            detail="MODERNIZER_GITHUB_WEBHOOK_SECRET is not configured on this server.",
        )
    raw = await request.body()
    sig = request.headers.get("X-Hub-Signature-256")
    if not _verify_github_signature(secret, raw, sig):
        raise HTTPException(status_code=401, detail="Invalid or missing webhook signature")

    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail="Invalid JSON") from e

    event = (request.headers.get("X-GitHub-Event") or "").strip()
    repo_full = ""
    if isinstance(payload.get("repository"), dict):
        repo_full = str(payload["repository"].get("full_name") or "").strip()

    store = get_repo_store()
    store.load()
    now = datetime.now(tz=UTC).isoformat()
    matched: list[str] = []
    for r in store.list():
        gh = (r.github_repository or "").strip()
        if gh and repo_full and gh.lower() == repo_full.lower():
            store.update(r.id, StoredRepoPatch(agent_webhook_last_at=now))
            matched.append(r.id)

    if event in ("pull_request_review", "pull_request_review_comment") and matched:
        for rid in matched:
            try:
                agent_jobs.start_agent_job(
                    rid,
                    AgentJobStartBody(kind="pr_review", dry_run=False, skip_governance=True),
                )
            except (RuntimeError, ValueError) as e:
                logger.info("webhook_pr_review_skip repo_id=%s detail=%s", rid, e)

    return {"ok": True, "event": event, "repository": repo_full, "matched_repo_ids": matched}

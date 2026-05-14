"""/health route."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter

from legacy_modernizer.core.paths import workspace_root
from legacy_modernizer.services.autonomous_scheduler import scheduler_status_for_health
from legacy_modernizer.services.store import web_repos_catalog_path

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, Any]:
    base = workspace_root()
    out: dict[str, Any] = {
        "ok": True,
        "workspace_root": str(base) if base else None,
        "workspace_enforced": base is not None,
        "dashboard_catalog": str(web_repos_catalog_path()),
    }
    try:
        out.update(scheduler_status_for_health())
    except Exception:  # noqa: BLE001
        logger.exception("health_scheduler_snapshot_failed")
    return out

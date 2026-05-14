"""Optional Linear integration (stub for MVP)."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def create_issue_stub(title: str, description: str, api_key: str | None) -> dict[str, Any] | None:
    """Return None — Linear not wired in MVP."""
    if api_key:
        logger.info("Linear stub: would create issue %s", title[:80])
    return None

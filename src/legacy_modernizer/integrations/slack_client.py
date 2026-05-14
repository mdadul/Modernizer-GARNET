"""Slack Incoming Webhook notifications (server-friendly, no Slack app required)."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)


def _webhook_url(profile: RepoProfile) -> str | None:
    name = profile.slack.webhook_env_var.strip() or "SLACK_WEBHOOK_URL"
    url = os.environ.get(name, "").strip()
    return url or None


def notify_pr_created(
    profile: RepoProfile,
    *,
    pr_url: str | None = None,
    branch_compare_url: str | None = None,
    task: BacklogTask,
    title: str,
    validation_ok: bool,
    max_attempts: int = 3,
) -> bool:
    """Post PR or compare-branch link to Slack. Returns True if a webhook request was sent."""
    slack = profile.slack
    if not slack.enabled or not slack.notify_on_pr:
        return False
    url = _webhook_url(profile)
    if not url:
        logger.warning(
            "Slack notify_on_pr is enabled but %s is empty",
            slack.webhook_env_var,
        )
        return False

    if not pr_url and not branch_compare_url:
        return False

    val = "passed" if validation_ok else "failed (open for review)"
    if pr_url:
        text = f"Legacy modernizer opened a PR ({val}): {title}"
        header = "New modernization PR"
        link_md = f"*<{pr_url}|Pull request>*"
    else:
        text = f"Legacy modernizer pushed a branch for human PR ({val}): {title}"
        header = "Branch ready — open PR in GitHub"
        link_md = f"*<{branch_compare_url}|Compare & open pull request>*"

    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": header, "emoji": True},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"{link_md}\n"
                    f"Pattern `{task.pattern_id}` · task `{task.task_id[:12]}…`"
                ),
            },
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Validation: *{val}*",
                }
            ],
        },
    ]
    payload = {
        "username": slack.bot_username or "legacy-modernizer",
        "text": text,
        "blocks": blocks,
    }

    last: Exception | None = None
    for attempt in range(max_attempts):
        try:
            r = httpx.post(url, json=payload, timeout=30.0)
            r.raise_for_status()
            logger.info("Slack webhook posted")
            return True
        except httpx.HTTPError as e:
            last = e
            logger.warning("Slack webhook attempt %s failed: %s", attempt + 1, e)
    if last:
        logger.error("Slack webhook failed after retries: %s", last)
    return False

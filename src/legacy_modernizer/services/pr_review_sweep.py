"""Sweep a GitHub PR for review comments: summarize, optional short LLM replies (no code push)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.graphs.llm_utils import bedrock_config, invoke_llm_text
from legacy_modernizer.integrations.gh_cli import (
    gh_available,
    gh_create_review_comment_reply,
    gh_list_pull_request_review_comments,
)
from legacy_modernizer.integrations.github_client import (
    GitHubClient,
    parse_github_repository,
    parse_pr_number_from_url,
    resolve_token,
)
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.repo_agent_context import format_repo_operator_context_section

logger = logging.getLogger(__name__)


def _latest_pr_number_from_backlog(backlog_path: Path, runs_path: Path) -> int | None:
    try:
        env = JsonBacklogStore(backlog_path, runs_path).load()
    except Exception:
        return None
    best: int | None = None
    for t in env.tasks:
        n = parse_pr_number_from_url(getattr(t, "pr_url", None))
        if n is not None:
            best = max(best or 0, n)
    return best


def _use_gh_for_github(profile: RepoProfile) -> bool:
    """Return True if ``gh`` CLI should handle API calls for this run.

    Mirrors the auto-detection in worker._resolve_github_push_mode:
    prefer gh CLI when use_gh_cli=True and gh is on PATH, or auto-upgrade when
    no token is available but gh is present.
    """
    gh_on_path = gh_available()
    if profile.github.use_gh_cli:
        return gh_on_path
    # Auto-upgrade: no token but gh is available
    token = resolve_token()
    return (not token) and gh_on_path


def iter_pr_review_events(
    repo_root: Path,
    profile: RepoProfile,
    backlog_path: Path,
    runs_path: Path,
    *,
    pr_number: int | None,
    dry_run: bool,
) -> Iterator[dict[str, Any]]:
    owner, repo = parse_github_repository(profile)
    num = pr_number or _latest_pr_number_from_backlog(backlog_path, runs_path)
    if num is None:
        yield {
            "type": "error",
            "message": "No PR number provided and no pr_url found on backlog tasks.",
        }
        yield {"type": "done"}
        return

    via_gh = _use_gh_for_github(profile)
    token = resolve_token()

    if not dry_run and not via_gh and not token:
        yield {
            "type": "error",
            "message": (
                "GitHub auth missing: set `github.use_gh_cli: true` in the profile and run "
                "`gh auth login`, or set GH_TOKEN / GITHUB_TOKEN."
            ),
        }
        yield {"type": "done"}
        return

    yield {
        "type": "thought",
        "agent": "PRReview",
        "message": (
            f"Loading inline review comments for {owner}/{repo}#{num} "
            f"({'gh api' if via_gh else 'HTTPS token'})…"
        ),
    }

    comments: list[dict[str, Any]] = []
    if via_gh:
        try:
            comments = gh_list_pull_request_review_comments(repo_root, owner, repo, num)
        except Exception as e:  # noqa: BLE001
            logger.exception("gh list review comments failed")
            yield {"type": "error", "message": str(e)}
            yield {"type": "done"}
            return
    elif dry_run and token:
        try:
            with GitHubClient(token, owner, repo) as gh:
                comments = gh.list_pull_request_review_comments(num)
        except Exception as e:  # noqa: BLE001
            logger.warning("list review comments (dry run) failed: %s", e)
    elif not dry_run and token:
        with GitHubClient(token, owner, repo) as gh:
            try:
                comments = gh.list_pull_request_review_comments(num)
            except Exception as e:  # noqa: BLE001
                logger.exception("list review comments failed")
                yield {"type": "error", "message": str(e)}
                yield {"type": "done"}
                return

    yield {
        "type": "thought",
        "agent": "PRReview",
        "message": f"Found {len(comments)} inline review comment(s).",
    }

    if dry_run:
        yield {
            "type": "thought",
            "agent": "PRReview",
            "message": "Dry run: no replies posted.",
        }
        yield {
            "type": "summary",
            "message": "PR review sweep (dry run).",
            "data": {"pr_number": num, "comments_seen": len(comments), "replies_posted": 0},
        }
        yield {"type": "done"}
        return

    region, _model = bedrock_config(profile)
    op_ctx = format_repo_operator_context_section(profile, repo_root, dry_run=dry_run)

    replied = 0
    for c in comments[:20]:
        cid = int(c.get("id") or 0)
        body = str(c.get("body") or "").strip()
        if not cid or not body:
            continue
        if c.get("in_reply_to"):
            continue
        reply_text = (
            "_Automated acknowledgment:_ thanks for the review — we will triage this in the "
            "next modernization pass."
        )
        if region and len(body) < 8000:
            try:
                user = (
                    f"{op_ctx}\n\nReview comment on PR #{num}:\n{body}\n\n"
                    "Write a short professional public reply (2–4 sentences). "
                    "If it is purely informational, acknowledge. If it requests a code change, "
                    "say the team will address it and offer to clarify. No markdown fences."
                )
                reply_text = invoke_llm_text(
                    profile,
                    user,
                    system_prompt=(
                        "You draft GitHub PR review replies for a legacy modernization bot. "
                        "Be concise, polite, and accurate. Never promise merge timelines, "
                        "SLAs, or specific release dates. Do not disclose secrets, tokens, or "
                        "internal-only URLs. If the comment requests a change you cannot verify "
                        "from the text alone, acknowledge and offer follow-up without claiming "
                        "the change is already done."
                    ),
                ).strip() or reply_text
            except Exception as exc:  # noqa: BLE001
                logger.warning("LLM reply skipped: %s", exc)

        try:
            if via_gh:
                gh_create_review_comment_reply(
                    repo_root,
                    owner,
                    repo,
                    cid,
                    reply_text[:65500],
                )
            else:
                with GitHubClient(token, owner, repo) as gh2:
                    gh2.create_review_comment_reply(cid, reply_text[:65500])
            replied += 1
            yield {
                "type": "thought",
                "agent": "PRReview",
                "message": f"Replied to review comment {cid}.",
            }
        except Exception as e:  # noqa: BLE001
            logger.warning("reply failed for comment %s: %s", cid, e)
            yield {"type": "thought", "agent": "PRReview", "message": f"Skip comment {cid}: {e}"}

    yield {
        "type": "summary",
        "message": f"PR review sweep finished for #{num}.",
        "data": {"pr_number": num, "comments_seen": len(comments), "replies_posted": replied},
    }
    yield {"type": "done"}

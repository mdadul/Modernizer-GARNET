"""GitHub REST + local git helpers for branch/PR."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)


def parse_github_repository(profile: RepoProfile | None = None) -> tuple[str, str]:
    raw = ""
    if profile is not None and profile.github.repository.strip():
        raw = profile.github.repository.strip()
    if not raw:
        raw = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" not in raw:
        raise ValueError(
            "GitHub owner/repo is required: set profile.github.repository to 'org/repo' "
            "or export GITHUB_REPOSITORY (typical on a server agent or in CI)."
        )
    owner, repo = raw.split("/", 1)
    return owner, repo


def resolve_token() -> str:
    return os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""


def parse_pr_number_from_url(url: str | None) -> int | None:
    if not url or not str(url).strip():
        return None
    m = re.search(r"/pull/(\d+)", str(url))
    if m:
        return int(m.group(1))
    return None


class GitHubClient:
    def __init__(self, token: str, owner: str, repo: str) -> None:
        self.token = token
        self.owner = owner
        self.repo = repo
        self._http = httpx.Client(
            base_url="https://api.github.com",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=60.0,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> GitHubClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def open_pull(
        self,
        head: str,
        base: str,
        title: str,
        body: str,
        draft: bool = False,
        labels: list[str] | None = None,
    ) -> tuple[str, int]:
        data: dict | None = None
        last_err: Exception | None = None
        for attempt in range(4):
            r = self._http.post(
                f"/repos/{self.owner}/{self.repo}/pulls",
                json={
                    "title": title,
                    "head": head,
                    "base": base,
                    "body": body,
                    "draft": draft,
                },
            )
            if r.status_code in (429, 503, 502) and attempt < 3:
                time.sleep(min(2**attempt, 20))
                continue
            try:
                r.raise_for_status()
                data = r.json()
                break
            except httpx.HTTPError as e:
                last_err = e
                code = r.status_code
                if code in (429, 503, 502) and attempt < 3:
                    time.sleep(min(2**attempt, 20))
                    continue
                raise
        if data is None:
            raise RuntimeError("GitHub PR create failed") from last_err
        pr_url = str(data["html_url"])
        number = int(data["number"])
        if labels:
            self._add_labels(number, labels)
        return pr_url, number

    def request_pr_reviewers(self, pr_number: int, reviewers: list[str]) -> None:
        """Request reviewers on an open PR (GitHub logins). Ignores empty list."""
        if not reviewers:
            return
        try:
            r = self._http.post(
                f"/repos/{self.owner}/{self.repo}/pulls/{pr_number}/requested_reviewers",
                json={"reviewers": reviewers},
            )
            r.raise_for_status()
        except httpx.HTTPError as e:
            logger.warning("Could not request reviewers on PR #%s: %s", pr_number, e)

    def _add_labels(self, pr_number: int, labels: list[str]) -> None:
        for label in labels:
            try:
                lr = self._http.post(
                    f"/repos/{self.owner}/{self.repo}/issues/{pr_number}/labels",
                    json={"labels": [label]},
                )
                lr.raise_for_status()
            except httpx.HTTPError as e:
                logger.warning("Could not add label %s: %s", label, e)

    def list_pull_request_review_comments(self, pull_number: int) -> list[dict[str, Any]]:
        """Inline review comments on the PR diff (paginated first page up to 100)."""
        r = self._http.get(
            f"/repos/{self.owner}/{self.repo}/pulls/{pull_number}/comments",
            params={"per_page": 100},
        )
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, list) else []

    def create_issue_comment(self, issue_number: int, body: str) -> None:
        r = self._http.post(
            f"/repos/{self.owner}/{self.repo}/issues/{issue_number}/comments",
            json={"body": body},
        )
        r.raise_for_status()

    def create_review_comment_reply(self, comment_id: int, body: str) -> None:
        r = self._http.post(
            f"/repos/{self.owner}/{self.repo}/pulls/comments/{comment_id}/replies",
            json={"body": body},
        )
        r.raise_for_status()

    def set_pull_draft(self, pull_number: int, *, draft: bool = True) -> None:
        r = self._http.patch(
            f"/repos/{self.owner}/{self.repo}/pulls/{pull_number}",
            json={"draft": draft},
        )
        r.raise_for_status()


def git_fetch(repo_root: Path, remote: str = "origin") -> None:
    subprocess.run(
        ["git", "-C", str(repo_root), "fetch", remote],
        check=True,
        capture_output=True,
        text=True,
    )


def git_sync_base_branch(
    repo_root: Path,
    *,
    remote: str,
    base_branch: str,
    strategy: str,
) -> None:
    """Fetch remote and fast-forward/merge/rebase local ``base_branch`` to match remote."""
    root = str(repo_root.resolve())
    git_fetch(repo_root, remote)
    subprocess.run(
        ["git", "-C", root, "checkout", base_branch],
        check=True,
        capture_output=True,
        text=True,
    )
    if strategy == "ff-only":
        pull_cmd = ["git", "-C", root, "pull", "--ff-only", remote, base_branch]
    elif strategy == "rebase":
        pull_cmd = ["git", "-C", root, "pull", "--rebase", remote, base_branch]
    else:
        pull_cmd = ["git", "-C", root, "pull", "--no-rebase", remote, base_branch]
    proc = subprocess.run(pull_cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:1200]
        raise RuntimeError(
            f"git sync failed ({strategy}) for {remote}/{base_branch}: {err}. "
            "Resolve conflicts locally or adjust github.sync_strategy / base_branch."
        )


def git_branch_exists(repo_root: Path, branch: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def git_checkout(repo_root: Path, branch: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo_root), "checkout", branch],
        check=True,
        capture_output=True,
        text=True,
    )


def git_checkout_new_branch(repo_root: Path, base_branch: str, new_branch: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo_root), "checkout", base_branch],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "-C", str(repo_root), "checkout", "-B", new_branch],
        check=True,
        capture_output=True,
        text=True,
    )


def git_commit_all(repo_root: Path, message: str, allow_empty: bool = False) -> bool:
    subprocess.run(
        ["git", "-C", str(repo_root), "add", "-A"],
        check=True,
        capture_output=True,
    )
    cmd = ["git", "-C", str(repo_root), "commit", "-m", message]
    if allow_empty:
        cmd.append("--allow-empty")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 and "nothing to commit" in (proc.stdout + proc.stderr):
        return False
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr or proc.stdout)
    return True


def git_push(repo_root: Path, remote_url: str, branch: str) -> None:
    """Push HEAD to the remote branch, using --force-with-lease so agent re-runs
    can update an existing agent branch without overwriting concurrent human edits."""
    proc = subprocess.run(
        [
            "git", "-C", str(repo_root),
            "push", "--force-with-lease",
            remote_url,
            f"HEAD:refs/heads/{branch}",
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode != 0:
        raw = (proc.stderr or proc.stdout or "").strip()
        # Scrub the token from error output so it never appears in logs.
        safe_err = re.sub(r"https://[^@\s]+@", "https://<token>@", raw)
        raise RuntimeError(
            f"git push failed (exit {proc.returncode}): {safe_err[:2000]}"
        )


def authenticated_remote_url(token: str, owner: str, repo: str) -> str:
    return f"https://x-access-token:{token}@github.com/{owner}/{repo}.git"

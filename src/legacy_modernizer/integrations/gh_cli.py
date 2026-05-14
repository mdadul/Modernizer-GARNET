"""GitHub CLI (`gh`) for PR creation and API calls — simpler auth on a local machine."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def gh_available() -> bool:
    return shutil.which("gh") is not None


def gh_pr_create(
    repo_root: Path,
    owner: str,
    repo: str,
    *,
    head: str,
    base: str,
    title: str,
    body: str,
    labels: list[str],
    draft: bool = False,
    reviewers: list[str] | None = None,
) -> str:
    """Run `gh pr create` in repo_root; return PR HTML URL from stdout."""
    if not gh_available():
        raise RuntimeError(
            "`gh` is not on PATH; install GitHub CLI or set github.use_gh_cli to false."
        )

    repo_spec = f"{owner}/{repo}"
    cmd: list[str] = [
        "gh",
        "pr",
        "create",
        "--repo",
        repo_spec,
        "--head",
        head,
        "--base",
        base,
        "--title",
        title,
        "--body",
        body,
    ]
    if draft:
        cmd.append("--draft")
    for login in reviewers or []:
        u = login.strip()
        if u:
            cmd.extend(["--reviewer", u])
    for lab in labels:
        if lab.strip():
            cmd.extend(["--label", lab.strip()])

    proc = subprocess.run(
        cmd,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"gh pr create failed (exit {proc.returncode}): {err[:2000]}")

    out = (proc.stdout or "").strip()
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("http://") or line.startswith("https://"):
            return line
    if out.startswith("http"):
        return out.split()[0]
    raise RuntimeError(f"gh pr create succeeded but no URL in output: {out[:500]}")


def gh_api(
    repo_root: Path,
    *,
    method: str,
    endpoint: str,
    json_body: dict[str, Any] | None = None,
    timeout_sec: int = 120,
) -> Any:
    """Call ``gh api`` from ``repo_root`` (uses ``gh auth``).

    ``endpoint`` is e.g. ``repos/o/r/pulls/5/comments`` (no leading slash).
    """
    if not gh_available():
        raise RuntimeError("`gh` is not on PATH.")
    cmd = ["gh", "api", endpoint, "--method", method]
    inp: str | None = None
    if json_body is not None:
        cmd.extend(["--input", "-"])
        inp = json.dumps(json_body)
    proc = subprocess.run(
        cmd,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=False,
        input=inp,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:2000]
        raise RuntimeError(f"gh api failed ({method} {endpoint}): {err}")
    out = (proc.stdout or "").strip()
    if not out:
        return None
    return json.loads(out)


def gh_list_pull_request_review_comments(
    repo_root: Path,
    owner: str,
    repo: str,
    pull_number: int,
    *,
    per_page: int = 100,
) -> list[dict[str, Any]]:
    """Inline review comments on the PR diff (REST), via ``gh api``."""
    ep = f"repos/{owner}/{repo}/pulls/{pull_number}/comments?per_page={per_page}"
    data = gh_api(repo_root, method="GET", endpoint=ep, json_body=None)
    if data is None:
        return []
    if isinstance(data, list):
        return data
    return []


def gh_create_review_comment_reply(
    repo_root: Path,
    owner: str,
    repo: str,
    comment_id: int,
    body: str,
) -> None:
    """POST a threaded reply to a pull request review comment."""
    ep = f"repos/{owner}/{repo}/pulls/comments/{comment_id}/replies"
    gh_api(repo_root, method="POST", endpoint=ep, json_body={"body": body})


def gh_create_issue_comment(
    repo_root: Path,
    owner: str,
    repo: str,
    issue_number: int,
    body: str,
) -> None:
    """Post a top-level issue/PR conversation comment (PRs are issues on GitHub)."""
    ep = f"repos/{owner}/{repo}/issues/{issue_number}/comments"
    gh_api(repo_root, method="POST", endpoint=ep, json_body={"body": body})


def gh_set_pull_draft(
    repo_root: Path,
    owner: str,
    repo: str,
    pull_number: int,
    *,
    draft: bool = True,
) -> None:
    """Mark pull request draft or ready via REST (works with ``gh auth``)."""
    ep = f"repos/{owner}/{repo}/pulls/{pull_number}"
    gh_api(repo_root, method="PATCH", endpoint=ep, json_body={"draft": draft})


def git_push_origin(repo_root: Path, branch: str) -> None:
    """Push branch to `origin` using --force-with-lease so agent re-runs can
    update an existing agent branch (use after `gh auth setup-git` or SSH remote)."""
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "push", "--force-with-lease", "-u", "origin", branch],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git push failed: {(proc.stderr or proc.stdout or '').strip()[:2000]}"
        )

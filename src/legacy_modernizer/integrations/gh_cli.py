"""GitHub CLI (`gh`) for PR creation — simpler auth on a local server."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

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


def git_push_origin(repo_root: Path, branch: str) -> None:
    """Push branch to `origin` (use after `gh auth setup-git` or SSH remote)."""
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "push", "-u", "origin", branch],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git push failed: {(proc.stderr or proc.stdout or '').strip()[:2000]}"
        )

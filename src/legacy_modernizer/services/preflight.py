"""Repository preflight before autonomous worker runs (clean tree, optional fetch)."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)


def run_repo_preflight(repo_root: Path, profile: RepoProfile) -> None:
    """Raise RuntimeError if the repo is not safe to automate; optionally fetch refs."""
    auto = profile.autonomy
    if not auto.preflight_enabled:
        return
    root = str(repo_root.resolve())
    if not (repo_root / ".git").is_dir():
        raise RuntimeError(f"Not a git checkout (missing .git): {repo_root}")

    if auto.require_clean_worktree:
        proc = subprocess.run(
            ["git", "-C", root, "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"git status failed: {(proc.stderr or proc.stdout or '').strip()[:500]}"
            )
        dirty = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        if dirty:
            raise RuntimeError(
                "Working tree is not clean; commit or stash before running the worker "
                f"({len(dirty)} changed path(s)). Or set autonomy.require_clean_worktree to false."
            )

    if auto.git_fetch_before_pick:
        remote = profile.github.remote_name.strip() or "origin"
        proc = subprocess.run(
            ["git", "-C", root, "fetch", remote],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()[:800]
            raise RuntimeError(
                f"git fetch {remote} failed (exit {proc.returncode}): {err}. "
                "Fix network/remotes or set autonomy.git_fetch_before_pick to false."
            )
        logger.info("preflight: git fetch %s ok", remote)

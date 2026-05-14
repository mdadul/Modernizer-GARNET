"""Clone a GitHub repository and generate a starter RepoProfile (dashboard UI)."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import uuid
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastapi import HTTPException

from legacy_modernizer.core.paths import resolve_allowed_path, workspace_root
from legacy_modernizer.profile import (
    AutonomyConfig,
    GitHubIntegration,
    PatternSpec,
    PersistenceConfig,
    RepoProfile,
)
from legacy_modernizer.schemas.repo import StoredRepo
from legacy_modernizer.services.store import _data_dir

logger = logging.getLogger(__name__)

_HTTPS_PREFIX = re.compile(
    r"^https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+?)(?:\.git)?/?$",
    re.IGNORECASE,
)
_SSH_PREFIX = re.compile(r"^git@github\.com:([^/]+)/(.+?)(?:\.git)?$", re.IGNORECASE)


def parse_github_repo_url(raw: str) -> tuple[str, str]:
    """Return (owner, repo) from common GitHub URL shapes."""
    s = raw.strip()
    if not s:
        raise ValueError("URL is empty")
    m = _SSH_PREFIX.match(s)
    if m:
        return m.group(1), m.group(2).rstrip("/")
    if not s.startswith("http"):
        s = "https://" + s.lstrip("/")
    m = _HTTPS_PREFIX.match(s)
    if m:
        return m.group(1), m.group(2).rstrip("/")
    raise ValueError(
        "Could not parse GitHub URL. Use https://github.com/owner/repo or "
        "git@github.com:owner/repo.git"
    )


def _assert_data_dir_under_workspace() -> None:
    root = workspace_root()
    if root is None:
        return
    dd = _data_dir().resolve()
    try:
        dd.relative_to(root.resolve())
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail="When MODERNIZER_WEB_ROOT is set, MODERNIZER_WEB_DATA must point to a "
            f"directory under that root (got {dd}, root {root}).",
        ) from e


def _github_api_default_branch(owner: str, repo: str) -> str:
    token = (os.environ.get("GITHUB_TOKEN") or "").strip()
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = httpx.get(
            f"https://api.github.com/repos/{owner}/{repo}",
            headers=headers,
            timeout=30.0,
        )
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict):
                b = data.get("default_branch")
                if isinstance(b, str) and b.strip():
                    return b.strip()
    except Exception as e:  # noqa: BLE001
        logger.info("github default branch API skipped: %s", e)
    return "main"


def _clone_url(owner: str, repo: str) -> str:
    tok = (os.environ.get("GITHUB_TOKEN") or "").strip()
    if tok:
        return f"https://oauth2:{tok}@github.com/{owner}/{repo}.git"
    return f"https://github.com/{owner}/{repo}.git"


def _run_git_clone(clone_url: str, dest: Path, branch: str | None) -> str:
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd: list[str] = ["git", "clone", "--depth", "1", "--single-branch"]
    if branch:
        cmd += ["--branch", branch]
    cmd += [clone_url, str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    out = (r.stderr or r.stdout or "").strip()
    if r.returncode != 0 and branch:
        cmd2 = ["git", "clone", "--depth", "1", "--single-branch", clone_url, str(dest)]
        r = subprocess.run(cmd2, capture_output=True, text=True, timeout=600)
        out = (r.stderr or r.stdout or "").strip()
    if r.returncode != 0:
        msg = out or f"git clone failed with exit {r.returncode}"
        raise RuntimeError(msg)
    return out[-2000:] if len(out) > 2000 else out


# --- Streaming clone helpers ---------------------------------------------------

_RE_RECEIVING = re.compile(r"Receiving objects:\s+(\d+)%")
_RE_RESOLVING = re.compile(r"Resolving deltas:\s+(\d+)%")
_RE_COMPRESSING = re.compile(r"remote: Compressing objects:\s+(\d+)%")
_RE_COUNTING = re.compile(r"remote: Counting objects:\s+(\d+)%")
_RE_ENUMERATING = re.compile(r"remote: Enumerating objects")


def _parse_git_progress_line(line: str) -> dict[str, Any] | None:
    """Return a progress event dict for a single git stderr line, or None."""
    m = _RE_RECEIVING.search(line)
    if m:
        pct = int(m.group(1))
        return {"type": "progress", "phase": "receiving", "pct": 40 + int(pct * 0.5), "message": line}
    m = _RE_RESOLVING.search(line)
    if m:
        pct = int(m.group(1))
        return {"type": "progress", "phase": "resolving", "pct": 90 + int(pct * 0.05), "message": line}
    m = _RE_COMPRESSING.search(line)
    if m:
        pct = int(m.group(1))
        return {"type": "progress", "phase": "compressing", "pct": 20 + int(pct * 0.2), "message": line}
    m = _RE_COUNTING.search(line)
    if m:
        pct = int(m.group(1))
        return {"type": "progress", "phase": "counting", "pct": 10 + int(pct * 0.1), "message": line}
    if _RE_ENUMERATING.search(line):
        return {"type": "progress", "phase": "enumerating", "pct": 8, "message": line}
    return None


def _stream_popen(cmd: list[str]) -> Generator[dict[str, Any], None, None]:
    """Run cmd, stream parsed git progress events, raise RuntimeError on non-zero exit."""
    proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL)
    assert proc.stderr is not None
    buf = b""
    for chunk in iter(lambda: proc.stderr.read(256), b""):
        buf += chunk
        parts = re.split(rb"[\r\n]", buf)
        buf = parts[-1]
        for part in parts[:-1]:
            line = part.decode("utf-8", errors="replace").strip()
            if line:
                ev = _parse_git_progress_line(line)
                if ev:
                    yield ev
    if buf:
        line = buf.decode("utf-8", errors="replace").strip()
        if line:
            ev = _parse_git_progress_line(line)
            if ev:
                yield ev
    try:
        proc.wait(timeout=600)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise RuntimeError("git clone timed out after 600 seconds")
    if proc.returncode != 0:
        raise RuntimeError(f"git clone failed (exit {proc.returncode})")


def _run_git_clone_streaming(
    clone_url: str, dest: Path, branch: str | None
) -> Generator[dict[str, Any], None, None]:
    """Clone with --progress, streaming progress events; fallback without branch on failure."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    base = ["git", "clone", "--progress", "--depth", "1", "--single-branch"]
    cmd = base + (["--branch", branch] if branch else []) + [clone_url, str(dest)]
    first_failed = False
    try:
        yield from _stream_popen(cmd)
    except RuntimeError:
        first_failed = True
    if first_failed and branch:
        if dest.exists():
            shutil.rmtree(dest)
        yield {"type": "progress", "phase": "retrying", "pct": 5, "message": "Retrying without branch flag…"}
        cmd2 = base + [clone_url, str(dest)]
        yield from _stream_popen(cmd2)  # raises on failure
    elif first_failed:
        raise RuntimeError("git clone failed")


def provision_repo_from_github_streaming(
    *,
    github_url: str,
    display_name: str | None,
    git_ref: str | None,
) -> Generator[dict[str, Any], None, None]:
    """Full provision flow as a progress-event generator; saves to store on success."""
    from legacy_modernizer.services.store import get_repo_store  # avoid circular at import time

    _assert_data_dir_under_workspace()
    try:
        owner, repo = parse_github_repo_url(github_url)
    except ValueError as e:
        yield {"type": "error", "message": str(e)}
        return
    if not re.match(r"^[A-Za-z0-9_.-]+$", owner) or not re.match(r"^[A-Za-z0-9_.-]+$", repo):
        yield {"type": "error", "message": "Unsupported owner or repository name."}
        return

    repo_id = uuid.uuid4().hex
    base = (_data_dir() / "workspaces" / repo_id).resolve()
    clone_dest = (base / "source").resolve()
    profile_path = (base / "profile.yaml").resolve()
    backlog = (base / "backlog.json").resolve()
    runs = (base / "worker_runs.jsonl").resolve()

    try:
        yield {"type": "progress", "phase": "connecting", "pct": 2, "message": "Fetching repository info…"}
        branch = (git_ref or "").strip() or None
        if not branch:
            branch = _github_api_default_branch(owner, repo)

        yield {"type": "progress", "phase": "starting", "pct": 5, "message": f"Starting clone of {owner}/{repo}…"}
        clone_url = _clone_url(owner, repo)
        yield from _run_git_clone_streaming(clone_url, clone_dest, branch)

        yield {"type": "progress", "phase": "setup", "pct": 96, "message": "Detecting language…"}
        head = _git_head_branch(clone_dest)
        language = detect_repo_language(clone_dest)
        title = (display_name or "").strip() or f"{owner}/{repo}"

        write_generated_profile(
            profile_path=profile_path,
            owner=owner,
            repo=repo,
            display_name=title,
            backlog=backlog,
            runs=runs,
            language=language,
            base_branch=head,
        )
        yield {"type": "progress", "phase": "setup", "pct": 99, "message": "Writing profile…"}

        resolve_allowed_path(str(clone_dest), must_exist=True, is_dir=True)
        resolve_allowed_path(str(profile_path), must_exist=True, is_dir=False)
        resolve_allowed_path(str(backlog), must_exist=False)
        resolve_allowed_path(str(runs), must_exist=False)

        stored = StoredRepo(
            id=repo_id,
            name=title,
            repo_root=str(clone_dest),
            profile_path=str(profile_path),
            backlog_path=str(backlog),
            runs_log_path=str(runs),
            github_repository=f"{owner}/{repo}",
        )
        store = get_repo_store()
        store.load()
        created = store.create(stored)

        meta: dict[str, Any] = {
            "github_repository": f"{owner}/{repo}",
            "detected_language": language,
            "default_branch": head,
        }
        yield {
            "type": "repo_ready",
            "pct": 100,
            "message": "Ready",
            "repo": created.model_dump(mode="json"),
            "setup": meta,
        }
    except Exception as e:
        if base.exists():
            shutil.rmtree(base, ignore_errors=True)
        yield {"type": "error", "message": str(e)}


# -------------------------------------------------------------------------------

def _git_head_branch(clone_root: Path) -> str:
    r = subprocess.run(
        ["git", "-C", str(clone_root), "rev-parse", "--abbrev-ref", "HEAD"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    return "main"


def detect_repo_language(clone_root: Path) -> str:
    if (clone_root / "composer.json").is_file():
        return "php"
    if (clone_root / "package.json").is_file():
        return "javascript"
    if (clone_root / "pyproject.toml").is_file() or (clone_root / "setup.py").is_file():
        return "python"
    if (clone_root / "go.mod").is_file():
        return "go"
    if (
        (clone_root / "pom.xml").is_file()
        or (clone_root / "build.gradle").is_file()
        or (clone_root / "build.gradle.kts").is_file()
    ):
        return "jvm"
    if (clone_root / "Cargo.toml").is_file():
        return "rust"
    if (clone_root / "Gemfile").is_file():
        return "ruby"
    if (clone_root / "Package.swift").is_file():
        return "swift"
    if any(clone_root.glob("*.csproj")):
        return "dotnet"
    return "unknown"


def default_patterns_for_language(language: str) -> list[PatternSpec]:
    if language == "php":
        return [
            PatternSpec(
                id="legacy_mysql_api",
                description="mysql_* procedural API (starter rule from UI import).",
                regex=r"\bmysql_(connect|query|fetch)\s*\(",
                include_globs=["**/*.php"],
                exclude_globs=["**/vendor/**"],
                severity="warning",
                priority=50,
                modern_equivalent="Prefer PDO or mysqli with prepared statements.",
                migration_hints=[
                    "Replace procedural calls with injected DB abstractions where practical.",
                ],
                avoid_in_fix=["Do not add new mysql_* calls."],
            )
        ]
    if language == "javascript":
        return [
            PatternSpec(
                id="legacy_eval",
                description="eval(...) is hard to secure and optimize.",
                regex=r"\beval\s*\(",
                include_globs=["**/*.{js,jsx,ts,tsx,mjs,cjs}"],
                exclude_globs=["**/node_modules/**", "**/dist/**"],
                severity="warning",
                priority=50,
                modern_equivalent=(
                    "Prefer static code, JSON.parse on trusted data, or structured parsers."
                ),
                migration_hints=[],
                avoid_in_fix=["Do not widen eval usage."],
            )
        ]
    if language == "python":
        return [
            PatternSpec(
                id="bare_except",
                description="Bare except swallows errors and breaks linters.",
                regex=r"except\s*:",
                include_globs=["**/*.py"],
                exclude_globs=["**/.venv/**", "**/venv/**"],
                severity="warning",
                priority=40,
                modern_equivalent=(
                    "Use `except Exception:` or specific types; log and re-raise when appropriate."
                ),
                migration_hints=[],
                avoid_in_fix=[],
            )
        ]
    # jvm, rust, ruby, swift, dotnet, go, unknown: no universal starter regex; use profile YAML
    # or operator analysis_guidance in the dashboard.
    return []


def write_generated_profile(
    *,
    profile_path: Path,
    owner: str,
    repo: str,
    display_name: str,
    backlog: Path,
    runs: Path,
    language: str,
    base_branch: str,
) -> None:
    patterns = default_patterns_for_language(language)
    prof = RepoProfile(
        name=display_name,
        language=language,
        patterns=patterns,
        github=GitHubIntegration(
            repository=f"{owner}/{repo}",
            base_branch=base_branch,
        ),
        persistence=PersistenceConfig(
            backlog_path=str(backlog.resolve()),
            runs_log_path=str(runs.resolve()),
        ),
        autonomy=AutonomyConfig(
            preflight_enabled=True,
            require_clean_worktree=False,
            git_fetch_before_pick=True,
        ),
    )
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.loads(prof.model_dump_json(exclude_none=True))
    profile_path.write_text(
        yaml.safe_dump(payload, default_flow_style=False, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


def provision_repo_from_github(
    *,
    github_url: str,
    display_name: str | None,
    git_ref: str | None,
) -> tuple[StoredRepo, dict[str, Any]]:
    """Clone GitHub repo, write profile + backlog paths, return StoredRepo and diagnostics."""
    _assert_data_dir_under_workspace()
    try:
        owner, repo = parse_github_repo_url(github_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not re.match(r"^[A-Za-z0-9_.-]+$", owner) or not re.match(r"^[A-Za-z0-9_.-]+$", repo):
        raise HTTPException(status_code=400, detail="Unsupported owner or repository name.")

    repo_id = uuid.uuid4().hex
    base = (_data_dir() / "workspaces" / repo_id).resolve()
    clone_dest = (base / "source").resolve()
    profile_path = (base / "profile.yaml").resolve()
    backlog = (base / "backlog.json").resolve()
    runs = (base / "worker_runs.jsonl").resolve()

    try:
        branch = (git_ref or "").strip() or None
        if not branch:
            branch = _github_api_default_branch(owner, repo)

        clone_url = _clone_url(owner, repo)
        log = _run_git_clone(clone_url, clone_dest, branch)

        head = _git_head_branch(clone_dest)
        language = detect_repo_language(clone_dest)
        title = (display_name or "").strip() or f"{owner}/{repo}"

        write_generated_profile(
            profile_path=profile_path,
            owner=owner,
            repo=repo,
            display_name=title,
            backlog=backlog,
            runs=runs,
            language=language,
            base_branch=head,
        )

        resolve_allowed_path(str(clone_dest), must_exist=True, is_dir=True)
        resolve_allowed_path(str(profile_path), must_exist=True, is_dir=False)
        resolve_allowed_path(str(backlog), must_exist=False)
        resolve_allowed_path(str(runs), must_exist=False)

        stored = StoredRepo(
            id=repo_id,
            name=title,
            repo_root=str(clone_dest),
            profile_path=str(profile_path),
            backlog_path=str(backlog),
            runs_log_path=str(runs),
            github_repository=f"{owner}/{repo}",
        )
        meta: dict[str, Any] = {
            "github_repository": f"{owner}/{repo}",
            "detected_language": language,
            "default_branch": head,
            "clone_hint": log[:500] if log else "",
        }
        return stored, meta
    except HTTPException:
        if base.exists():
            shutil.rmtree(base, ignore_errors=True)
        raise
    except Exception as e:
        if base.exists():
            shutil.rmtree(base, ignore_errors=True)
        raise HTTPException(status_code=400, detail=str(e)) from e


def delete_workspace_if_present(repo_id: str) -> None:
    ws = (_data_dir() / "workspaces" / repo_id).resolve()
    if ws.is_dir():
        shutil.rmtree(ws, ignore_errors=True)

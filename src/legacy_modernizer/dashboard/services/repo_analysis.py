"""Synchronous discovery analysis steps (SSE payloads and ``run_discover``)."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from legacy_modernizer.dashboard.store import get_repo_store
from legacy_modernizer.graphs.discovery import run_discover
from legacy_modernizer.http_paths import optional_allowed_path, resolve_allowed_path, workspace_root
from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)


def _resolve_paths(
    profile: RepoProfile,
    backlog: Path | None,
    runs: Path | None,
) -> tuple[Path, Path]:
    b = backlog or Path(profile.persistence.backlog_path)
    r = runs or Path(profile.persistence.runs_log_path)
    return b.resolve(), r.resolve()


def _chunk_text(text: str, max_chars: int = 4000) -> list[str]:
    t = text.strip()
    if not t:
        return []
    return [t[i : i + max_chars] for i in range(0, len(t), max_chars)]


def iter_repo_analysis_events(repo_id: str, dry_run: bool) -> Iterator[dict[str, Any]]:
    """Yield analysis SSE payloads (dicts) in order; ends with type ``done``."""
    store = get_repo_store()
    store.load()
    stored = store.get(repo_id)
    if not stored:
        yield {"type": "error", "message": f"Unknown repository id: {repo_id}"}
        yield {"type": "done"}
        return

    yield {
        "type": "thought",
        "agent": "Orchestrator",
        "message": f"Starting analysis for “{stored.name}”. Validating paths and profile.",
    }

    try:
        root = resolve_allowed_path(stored.repo_root, must_exist=True, is_dir=True)
        prof_path = resolve_allowed_path(stored.profile_path, must_exist=True, is_dir=False)
    except HTTPException as e:
        yield {"type": "error", "message": str(e.detail)}
        yield {"type": "done"}
        return

    yield {
        "type": "thought",
        "agent": "Orchestrator",
        "message": f"Repository root: {root}\nProfile: {prof_path.name}",
    }

    prof = RepoProfile.load(prof_path)
    n_yaml = len(prof.patterns)
    prof_msg = (
        f"Loaded profile “{prof.name}” ({prof.language}) with {n_yaml} "
        "detection pattern(s) from YAML."
    )
    if n_yaml == 0:
        prof_msg += (
            " With no regex rules yet, discovery will only populate the backlog if LLM "
            "refinement finds issues or you add patterns under `patterns:` in the profile. "
            "Operator guidance from the dashboard is still streamed for context."
        )
    yield {
        "type": "thought",
        "agent": "Profile",
        "message": prof_msg,
    }

    guidance = (stored.analysis_guidance or "").strip()
    if guidance:
        parts = _chunk_text(guidance, 4000)
        for i, chunk in enumerate(parts):
            header = (
                "Operator guidance — legacy patterns / risks and modernization targets:\n\n"
                if i == 0
                else f"(continued {i + 1}/{len(parts)})\n\n"
            )
            yield {
                "type": "thought",
                "agent": "Program lead",
                "message": header + chunk,
            }
    elif stored.pattern_intents:
        lines = [
            f"- {p.legacy_label or '(legacy)'} → {p.modern_approach or '(modern target)'}"
            for p in stored.pattern_intents[:12]
        ]
        extra = ""
        if len(stored.pattern_intents) > 12:
            extra = f"\n… and {len(stored.pattern_intents) - 12} more."
        yield {
            "type": "thought",
            "agent": "Program lead",
            "message": "Human-defined modernization intents for this repo:\n"
            + "\n".join(lines)
                + extra,
        }

    yield {
        "type": "thought",
        "agent": "Discovery",
        "message": (
            "Scanning the tree with profile regex + globs "
            "(this may take a moment on large trees)."
        ),
    }

    backlog_path, runs_path = _resolve_paths(
        prof,
        optional_allowed_path(stored.backlog_path),
        optional_allowed_path(stored.runs_log_path),
    )
    if workspace_root() is not None:
        for p in (backlog_path, runs_path):
            resolve_allowed_path(str(p), must_exist=False)

    yield {
        "type": "thought",
        "agent": "Discovery",
        "message": f"Backlog file: {backlog_path}\nRuns log: {runs_path}",
    }

    if prof.agents.discovery_llm_enabled and not dry_run:
        yield {
            "type": "thought",
            "agent": "Discovery (LLM)",
            "message": (
                "Discovery LLM refinement is enabled; ranking may call Bedrock "
                "when AWS region is set."
            ),
        }
    elif dry_run:
        yield {
            "type": "thought",
            "agent": "Discovery",
            "message": (
                "Dry run: skipping Bedrock-backed discovery refinement "
                "(regex scan still runs)."
            ),
        }

    try:
        out = run_discover(
            root,
            prof,
            backlog_path,
            runs_path,
            collection_month=None,
            max_new_tasks=None,
            dry_run=dry_run,
        )
    except Exception as e:  # noqa: BLE001
        logger.exception("dashboard analysis: discover failed")
        yield {"type": "error", "message": str(e)}
        yield {"type": "done"}
        return

    env = out.get("envelope")
    n_tasks = len(env.tasks) if env is not None else 0
    yield {
        "type": "summary",
        "message": f"Discovery finished. {n_tasks} task(s) in backlog envelope after merge.",
        "data": {
            "tasks": n_tasks,
            "backlog": str(backlog_path),
            "runs_log": str(runs_path),
            "dry_run": dry_run,
        },
    }
    yield {"type": "done"}


def sse_line(data: dict[str, Any]) -> str:
    return f"data: {json.dumps(data, default=str)}\n\n"

"""HTTP API + optional static UI for running discover / worker / cycle from a browser."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from legacy_modernizer.dashboard.routes import dashboard_router, github_webhook
from legacy_modernizer.dashboard.services.autonomous_scheduler import (
    scheduler_status_for_health,
    start_autonomous_scheduler,
)
from legacy_modernizer.dashboard.store import web_repos_catalog_path
from legacy_modernizer.graphs.discovery import run_discover
from legacy_modernizer.graphs.worker import run_worker
from legacy_modernizer.http_paths import optional_allowed_path, resolve_allowed_path, workspace_root
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.registry import RegistryFile
from legacy_modernizer.services.governance_checklist import write_governance_checklist

logger = logging.getLogger(__name__)


def _resolve_paths(
    profile: RepoProfile,
    backlog: Path | None,
    runs: Path | None,
) -> tuple[Path, Path]:
    b = backlog or Path(profile.persistence.backlog_path)
    r = runs or Path(profile.persistence.runs_log_path)
    return b.resolve(), r.resolve()


def _json_safe(obj: Any) -> Any:
    return json.loads(json.dumps(obj, default=str))


class RunPaths(BaseModel):
    """Paths shared by discover, worker, and run-cycle."""

    repo_root: str = Field(description="Absolute path to the repository checkout.")
    profile: str = Field(description="Path to repo profile YAML.")
    backlog: str | None = None
    runs_log: str | None = None
    dry_run: bool = False
    collection_month: str | None = None
    collection_week: str | None = Field(
        default=None,
        description="Optional ISO week (e.g. 2026-W20); stamped as meta.target_week on new tasks.",
    )


class DiscoverBody(RunPaths):
    max_new_tasks: int | None = None


class WorkerBody(RunPaths):
    max_tasks: int | None = Field(
        default=None,
        description="If unset, uses profile.policies.tasks_per_invocation.",
    )
    worker_target_week: str | None = Field(
        default=None,
        description="If set, worker only picks queued tasks with this meta.target_week.",
    )


class RunCycleBody(RunPaths):
    skip_discover: bool = False
    max_tasks: int | None = Field(
        default=None,
        description="If unset, uses profile.policies.tasks_per_invocation.",
    )
    max_new_tasks: int | None = None
    worker_target_week: str | None = None


class GovernanceBody(BaseModel):
    profile: str
    output: str
    pattern_docs: list[str] = Field(default_factory=list)
    dry_run: bool = False
    no_llm: bool = False
    repo_root: str | None = Field(
        default=None,
        description="Optional repo checkout; operator markdown is included when set.",
    )


def _optional_path(raw: str | None) -> Path | None:
    return optional_allowed_path(raw)


def _log_langsmith_status() -> None:
    """Log whether LangSmith tracing is active at startup."""
    api_key = os.environ.get("LANGSMITH_API_KEY", "").strip()
    tracing_on = os.environ.get("LANGSMITH_TRACING", "").lower() in ("1", "true", "yes")
    if api_key and tracing_on:
        project = os.environ.get("LANGSMITH_PROJECT", "legacy-modernizer")
        logger.info("LangSmith tracing ENABLED — project=%r", project)
    else:
        logger.info(
            "LangSmith tracing DISABLED (set LANGSMITH_API_KEY + LANGSMITH_TRACING=true to enable)"
        )


def create_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    _log_langsmith_status()
    app = FastAPI(
        title="Legacy Modernizer",
        version="0.2.0",
        description="Run discover, worker, and governance from the web UI or curl.",
    )
    _default_origins = "http://127.0.0.1:5173,http://localhost:5173"
    origins = [
        o.strip()
        for o in (os.environ.get("MODERNIZER_CORS_ORIGINS") or _default_origins).split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api = APIRouter(prefix="/api")

    @api.get("/health")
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

    @api.post("/discover")
    def api_discover(body: DiscoverBody) -> dict[str, Any]:
        root = resolve_allowed_path(body.repo_root, must_exist=True, is_dir=True)
        prof_path = resolve_allowed_path(body.profile, must_exist=True, is_dir=False)
        prof = RepoProfile.load(prof_path)
        backlog_path, runs_path = _resolve_paths(
            prof,
            _optional_path(body.backlog),
            _optional_path(body.runs_log),
        )
        if workspace_root() is not None:
            for p in (backlog_path, runs_path):
                resolve_allowed_path(str(p), must_exist=False)
        cm = (body.collection_month or "").strip() or None
        cw = (body.collection_week or "").strip() or None
        out = run_discover(
            root,
            prof,
            backlog_path,
            runs_path,
            collection_month=cm,
            collection_week=cw,
            max_new_tasks=body.max_new_tasks,
            dry_run=body.dry_run,
        )
        env = out.get("envelope")
        n_tasks = len(env.tasks) if env is not None else 0
        return {
            "tasks": n_tasks,
            "backlog": str(backlog_path),
            "runs_log": str(runs_path),
            "collection_month": cm,
            "collection_week": cw,
            "max_new_tasks": body.max_new_tasks,
        }

    @api.post("/worker")
    def api_worker(body: WorkerBody) -> dict[str, Any]:
        root = resolve_allowed_path(body.repo_root, must_exist=True, is_dir=True)
        prof_path = resolve_allowed_path(body.profile, must_exist=True, is_dir=False)
        prof = RepoProfile.load(prof_path)
        backlog_path, runs_path = _resolve_paths(
            prof,
            _optional_path(body.backlog),
            _optional_path(body.runs_log),
        )
        if workspace_root() is not None:
            for p in (backlog_path, runs_path):
                resolve_allowed_path(str(p), must_exist=False)
        cm = (body.collection_month or "").strip() or None
        wk = (body.worker_target_week or "").strip() or None
        max_tasks = (
            body.max_tasks if body.max_tasks is not None else prof.policies.tasks_per_invocation
        )
        results = run_worker(
            root,
            prof,
            backlog_path,
            runs_path,
            dry_run=body.dry_run,
            max_tasks=max_tasks,
            worker_collection_month=cm,
            worker_target_week=wk,
        )
        return {"results": _json_safe(results)}

    @api.post("/run-cycle")
    def api_run_cycle(body: RunCycleBody) -> dict[str, Any]:
        root = resolve_allowed_path(body.repo_root, must_exist=True, is_dir=True)
        prof_path = resolve_allowed_path(body.profile, must_exist=True, is_dir=False)
        prof = RepoProfile.load(prof_path)
        backlog_path, runs_path = _resolve_paths(
            prof,
            _optional_path(body.backlog),
            _optional_path(body.runs_log),
        )
        if workspace_root() is not None:
            for p in (backlog_path, runs_path):
                resolve_allowed_path(str(p), must_exist=False)
        cm = (body.collection_month or "").strip() or None
        cw = (body.collection_week or "").strip() or None
        summary: dict[str, Any] = {"repo_root": str(root)}
        if not body.skip_discover:
            d_out = run_discover(
                root,
                prof,
                backlog_path,
                runs_path,
                collection_month=cm,
                collection_week=cw,
                max_new_tasks=body.max_new_tasks,
                dry_run=body.dry_run,
            )
            env = d_out.get("envelope")
            summary["discover_tasks"] = len(env.tasks) if env is not None else 0
        max_tasks = (
            body.max_tasks if body.max_tasks is not None else prof.policies.tasks_per_invocation
        )
        wk = (body.worker_target_week or "").strip() or None
        w_out = run_worker(
            root,
            prof,
            backlog_path,
            runs_path,
            dry_run=body.dry_run,
            max_tasks=max_tasks,
            worker_collection_month=cm,
            worker_target_week=wk,
        )
        summary["worker_results"] = _json_safe(w_out)
        return summary

    @api.post("/governance")
    def api_governance(body: GovernanceBody) -> dict[str, Any]:
        prof_path = resolve_allowed_path(body.profile, must_exist=True, is_dir=False)
        out_path = resolve_allowed_path(body.output, must_exist=False)
        prof = RepoProfile.load(prof_path)
        docs = [resolve_allowed_path(p, must_exist=True, is_dir=False) for p in body.pattern_docs]
        rr = _optional_path(body.repo_root) if body.repo_root else None
        path = write_governance_checklist(
            prof,
            docs,
            out_path,
            dry_run=body.dry_run,
            force_template=body.no_llm,
            repo_root=rr,
        )
        return {"governance": str(path)}

    @api.get("/registry")
    def api_registry(registry: str = "data/registry.yaml") -> dict[str, Any]:
        reg_path = resolve_allowed_path(registry, must_exist=True, is_dir=False)
        reg = RegistryFile.load(reg_path)
        rows = [
            {"id": r.id, "enabled": r.enabled, "profile": r.profile, "repo_root": r.repo_root}
            for r in reg.repos
        ]
        return {"registry": str(reg_path), "repos": rows}

    api.include_router(github_webhook.router, prefix="/github")
    api.include_router(dashboard_router)
    app.include_router(api)

    start_autonomous_scheduler()

    dist = (os.environ.get("MODERNIZER_WEB_DIST") or "").strip()
    if dist:
        d = Path(dist).expanduser().resolve()
        if d.is_dir():
            app.mount("/", StaticFiles(directory=str(d), html=True), name="ui")

    return app


app = create_app()


def main() -> None:
    try:
        import uvicorn
    except ImportError:
        print(
            "Install FastAPI and Uvicorn: pip install fastapi 'uvicorn[standard]'",
            file=sys.stderr,
        )
        sys.exit(1)
    host = os.environ.get("MODERNIZER_WEB_HOST", "127.0.0.1")
    port = int(os.environ.get("MODERNIZER_WEB_PORT", "8765"))
    uvicorn.run(
        "legacy_modernizer.web_server:app",
        host=host,
        port=port,
        reload=os.environ.get("MODERNIZER_WEB_RELOAD", "").lower() in ("1", "true", "yes"),
    )

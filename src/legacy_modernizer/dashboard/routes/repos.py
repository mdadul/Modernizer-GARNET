"""HTTP routes: repository CRUD + GitHub import."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from legacy_modernizer.dashboard.models import (
    StoredRepoCreate,
    StoredRepoFromGitHub,
    StoredRepoPatch,
)
from legacy_modernizer.dashboard.services import backlog_board, repo_service
from legacy_modernizer.dashboard.store import web_repos_catalog_path

router = APIRouter()


@router.get("/repos")
def list_repos() -> dict[str, Any]:
    return repo_service.list_repos_payload()


@router.post("/repos")
def create_repo(body: StoredRepoCreate) -> dict[str, Any]:
    return repo_service.create_manual_repo(body)


@router.post("/repos/from-github")
def create_from_github(body: StoredRepoFromGitHub) -> dict[str, Any]:
    return repo_service.create_from_github_repo(body)


@router.get("/repos/{repo_id}")
def get_repo(repo_id: str) -> dict[str, Any]:
    r = repo_service.get_repo_by_id(repo_id)
    if r is None:
        raise HTTPException(status_code=404, detail=f"Repository not found (id={repo_id})")
    return {"repo": r.model_dump(mode="json")}


@router.get("/repos/{repo_id}/backlog-board")
def get_backlog_board(repo_id: str) -> dict[str, Any]:
    try:
        return backlog_board.load_backlog_board(repo_id)
    except ValueError:
        cat = web_repos_catalog_path()
        raise HTTPException(
            status_code=404,
            detail=(
                f"Repository id={repo_id} is not in the dashboard catalog. "
                "Refresh the repo list in the UI, or re-add the repo. "
                f"Catalog file: {cat}. "
                "Set MODERNIZER_WEB_DATA so the API and UI use the same directory."
            ),
        ) from None


@router.get("/repos/{repo_id}/backlog-tasks/{task_id}")
def get_backlog_task(repo_id: str, task_id: str) -> dict[str, Any]:
    try:
        return backlog_board.load_task_detail(repo_id, task_id)
    except ValueError:
        cat = web_repos_catalog_path()
        raise HTTPException(
            status_code=404,
            detail=(
                f"Repository id={repo_id} is not in the dashboard catalog. "
                "Refresh the repo list in the UI, or re-add the repo. "
                f"Catalog file: {cat}. "
                "Set MODERNIZER_WEB_DATA so the API and UI use the same directory."
            ),
        ) from None
    except FileNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Backlog file is missing for this repository. Run discovery to create it.",
        ) from None
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail=f"Task id not found in backlog: {task_id}",
        ) from None


@router.patch("/repos/{repo_id}")
def patch_repo(repo_id: str, body: StoredRepoPatch) -> dict[str, Any]:
    updated = repo_service.patch_repo(repo_id, body)
    if updated is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    return {"repo": updated.model_dump(mode="json")}


@router.delete("/repos/{repo_id}")
def delete_repo(repo_id: str) -> dict[str, Any]:
    ok = repo_service.delete_repo(repo_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Repository not found")
    return {"ok": True}

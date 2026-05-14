"""Repository CRUD and GitHub import orchestration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from legacy_modernizer.dashboard.models import (
    StoredRepo,
    StoredRepoCreate,
    StoredRepoFromGitHub,
    StoredRepoPatch,
)
from legacy_modernizer.dashboard.services.github_setup import (
    delete_workspace_if_present,
    provision_repo_from_github,
)
from legacy_modernizer.dashboard.store import get_repo_store
from legacy_modernizer.http_paths import resolve_allowed_path


def list_repos_payload() -> dict[str, Any]:
    store = get_repo_store()
    store.load()
    return {"repos": [r.model_dump(mode="json") for r in store.list()]}


def get_repo_by_id(repo_id: str) -> StoredRepo | None:
    store = get_repo_store()
    store.load()
    return store.get(repo_id)


def create_manual_repo(body: StoredRepoCreate) -> dict[str, Any]:
    store = get_repo_store()
    store.load()
    resolve_allowed_path(body.repo_root, must_exist=True, is_dir=True)
    resolve_allowed_path(body.profile_path, must_exist=True, is_dir=False)
    if body.backlog_path:
        resolve_allowed_path(body.backlog_path, must_exist=False)
    if body.runs_log_path:
        resolve_allowed_path(body.runs_log_path, must_exist=False)
    repo = StoredRepo(
        name=body.name.strip(),
        repo_root=str(Path(body.repo_root).expanduser().resolve()),
        profile_path=str(Path(body.profile_path).expanduser().resolve()),
        backlog_path=(
            str(Path(body.backlog_path).expanduser().resolve()) if body.backlog_path else None
        ),
        runs_log_path=(
            str(Path(body.runs_log_path).expanduser().resolve()) if body.runs_log_path else None
        ),
    )
    created = store.create(repo)
    return {"repo": created.model_dump(mode="json")}


def create_from_github_repo(body: StoredRepoFromGitHub) -> dict[str, Any]:
    store = get_repo_store()
    store.load()
    stored, meta = provision_repo_from_github(
        github_url=body.github_url.strip(),
        display_name=body.display_name,
        git_ref=body.git_ref,
    )
    created = store.create(stored)
    return {"repo": created.model_dump(mode="json"), "setup": meta}


def patch_repo(repo_id: str, body: StoredRepoPatch) -> StoredRepo | None:
    store = get_repo_store()
    store.load()
    if body.repo_root is not None:
        resolve_allowed_path(body.repo_root, must_exist=True, is_dir=True)
    if body.profile_path is not None:
        resolve_allowed_path(body.profile_path, must_exist=True, is_dir=False)
    if body.backlog_path is not None:
        resolve_allowed_path(body.backlog_path, must_exist=False)
    if body.runs_log_path is not None:
        resolve_allowed_path(body.runs_log_path, must_exist=False)
    if body.governance_output_path is not None:
        resolve_allowed_path(body.governance_output_path, must_exist=False)
    if body.pattern_doc_paths is not None:
        for raw in body.pattern_doc_paths:
            p = (raw or "").strip()
            if p:
                resolve_allowed_path(p, must_exist=False)
    patch = body.model_dump(exclude_unset=True)
    for key in ("repo_root", "profile_path", "backlog_path", "runs_log_path"):
        if key in patch and patch[key] is not None:
            patch[key] = str(Path(patch[key]).expanduser().resolve())
    return store.update(repo_id, StoredRepoPatch.model_validate(patch))


def delete_repo(repo_id: str) -> bool:
    store = get_repo_store()
    store.load()
    ok = store.delete(repo_id)
    if ok:
        delete_workspace_if_present(repo_id)
    return ok

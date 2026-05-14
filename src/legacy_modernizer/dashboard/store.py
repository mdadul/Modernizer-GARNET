"""JSON-backed persistence for dashboard repos (single-node friendly)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from legacy_modernizer.dashboard.models import StoredRepo, StoredRepoPatch, _iso_now


def _data_dir() -> Path:
    raw = (os.environ.get("MODERNIZER_WEB_DATA") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return (Path.cwd() / ".modernizer").resolve()


def _store_path() -> Path:
    return _data_dir() / "web_repos.json"


def web_repos_catalog_path() -> Path:
    """Resolved path to the dashboard repo list JSON (for logs / health)."""
    return _store_path()


class RepoStore:
    """Thread-safe load/save of repo list."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._repos: dict[str, StoredRepo] = {}

    def load(self) -> None:
        path = _store_path()
        if not path.is_file():
            with self._lock:
                self._repos = {}
            return
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw) if raw.strip() else {}
        items = data.get("repos") or []
        with self._lock:
            self._repos = {r["id"]: StoredRepo.model_validate(r) for r in items}

    def save(self) -> None:
        path = _store_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            items = [r.model_dump(mode="json") for r in self._repos.values()]
        payload: dict[str, Any] = {"repos": items}
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def list(self) -> list[StoredRepo]:
        with self._lock:
            return list(self._repos.values())

    def get(self, repo_id: str) -> StoredRepo | None:
        with self._lock:
            return self._repos.get(repo_id)

    def create(self, repo: StoredRepo) -> StoredRepo:
        with self._lock:
            self._repos[repo.id] = repo
        self.save()
        return repo

    def update(self, repo_id: str, patch: StoredRepoPatch) -> StoredRepo | None:
        with self._lock:
            cur = self._repos.get(repo_id)
            if cur is None:
                return None
            data = cur.model_dump()
            upd = patch.model_dump(exclude_unset=True)
            for k, v in upd.items():
                data[k] = v
            data["updated_at"] = _iso_now()
            self._repos[repo_id] = StoredRepo.model_validate(data)
            out = self._repos[repo_id]
        self.save()
        return out

    def delete(self, repo_id: str) -> bool:
        with self._lock:
            if repo_id not in self._repos:
                return False
            del self._repos[repo_id]
        self.save()
        return True


_store_singleton: RepoStore | None = None


def get_repo_store() -> RepoStore:
    global _store_singleton
    if _store_singleton is None:
        _store_singleton = RepoStore()
        _store_singleton.load()
    return _store_singleton

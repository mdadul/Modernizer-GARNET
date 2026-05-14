"""FastAPI web server: health, path lock, thin wrappers around discover/worker."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from legacy_modernizer.main import create_app


def test_health() -> None:
    c = TestClient(create_app())
    r = c.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert "autonomous_scheduler_poll_seconds" in data
    assert "autonomous_repos_enabled" in data
    assert "autonomous_repos_busy" in data


def test_registry_lists_repos() -> None:
    root = Path(__file__).resolve().parents[1]
    reg = root / "data" / "registry.example.yaml"
    c = TestClient(create_app())
    r = c.get("/api/registry", params={"registry": str(reg)})
    assert r.status_code == 200
    data = r.json()
    assert "repos" in data
    assert isinstance(data["repos"], list)


def test_workspace_forbids_escape(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("MODERNIZER_WEB_ROOT", str(ws))
    c = TestClient(create_app())
    r = c.post(
        "/api/discover",
        json={
            "repo_root": "/tmp",
            "profile": str(ws / "nope.yaml"),
        },
    )
    assert r.status_code == 403


def test_discover_calls_pipeline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("MODERNIZER_WEB_ROOT", raising=False)
    repo = tmp_path / "repo"
    repo.mkdir()
    prof = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "profile_minimal.yaml"
    bl = tmp_path / "backlog.json"
    rl = tmp_path / "runs.jsonl"

    class Env:
        tasks = [1]

    def fake_discover(*_a: object, **_k: object) -> dict:
        return {"envelope": Env()}

    monkeypatch.setattr("legacy_modernizer.api.routes.worker.run_discover", fake_discover)

    c = TestClient(create_app())
    r = c.post(
        "/api/discover",
        json={
            "repo_root": str(repo),
            "profile": str(prof),
            "backlog": str(bl),
            "runs_log": str(rl),
            "dry_run": True,
        },
    )
    assert r.status_code == 200
    assert r.json()["tasks"] == 1

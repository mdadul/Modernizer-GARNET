"""Repo preflight (clean tree, fetch) — unit tests with mocked git."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.preflight import run_repo_preflight


def test_preflight_clean_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        calls.append(cmd)
        r = MagicMock()
        r.returncode = 0
        if "status" in cmd and "--porcelain" in cmd:
            r.stdout = ""
        else:
            r.stdout = ""
        r.stderr = ""
        return r

    monkeypatch.setattr("legacy_modernizer.services.preflight.subprocess.run", fake_run)
    prof = RepoProfile.model_validate(
        {"name": "t", "autonomy": {"git_fetch_before_pick": False}}
    )
    run_repo_preflight(tmp_path, prof)
    assert any("status" in c for c in calls)


def test_preflight_dirty_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        r = MagicMock()
        r.returncode = 0
        if "status" in cmd and "--porcelain" in cmd:
            r.stdout = " M file.txt\n"
        r.stderr = ""
        return r

    monkeypatch.setattr("legacy_modernizer.services.preflight.subprocess.run", fake_run)
    prof = RepoProfile.model_validate(
        {"name": "t", "autonomy": {"git_fetch_before_pick": False}}
    )
    with pytest.raises(RuntimeError, match="not clean"):
        run_repo_preflight(tmp_path, prof)


def test_preflight_skipped_when_disabled(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    called: list[str] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        called.append("run")
        r = MagicMock()
        r.returncode = 0
        r.stdout = r.stderr = ""
        return r

    monkeypatch.setattr("legacy_modernizer.services.preflight.subprocess.run", fake_run)
    prof = RepoProfile.model_validate(
        {"name": "t", "autonomy": {"preflight_enabled": False}}
    )
    run_repo_preflight(tmp_path, prof)
    assert not called

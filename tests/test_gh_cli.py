"""GitHub CLI helper tests."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from legacy_modernizer.integrations.gh_cli import gh_pr_create, git_push_origin


def test_git_push_origin_invokes_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        calls.append(cmd)
        r = MagicMock()
        r.returncode = 0
        r.stderr = ""
        r.stdout = ""
        return r

    monkeypatch.setattr("legacy_modernizer.integrations.gh_cli.subprocess.run", fake_run)
    git_push_origin(tmp_path, "feature-x")
    assert calls and "push" in calls[0] and "feature-x" in calls[0]


def test_gh_pr_create_parses_url(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    captured: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        captured.append(cmd)
        r = MagicMock()
        r.returncode = 0
        r.stderr = ""
        r.stdout = "https://github.com/o/r/pull/99\n"
        return r

    monkeypatch.setattr("legacy_modernizer.integrations.gh_cli.subprocess.run", fake_run)
    monkeypatch.setattr("legacy_modernizer.integrations.gh_cli.gh_available", lambda: True)
    url = gh_pr_create(
        tmp_path,
        "o",
        "r",
        head="br",
        base="main",
        title="t",
        body="b",
        labels=[],
        draft=True,
        reviewers=["alice", "bob"],
    )
    assert url == "https://github.com/o/r/pull/99"
    cmd = captured[0]
    assert "--draft" in cmd
    assert cmd.count("--reviewer") == 2
    assert "alice" in cmd and "bob" in cmd

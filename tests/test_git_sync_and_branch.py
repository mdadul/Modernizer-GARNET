"""Git base sync (command contract) and agent branch naming."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.graphs.agent_branch import format_agent_branch
from legacy_modernizer.integrations.github_client import git_sync_base_branch
from legacy_modernizer.profile import RepoProfile


def test_git_sync_base_branch_invokes_fetch_checkout_pull_ff_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    recorded: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        recorded.append(list(cmd))
        m = MagicMock()
        m.returncode = 0
        m.stdout = ""
        m.stderr = ""
        return m

    monkeypatch.setattr(
        "legacy_modernizer.integrations.github_client.subprocess.run",
        fake_run,
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    git_sync_base_branch(repo, remote="origin", base_branch="main", strategy="ff-only")

    root = str(repo.resolve())
    assert any(
        len(c) >= 5 and c[:4] == ["git", "-C", root, "fetch"] and c[4] == "origin" for c in recorded
    )
    assert any(
        len(c) >= 5 and c[:4] == ["git", "-C", root, "checkout"] and c[4] == "main"
        for c in recorded
    )
    assert any(
        len(c) >= 7
        and c[:4] == ["git", "-C", root, "pull"]
        and "--ff-only" in c
        and "origin" in c
        and "main" in c
        for c in recorded
    )


def test_format_agent_branch_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        "legacy_modernizer.graphs.agent_branch.git_branch_exists",
        lambda *_a, **_k: False,
    )
    prof = RepoProfile.model_validate(
        {
            "name": "stub",
            "language": "php",
            "patterns": [{"id": "x", "regex": "a", "priority": 1}],
        }
    )
    task = BacklogTask(
        task_id="abc123def456",
        status="queued",
        pattern_id="legacy/sql",
        findings=[],
    )
    b = format_agent_branch(prof, task, tmp_path)
    assert b == "agent-modernize-abc123def4"


def test_format_agent_branch_template(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        "legacy_modernizer.graphs.agent_branch.git_branch_exists",
        lambda *_a, **_k: False,
    )
    prof = RepoProfile.model_validate(
        {
            "name": "stub",
            "language": "php",
            "patterns": [{"id": "x", "regex": "a", "priority": 1}],
            "github": {
                "branch_name_template": (
                    "{prefix}/wk-{iso_week}/{pattern_slug}-{task_short}"
                ),
            },
        }
    )
    task = BacklogTask(
        task_id="taskid9999",
        status="queued",
        pattern_id="PAT/A",
        findings=[],
    )
    b = format_agent_branch(prof, task, tmp_path)
    assert b.startswith("agent-modernize-wk-")
    assert "pat-a" in b
    assert "taskid9999" in b

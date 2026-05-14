"""Slack + GitHub repository resolution tests."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from legacy_modernizer.backlog.models import BacklogTask, Finding
from legacy_modernizer.integrations.github_client import parse_github_repository
from legacy_modernizer.integrations.slack_client import notify_pr_created
from legacy_modernizer.profile import RepoProfile

FIXTURE_PROFILE = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"


def test_parse_github_repository_raises_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    prof = RepoProfile.load(FIXTURE_PROFILE)
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    prof = prof.model_copy(update={"github": prof.github.model_copy(update={"repository": ""})})
    with pytest.raises(ValueError, match="owner/repo"):
        parse_github_repository(prof)


def test_parse_github_repository_from_profile() -> None:
    prof = RepoProfile.load(FIXTURE_PROFILE)
    prof = prof.model_copy(
        update={"github": prof.github.model_copy(update={"repository": "acme/widget"})}
    )
    assert parse_github_repository(prof) == ("acme", "widget")


def test_parse_github_repository_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    prof = RepoProfile.load(FIXTURE_PROFILE)
    monkeypatch.setenv("GITHUB_REPOSITORY", "org/from-env")
    assert parse_github_repository(prof) == ("org", "from-env")


def test_parse_github_repository_profile_overrides_env(monkeypatch: pytest.MonkeyPatch) -> None:
    prof = RepoProfile.load(FIXTURE_PROFILE)
    prof = prof.model_copy(
        update={"github": prof.github.model_copy(update={"repository": "profile/wins"})}
    )
    monkeypatch.setenv("GITHUB_REPOSITORY", "env/ignored")
    assert parse_github_repository(prof) == ("profile", "wins")


def test_slack_skips_when_disabled() -> None:
    prof = RepoProfile.load(FIXTURE_PROFILE)
    task = BacklogTask(
        task_id="t1",
        pattern_id="p",
        findings=[
            Finding(
                id="1",
                file_path="a.php",
                line=1,
                pattern_id="p",
                snippet="x",
                snippet_hash="h",
            )
        ],
    )
    assert not notify_pr_created(
        prof, pr_url="https://github.com/a/b/pull/1", task=task, title="t", validation_ok=True
    )


def test_slack_posts_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    prof = RepoProfile.load(FIXTURE_PROFILE)
    prof = prof.model_copy(
        update={"slack": prof.slack.model_copy(update={"enabled": True, "notify_on_pr": True})}
    )
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/TEST/TEST/TEST")
    posted: dict[str, str] = {}

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        posted["url"] = url
        r = MagicMock()
        r.raise_for_status = MagicMock()
        return r

    monkeypatch.setattr("legacy_modernizer.integrations.slack_client.httpx.post", fake_post)
    task = BacklogTask(
        task_id="t1",
        pattern_id="p",
        findings=[
            Finding(
                id="1",
                file_path="a.php",
                line=1,
                pattern_id="p",
                snippet="x",
                snippet_hash="h",
            )
        ],
    )
    assert notify_pr_created(
        prof, pr_url="https://github.com/a/b/pull/1", task=task, title="t", validation_ok=True
    )
    assert posted.get("url", "").startswith("https://hooks.slack.com/")


def test_slack_posts_compare_link_when_branch_only(monkeypatch: pytest.MonkeyPatch) -> None:
    prof = RepoProfile.load(FIXTURE_PROFILE)
    prof = prof.model_copy(
        update={"slack": prof.slack.model_copy(update={"enabled": True, "notify_on_pr": True})}
    )
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/TEST/TEST/TEST")
    captured: dict[str, object] = {}

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        captured["json"] = kwargs.get("json")
        r = MagicMock()
        r.raise_for_status = MagicMock()
        return r

    monkeypatch.setattr("legacy_modernizer.integrations.slack_client.httpx.post", fake_post)
    task = BacklogTask(
        task_id="t1",
        pattern_id="p",
        findings=[
            Finding(
                id="1",
                file_path="a.php",
                line=1,
                pattern_id="p",
                snippet="x",
                snippet_hash="h",
            )
        ],
    )
    u = "https://github.com/a/b/compare/main...feature"
    assert notify_pr_created(
        prof,
        pr_url=None,
        branch_compare_url=u,
        task=task,
        title="t",
        validation_ok=True,
    )
    assert u in json.dumps(captured.get("json"))

"""Unit tests for GitHub URL import helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from legacy_modernizer.dashboard.services.github_setup import (
    detect_repo_language,
    parse_github_repo_url,
    provision_repo_from_github,
)


@pytest.mark.parametrize(
    ("raw", "owner", "repo"),
    [
        ("https://github.com/foo/bar", "foo", "bar"),
        ("https://github.com/foo/bar.git", "foo", "bar"),
        ("http://www.github.com/foo/bar/", "foo", "bar"),
        ("github.com/foo/bar", "foo", "bar"),
        ("git@github.com:foo/bar.git", "foo", "bar"),
    ],
)
def test_parse_github_urls(raw: str, owner: str, repo: str) -> None:
    assert parse_github_repo_url(raw) == (owner, repo)


def test_parse_github_rejects_empty() -> None:
    with pytest.raises(ValueError):
        parse_github_repo_url("   ")


def test_detect_repo_language_unknown(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# x", encoding="utf-8")
    assert detect_repo_language(tmp_path) == "unknown"


def test_detect_repo_language_pom(tmp_path: Path) -> None:
    (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
    assert detect_repo_language(tmp_path) == "jvm"


def test_provision_from_github_uses_mock_clone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import legacy_modernizer.dashboard.services.github_setup as gs

    monkeypatch.setenv("MODERNIZER_WEB_DATA", str(tmp_path))

    def fake_clone(_url: str, dest: Path, _branch: str | None) -> str:
        d = Path(dest)
        d.mkdir(parents=True, exist_ok=True)
        (d / "composer.json").write_text('{"name":"x"}', encoding="utf-8")
        (d / "a.php").write_text("<?php\n", encoding="utf-8")
        return "ok"

    monkeypatch.setattr(gs, "_run_git_clone", fake_clone)
    monkeypatch.setattr(gs, "_github_api_default_branch", lambda _o, _r: "main")

    stored, meta = provision_repo_from_github(
        github_url="https://github.com/acme/widget",
        display_name="Widget",
        git_ref=None,
    )
    assert stored.github_repository == "acme/widget"
    assert stored.name == "Widget"
    assert meta["detected_language"] == "php"
    assert Path(stored.profile_path).is_file()
    assert Path(stored.repo_root, "composer.json").is_file()

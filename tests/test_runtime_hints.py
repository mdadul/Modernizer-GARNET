"""Tests for composer.json PHP hint parsing."""

from __future__ import annotations

import json
from pathlib import Path

from legacy_modernizer.graphs.subagents.modernization_context import build_modernization_context
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.runtime_hints import composer_php_hint, extract_declared_php_version

EXAMPLE_PROFILE = Path(__file__).resolve().parent.parent / "data" / "profiles" / "example-php.yaml"


def test_composer_php_hint_require(tmp_path: Path) -> None:
    (tmp_path / "composer.json").write_text(
        json.dumps({"require": {"php": "^8.1"}}),
        encoding="utf-8",
    )
    h = composer_php_hint(tmp_path)
    assert "8.1" in h
    assert extract_declared_php_version(h) == "8.1"


def test_composer_php_hint_platform(tmp_path: Path) -> None:
    (tmp_path / "composer.json").write_text(
        json.dumps({"config": {"platform": {"php": "8.2.12"}}}),
        encoding="utf-8",
    )
    h = composer_php_hint(tmp_path)
    assert "8.2" in h


def test_build_modernization_context_includes_pattern(tmp_path: Path) -> None:
    prof = RepoProfile.load(EXAMPLE_PROFILE)
    text = build_modernization_context(prof, tmp_path, "legacy_mysql_api")
    assert "PDO" in text or "mysql" in text.lower()
    assert "Target PHP" in text


def test_build_modernization_context_appends_operator_docs(tmp_path: Path) -> None:
    prof = RepoProfile.load(EXAMPLE_PROFILE)
    (tmp_path / "AGENTS.md").write_text("# Team\nUse strict types.", encoding="utf-8")
    text = build_modernization_context(prof, tmp_path, "legacy_mysql_api", dry_run=False)
    assert "Repo operator skills" in text
    assert "strict types" in text

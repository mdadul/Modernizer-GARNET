"""Tests for LLM JSON extraction and engineer file-change sanitization."""

from __future__ import annotations

from pathlib import Path

from legacy_modernizer.graphs.json_response import parse_llm_json_object
from legacy_modernizer.graphs.subagents.engineer import sanitize_engineer_file_changes
from legacy_modernizer.profile import RepoProfile


def test_parse_llm_json_plain_object() -> None:
    assert parse_llm_json_object('  {"a": 1}  ') == {"a": 1}


def test_parse_llm_json_with_preamble() -> None:
    text = 'Here is the result:\n{"ok": true, "items": [1, 2]}\nThanks.'
    assert parse_llm_json_object(text) == {"ok": True, "items": [1, 2]}


def test_parse_llm_json_markdown_fence() -> None:
    text = "```json\n{\"x\": \"y\"}\n```"
    assert parse_llm_json_object(text) == {"x": "y"}


def test_parse_nested_braces_in_string() -> None:
    text = '{"inner": "{ not an object }"}'
    assert parse_llm_json_object(text) == {"inner": "{ not an object }"}


def test_parse_llm_json_invalid_returns_none() -> None:
    assert parse_llm_json_object("no json here") is None


def test_sanitize_dedupes_paths_last_wins(tmp_path: Path) -> None:
    repo = tmp_path
    profile = RepoProfile(name="t", language="php")
    changes, warns = sanitize_engineer_file_changes(
        [
            {"path": "a.php", "content": "v1"},
            {"path": "a.php", "content": "v2"},
        ],
        profile,
        repo,
        architect_files=[],
        finding_rel="a.php",
    )
    assert warns == []
    assert len(changes) == 1
    assert changes[0]["content"] == "v2"


def test_sanitize_rejects_parent_dir(tmp_path: Path) -> None:
    repo = tmp_path
    profile = RepoProfile(name="t", language="php")
    changes, warns = sanitize_engineer_file_changes(
        [{"path": "../outside.txt", "content": "x"}],
        profile,
        repo,
        architect_files=[],
        finding_rel=None,
    )
    assert changes == []
    assert any("unsafe_path" in w for w in warns)


def test_sanitize_architect_scope_when_subagents(tmp_path: Path) -> None:
    repo = tmp_path
    profile = RepoProfile(name="t", language="php", subagents={"enabled": True})
    changes, warns = sanitize_engineer_file_changes(
        [
            {"path": "allowed.php", "content": "ok"},
            {"path": "other.php", "content": "no"},
        ],
        profile,
        repo,
        architect_files=["allowed.php"],
        finding_rel="allowed.php",
        enforce_architect_paths=True,
    )
    assert len(changes) == 1
    assert changes[0]["path"] == "allowed.php"
    assert any("outside_architect_scope" in w for w in warns)

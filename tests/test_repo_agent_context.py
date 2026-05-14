"""Repo-local operator markdown discovery for LLM prompts."""

from __future__ import annotations

from pathlib import Path

import pytest

from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.repo_agent_context import (
    format_repo_operator_context_section,
    load_repo_operator_context,
)


def _profile(**kwargs: object) -> RepoProfile:
    base: dict[str, object] = {
        "name": "t",
        "language": "php",
        "patterns": [{"id": "p", "regex": "x"}],
    }
    base.update(kwargs)
    return RepoProfile.model_validate(base)


def test_load_finds_default_skill_glob(tmp_path: Path) -> None:
    (tmp_path / ".agents/skills/foo").mkdir(parents=True)
    (tmp_path / ".agents/skills/foo/SKILL.md").write_text(
        "# Foo skill\nPrefer PDO.", encoding="utf-8"
    )
    prof = _profile()
    load = load_repo_operator_context(tmp_path, prof, dry_run=False)
    assert len(load.excerpts) == 1
    rel, body = load.excerpts[0]
    assert rel.replace("\\", "/") == ".agents/skills/foo/SKILL.md"
    assert "Prefer PDO" in body
    section = format_repo_operator_context_section(prof, tmp_path, dry_run=False)
    assert "Repo operator skills" in section
    assert "Prefer PDO" in section


def test_skips_blocked_paths(tmp_path: Path) -> None:
    d = tmp_path / "credentials"
    d.mkdir()
    (d / "note.md").write_text("secret doc", encoding="utf-8")
    prof = _profile(repo_operator_context={"globs": ["credentials/**/*.md"], "max_files": 10})
    load = load_repo_operator_context(tmp_path, prof, dry_run=False)
    assert load.excerpts == []


def test_skips_binary(tmp_path: Path) -> None:
    (tmp_path / ".agents").mkdir()
    p = tmp_path / ".agents/binaryish.md"
    p.write_bytes(b"hello\x00world")
    prof = _profile(repo_operator_context={"globs": [".agents/**/*.md"]})
    load = load_repo_operator_context(tmp_path, prof, dry_run=False)
    assert load.excerpts == []


def test_dry_run_without_llm_returns_empty(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("# Agents\nRun tests.", encoding="utf-8")
    prof = _profile()
    assert format_repo_operator_context_section(prof, tmp_path, dry_run=True) == ""


def test_dry_run_with_llm_still_loads_smaller(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("x" * 20_000, encoding="utf-8")
    prof = _profile(subagents={"run_llm_in_dry_run": True})
    text = format_repo_operator_context_section(prof, tmp_path, dry_run=True)
    assert "AGENTS.md" in text
    assert len(text) < 12_000


def test_governance_prompt_receives_operator_block(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "AGENTS.md").write_text("## Ops\nAlways run phpstan.", encoding="utf-8")
    prof = _profile(
        bedrock={"region": "us-east-1", "model_id": "anthropic.claude-3-5-sonnet-20240620-v1:0"}
    )
    captured: dict[str, str] = {}

    def fake_text(_profile: RepoProfile, user: str, *, system_prompt: str) -> str:
        captured["user"] = user
        return (
            "# LLM governance\n\n## Executive summary\n\nok\n\n## Dos\n\n"
            + "- [ ] " * 30
            + "\n## Don'ts\n\n- [ ] y\n"
        )

    monkeypatch.setattr(
        "legacy_modernizer.graphs.agents.governance_agent.invoke_llm_text",
        fake_text,
    )
    from legacy_modernizer.graphs.agents.governance_agent import run_governance_markdown

    run_governance_markdown(prof, [], dry_run=False, force_template=False, repo_root=tmp_path)
    assert "Always run phpstan" in captured["user"]


def test_discovery_prompt_receives_operator_block(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "AGENTS.md").write_text("Prioritize security fixes.", encoding="utf-8")
    prof = _profile(
        bedrock={"region": "us-east-1", "model_id": "anthropic.claude-3-5-sonnet-20240620-v1:0"}
    )
    from legacy_modernizer.backlog.models import Finding
    from legacy_modernizer.graphs.agents.discovery_agent import refine_findings_with_llm

    f = Finding(
        id="a",
        file_path="x.php",
        line=1,
        pattern_id="p",
        snippet="s",
        snippet_hash="h",
    )
    captured: dict[str, str] = {}

    def fake_json(_profile: RepoProfile, user: str, *, system_prompt: str) -> dict[str, list[str]]:
        captured["user"] = user
        return {"finding_ids": ["a"]}

    monkeypatch.setattr(
        "legacy_modernizer.graphs.agents.discovery_agent.invoke_llm_json",
        fake_json,
    )
    refine_findings_with_llm(
        prof,
        [f],
        governance_path=None,
        repo_root=tmp_path,
        dry_run=False,
    )
    assert "Prioritize security" in captured["user"]

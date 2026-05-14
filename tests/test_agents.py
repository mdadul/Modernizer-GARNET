"""Discovery agent tests (mocked LLM in CI)."""

from __future__ import annotations

import pytest

from legacy_modernizer.backlog.models import Finding
from legacy_modernizer.graphs.agents.discovery_agent import refine_findings_with_llm
from legacy_modernizer.profile import RepoProfile


def _minimal_profile(**kwargs: object) -> RepoProfile:
    base = {
        "name": "t",
        "language": "php",
        "patterns": [{"id": "p", "regex": "a", "priority": 5}],
        "agents": {"discovery_llm_enabled": True},
    }
    base.update(kwargs)
    return RepoProfile.model_validate(base)


def test_discovery_refine_reorders(monkeypatch: pytest.MonkeyPatch) -> None:
    prof = _minimal_profile(
        bedrock={"region": "us-east-1", "model_id": "anthropic.claude-3-5-sonnet-20240620-v1:0"}
    )
    f1 = Finding(id="a", file_path="x.php", line=1, pattern_id="p", snippet="s", snippet_hash="h")
    f2 = Finding(id="b", file_path="x.php", line=2, pattern_id="p", snippet="t", snippet_hash="i")

    def fake_json(*_a: object, **_k: object) -> dict:
        return {"finding_ids": ["b", "a"]}

    monkeypatch.setattr(
        "legacy_modernizer.graphs.agents.discovery_agent.invoke_llm_json",
        fake_json,
    )
    out = refine_findings_with_llm(
        prof,
        [f1, f2],
        max_new_tasks=None,
        dry_run=False,
    )
    assert [x.id for x in out] == ["b", "a"]

"""Tests for IntentDiscoveryAgent."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from legacy_modernizer.backlog.models import Finding
from legacy_modernizer.graphs.agents.intent_discovery_agent import (
    _validate_finding,
    run_intent_discovery,
)
from legacy_modernizer.profile import RepoProfile

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "php_monolith"
PROFILE_MINIMAL = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"


def _make_profile(**overrides) -> RepoProfile:
    prof = RepoProfile.load(PROFILE_MINIMAL)
    for key, val in overrides.items():
        parts = key.split(".")
        if len(parts) == 2:
            section, field = parts
            section_obj = getattr(prof, section)
            updated = section_obj.model_copy(update={field: val})
            prof = prof.model_copy(update={section: updated})
        else:
            prof = prof.model_copy(update={key: val})
    return prof


# ---------------------------------------------------------------------------
# Agent logic
# ---------------------------------------------------------------------------


def test_no_guidance_produces_empty(caplog) -> None:
    from legacy_modernizer.graphs.discovery import _intent_discover_node

    prof = _make_profile()
    import logging

    with caplog.at_level(logging.WARNING, logger="legacy_modernizer"):
        with patch(
            "legacy_modernizer.graphs.agents.intent_discovery_agent.invoke_llm_json_with_middleware"
        ) as mock_llm:
            state = {
                "repo_root": str(FIXTURE_ROOT),
                "profile": prof,
                "analysis_guidance": "",
                "dry_run": False,
            }
            result_state = _intent_discover_node(state)

    assert result_state["findings"] == []
    mock_llm.assert_not_called()
    assert any("no analysis_guidance" in r.message for r in caplog.records)


def test_valid_findings_returned(tmp_path: Path) -> None:
    real_file = FIXTURE_ROOT / "src" / "legacy.php"
    # Use a file we know exists from the fixture
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    assert existing_files, "No PHP files in fixture"
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()

    prof = _make_profile()
    mock_result = {
        "findings": [
            {
                "file_path": rel,
                "line": 1,
                "description": "Class component — refactor",
                "rationale": "Uses legacy API",
                "severity": "warning",
            },
            {
                "file_path": rel,
                "line": 5,
                "description": "Another issue",
                "rationale": "reason",
                "severity": "info",
            },
        ]
    }
    with patch(
        "legacy_modernizer.graphs.agents.intent_discovery_agent.invoke_llm_json_with_middleware",
        return_value=mock_result,
    ):
        findings = run_intent_discovery(
            FIXTURE_ROOT, prof, guidance="Refactor legacy PHP", dry_run=False
        )

    assert len(findings) == 2
    assert all(isinstance(f, Finding) for f in findings)
    assert findings[0].pattern_id.startswith("intent:")


def test_findings_capped(tmp_path: Path) -> None:
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    assert existing_files
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()

    prof = _make_profile(**{"guardrails.intent_discovery_max_tasks": 3})
    raw_findings = [
        {"file_path": rel, "line": i, "description": f"issue {i}", "rationale": "r", "severity": "warning"}
        for i in range(1, 26)
    ]
    with patch(
        "legacy_modernizer.graphs.agents.intent_discovery_agent.invoke_llm_json_with_middleware",
        return_value={"findings": raw_findings},
    ):
        findings = run_intent_discovery(
            FIXTURE_ROOT, prof, guidance="Find legacy code", dry_run=False
        )

    assert len(findings) == 3


def test_tool_call_cap_passed_through() -> None:
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()

    prof = _make_profile(**{"guardrails.intent_discovery_max_tool_calls": 5})
    with patch(
        "legacy_modernizer.graphs.agents.intent_discovery_agent.invoke_llm_json_with_middleware",
        return_value={"findings": []},
    ) as mock_llm:
        run_intent_discovery(FIXTURE_ROOT, prof, guidance="Find code", dry_run=False)

    _, kwargs = mock_llm.call_args
    assert kwargs.get("max_rounds") == 5


def test_dry_run_skips_bedrock() -> None:
    prof = _make_profile(**{"subagents.run_llm_in_dry_run": False})
    with patch(
        "legacy_modernizer.graphs.agents.intent_discovery_agent.invoke_llm_json_with_middleware"
    ) as mock_llm:
        result = run_intent_discovery(
            FIXTURE_ROOT, prof, guidance="Find legacy", dry_run=True
        )

    assert result == []
    mock_llm.assert_not_called()


def test_dry_run_with_flag_calls_bedrock() -> None:
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()

    prof = _make_profile(**{"subagents.run_llm_in_dry_run": True})
    with patch(
        "legacy_modernizer.graphs.agents.intent_discovery_agent.invoke_llm_json_with_middleware",
        return_value={"findings": []},
    ) as mock_llm:
        run_intent_discovery(FIXTURE_ROOT, prof, guidance="Find legacy", dry_run=True)

    mock_llm.assert_called_once()


# ---------------------------------------------------------------------------
# Finding validation
# ---------------------------------------------------------------------------


def test_invalid_path_rejected(caplog) -> None:
    prof = _make_profile()
    import logging

    with caplog.at_level(logging.WARNING, logger="legacy_modernizer"):
        result = _validate_finding(
            FIXTURE_ROOT,
            "some goal",
            {"file_path": "src/nonexistent_xyz.php", "line": 1, "description": "x", "rationale": "r", "severity": "warning"},
        )

    assert result is None
    assert any("does not exist" in r.message for r in caplog.records)


def test_path_traversal_rejected(caplog, tmp_path: Path) -> None:
    import logging

    with caplog.at_level(logging.WARNING, logger="legacy_modernizer"):
        result = _validate_finding(
            FIXTURE_ROOT,
            "some goal",
            {"file_path": "../../etc/passwd", "line": 1, "description": "x", "rationale": "r", "severity": "warning"},
        )

    assert result is None
    assert any(
        "does not exist" in r.message or "path traversal" in r.message
        for r in caplog.records
    )


def test_empty_file_path_rejected() -> None:
    result = _validate_finding(
        FIXTURE_ROOT,
        "some goal",
        {"file_path": "", "line": 1, "description": "x", "rationale": "r", "severity": "warning"},
    )
    assert result is None


def test_line_normalised() -> None:
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()

    result = _validate_finding(
        FIXTURE_ROOT,
        "some goal",
        {"file_path": rel, "line": -5, "description": "x", "rationale": "r", "severity": "warning"},
    )
    assert result is not None
    assert result.line == 1


def test_pattern_id_slug() -> None:
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()

    result = _validate_finding(
        FIXTURE_ROOT,
        "Refactor React class components!",
        {"file_path": rel, "line": 1, "description": "x", "rationale": "r", "severity": "warning"},
    )
    assert result is not None
    assert result.pattern_id == "intent:refactor_react_class_components"


def test_snippet_truncated() -> None:
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()
    long_desc = "x" * 300

    result = _validate_finding(
        FIXTURE_ROOT,
        "some goal",
        {"file_path": rel, "line": 1, "description": long_desc, "rationale": "r", "severity": "warning"},
    )
    assert result is not None
    assert len(result.snippet) == 240


# ---------------------------------------------------------------------------
# Profile defaults
# ---------------------------------------------------------------------------


def test_profile_defaults() -> None:
    prof = RepoProfile.load(PROFILE_MINIMAL)
    assert prof.guardrails.intent_discovery_max_tasks == 20
    assert prof.guardrails.intent_discovery_max_tool_calls == 30


# ---------------------------------------------------------------------------
# Pattern removal checks
# ---------------------------------------------------------------------------


def test_pattern_spec_removed() -> None:
    import importlib

    import legacy_modernizer.profile as profile_mod

    assert not hasattr(profile_mod, "PatternSpec"), "PatternSpec should be removed from profile"


def test_prioritizer_no_pmap() -> None:
    from legacy_modernizer.backlog.models import Finding
    from legacy_modernizer.services.prioritizer import findings_to_tasks

    prof = RepoProfile.load(PROFILE_MINIMAL)
    findings = [
        Finding(
            id="abc",
            file_path="x.php",
            line=1,
            pattern_id="intent:test_goal",
            snippet="some code",
            snippet_hash="h1",
        )
    ]
    tasks = findings_to_tasks(findings, prof)
    assert len(tasks) == 1
    assert tasks[0].priority == 100


def test_modernization_context_no_pattern_id() -> None:
    from legacy_modernizer.graphs.subagents.modernization_context import build_modernization_context

    prof = RepoProfile.load(PROFILE_MINIMAL)
    ctx = build_modernization_context(prof, FIXTURE_ROOT)
    assert isinstance(ctx, str)
    assert len(ctx) > 0


def test_profile_with_patterns_block_loads_cleanly(tmp_path: Path) -> None:
    yaml_content = """
name: compat-test
language: php
patterns:
  - id: old_pattern
    regex: "foo"
    description: old
"""
    path = tmp_path / "profile.yaml"
    path.write_text(yaml_content, encoding="utf-8")
    prof = RepoProfile.load(path)
    assert prof.name == "compat-test"
    assert not hasattr(prof, "patterns") or not prof.__dict__.get("patterns")

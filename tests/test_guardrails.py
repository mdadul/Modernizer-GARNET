"""Guardrails: path policy, truncation, redaction."""

from __future__ import annotations

from pathlib import Path

import pytest

from legacy_modernizer.core.exceptions import GuardrailError
from legacy_modernizer.profile import GuardrailsConfig, RepoProfile
from legacy_modernizer.services.guardrails import (
    assert_write_path_allowed,
    clamp_text,
    read_repo_file_bounded,
    redact_secrets_in_text,
)
from legacy_modernizer.tools import read_repo_file_for_agent


def test_clamp_text_adds_marker() -> None:
    s = "x" * 100
    out = clamp_text(s, max_chars=50)
    assert len(out) == 50
    assert "truncated" in out

    s2 = "y" * 500
    out2 = clamp_text(s2, max_chars=120)
    assert len(out2) == 120
    assert "guardrails.max_llm_user_chars" in out2


def test_redact_aws_like_key() -> None:
    t = "key=AKIA0123456789ABCDEF"
    assert "AKIA" not in redact_secrets_in_text(t)


def test_assert_write_blocks_traversal() -> None:
    cfg = GuardrailsConfig()
    with pytest.raises(GuardrailError):
        assert_write_path_allowed("../etc/passwd", cfg)


def test_assert_write_blocks_env() -> None:
    cfg = GuardrailsConfig()
    with pytest.raises(GuardrailError):
        assert_write_path_allowed("config/.env.local", cfg)


def test_read_repo_file_bounded(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "ok.txt").write_text("hello", encoding="utf-8")
    prof = RepoProfile.model_validate(
        {
            "name": "t",
            "language": "php",
            "patterns": [{"id": "p", "regex": "a"}],
        }
    )
    text = read_repo_file_bounded(
        root,
        "ok.txt",
        100,
        guardrails=prof.guardrails,
    )
    assert text == "hello"


def test_read_repo_file_bounded_rejects_escape(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    prof = RepoProfile.model_validate(
        {
            "name": "t",
            "language": "php",
            "patterns": [{"id": "p", "regex": "a"}],
        }
    )
    # Symlink or .. — use relative that resolves outside
    (root / "link").symlink_to(outside)
    with pytest.raises(GuardrailError):
        read_repo_file_bounded(
            root,
            "link",
            100,
            guardrails=prof.guardrails,
        )


def test_read_repo_file_for_agent_wrapper(tmp_path: Path) -> None:
    root = tmp_path / "r"
    root.mkdir()
    (root / "a.php").write_text("<?php", encoding="utf-8")
    prof = RepoProfile.model_validate(
        {
            "name": "t",
            "language": "php",
            "patterns": [{"id": "p", "regex": "a"}],
        }
    )
    assert read_repo_file_for_agent(prof, root, "a.php").startswith("<?php")

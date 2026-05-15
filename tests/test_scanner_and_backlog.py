"""Backlog merge tests and discovery integration tests (LLM-driven)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from legacy_modernizer.backlog.json_store import JsonBacklogStore, stable_task_key
from legacy_modernizer.backlog.models import BacklogTask, Finding
from legacy_modernizer.graphs.discovery import run_discover
from legacy_modernizer.graphs.worker import run_worker
from legacy_modernizer.profile import RepoProfile

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "php_monolith"
PROFILE_MINIMAL = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"


def test_merge_preserves_done_status(tmp_path: Path) -> None:
    path = tmp_path / "backlog.json"
    store = JsonBacklogStore(path)
    done_task = BacklogTask(
        task_id="abc",
        status="done",
        findings=[
            Finding(
                id="abc",
                file_path="x.php",
                line=1,
                pattern_id="p",
                snippet="x",
                snippet_hash="h",
            )
        ],
    )
    store.save(store.merge_tasks([done_task], stable_task_key))
    incoming = [
        BacklogTask(
            task_id="abc",
            status="queued",
            findings=[
                Finding(
                    id="abc",
                    file_path="x.php",
                    line=1,
                    pattern_id="p",
                    snippet="changed",
                    snippet_hash="h2",
                )
            ],
        )
    ]
    merged = store.merge_tasks(incoming, stable_task_key)
    assert merged.tasks[0].status == "done"


def test_discover_integration_no_guidance(tmp_path: Path) -> None:
    profile = RepoProfile.load(PROFILE_MINIMAL)
    backlog = tmp_path / "backlog.json"
    runs = tmp_path / "runs.jsonl"
    out = run_discover(FIXTURE_ROOT, profile, backlog, runs, analysis_guidance="")
    env = out["envelope"]
    assert len(env.tasks) == 0
    data = json.loads(backlog.read_text(encoding="utf-8"))
    assert "tasks" in data


def test_discover_integration_with_guidance(tmp_path: Path) -> None:
    profile = RepoProfile.load(PROFILE_MINIMAL)
    backlog = tmp_path / "backlog.json"
    runs = tmp_path / "runs.jsonl"
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()
    mock_findings = {
        "findings": [
            {
                "file_path": rel,
                "line": 1,
                "description": "Legacy PHP found",
                "rationale": "Uses mysql_*",
                "severity": "warning",
            }
        ]
    }
    with patch(
        "legacy_modernizer.graphs.agents.intent_discovery_agent.invoke_llm_json_with_middleware",
        return_value=mock_findings,
    ):
        out = run_discover(
            FIXTURE_ROOT,
            profile,
            backlog,
            runs,
            analysis_guidance="Refactor legacy PHP mysql_* calls",
        )
    env = out["envelope"]
    assert len(env.tasks) >= 1
    assert env.tasks[0].pattern_id.startswith("intent:")


def test_no_scan_node_in_graph() -> None:
    from legacy_modernizer.graphs.discovery import build_discover_graph

    graph = build_discover_graph()
    node_names = list(graph.nodes)
    assert "scan" not in node_names
    assert "intent_discover" in node_names


def test_worker_dry_run_go_path(tmp_path: Path) -> None:
    profile = RepoProfile.load(PROFILE_MINIMAL)
    backlog = tmp_path / "backlog.json"
    runs = tmp_path / "runs.jsonl"
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()
    mock_findings = {
        "findings": [
            {
                "file_path": rel,
                "line": 1,
                "description": "Legacy PHP found",
                "rationale": "Uses mysql_*",
                "severity": "warning",
            }
        ]
    }
    with patch(
        "legacy_modernizer.graphs.agents.intent_discovery_agent.invoke_llm_json_with_middleware",
        return_value=mock_findings,
    ):
        run_discover(
            FIXTURE_ROOT, profile, backlog, runs, analysis_guidance="Refactor legacy PHP"
        )
    results = run_worker(FIXTURE_ROOT, profile, backlog, runs, dry_run=True, max_tasks=1)
    assert results
    assert results[0].get("final_outcome") == "dry_run_go_path"
    assert runs.exists()
    lines = runs.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) >= 1


def test_worker_dry_run_subagents_disabled_engineer_only(tmp_path: Path) -> None:
    profile = RepoProfile.load(PROFILE_MINIMAL)
    profile = profile.model_copy(
        update={"subagents": profile.subagents.model_copy(update={"enabled": False})}
    )
    backlog = tmp_path / "backlog2.json"
    runs = tmp_path / "runs2.jsonl"
    existing_files = list(FIXTURE_ROOT.rglob("*.php"))
    rel = existing_files[0].relative_to(FIXTURE_ROOT).as_posix()
    mock_findings = {
        "findings": [
            {
                "file_path": rel,
                "line": 1,
                "description": "Legacy PHP",
                "rationale": "Uses mysql_*",
                "severity": "warning",
            }
        ]
    }
    with patch(
        "legacy_modernizer.graphs.agents.intent_discovery_agent.invoke_llm_json_with_middleware",
        return_value=mock_findings,
    ):
        run_discover(
            FIXTURE_ROOT, profile, backlog, runs, analysis_guidance="Refactor legacy PHP"
        )
    results = run_worker(FIXTURE_ROOT, profile, backlog, runs, dry_run=True, max_tasks=1)
    assert results[0].get("final_outcome") == "dry_run_go_path"

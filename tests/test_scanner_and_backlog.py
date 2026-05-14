"""Scanner and backlog merge tests."""

from __future__ import annotations

import json
from pathlib import Path

from legacy_modernizer.backlog.json_store import JsonBacklogStore, stable_task_key
from legacy_modernizer.backlog.models import BacklogTask, Finding
from legacy_modernizer.graphs.discovery import run_discover
from legacy_modernizer.graphs.worker import run_worker
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.scanner import scan_repo

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "php_monolith"
PROFILE_MINIMAL = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"


def test_scanner_finds_mysql_pattern() -> None:
    profile = RepoProfile.load(PROFILE_MINIMAL)
    findings = scan_repo(FIXTURE_ROOT, profile)
    assert len(findings) >= 1
    assert findings[0].pattern_id == "legacy_mysql_api"
    assert "mysql_connect" in findings[0].snippet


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


def test_discover_integration(tmp_path: Path) -> None:
    profile = RepoProfile.load(PROFILE_MINIMAL)
    backlog = tmp_path / "backlog.json"
    runs = tmp_path / "runs.jsonl"
    out = run_discover(FIXTURE_ROOT, profile, backlog, runs)
    env = out["envelope"]
    assert len(env.tasks) >= 1
    data = json.loads(backlog.read_text(encoding="utf-8"))
    assert "tasks" in data


def test_worker_dry_run_go_path(tmp_path: Path) -> None:
    profile = RepoProfile.load(PROFILE_MINIMAL)
    backlog = tmp_path / "backlog.json"
    runs = tmp_path / "runs.jsonl"
    run_discover(FIXTURE_ROOT, profile, backlog, runs)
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
    run_discover(FIXTURE_ROOT, profile, backlog, runs)
    results = run_worker(FIXTURE_ROOT, profile, backlog, runs, dry_run=True, max_tasks=1)
    assert results[0].get("final_outcome") == "dry_run_go_path"

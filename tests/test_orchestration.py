"""Unit tests for dashboard orchestration quotas."""

from __future__ import annotations

from pathlib import Path

import legacy_modernizer.services.orchestration as orch
from legacy_modernizer.schemas.agent import AgentJobStartBody
from legacy_modernizer.schemas.repo import StoredRepo
from legacy_modernizer.services.orchestration import (
    decide_autonomous_job,
    effective_limits,
    quota_allows_start,
    utc_day_key,
)
from legacy_modernizer.profile import RepoProfile


def test_effective_limits_prefers_stored_override(tmp_path: Path) -> None:
    prof = RepoProfile.model_validate(
        {
            "name": "t",
            "orchestration": {"max_discover_runs_per_day": 5},
        }
    )
    stored = StoredRepo(
        name="x",
        repo_root=str(tmp_path),
        profile_path=str(tmp_path / "p.yaml"),
        agent_orchestration_max_discover_per_day=2,
    )
    lim = effective_limits(stored, prof)
    assert lim.max_discover_runs_per_day == 2


def test_quota_blocks_discover_day(tmp_path: Path) -> None:
    prof = RepoProfile.model_validate(
        {"name": "t", "orchestration": {"max_discover_runs_per_day": 1}}
    )
    stored = StoredRepo(
        name="x",
        repo_root=str(tmp_path),
        profile_path=str(tmp_path / "p.yaml"),
        agent_quota_day_utc=utc_day_key(),
        agent_quota_discover_day=1,
        agent_quota_discover_week=0,
    )
    body = AgentJobStartBody(kind="discover", dry_run=False)
    ok, reason = quota_allows_start(stored, prof, body)
    assert ok is False
    assert reason == "discover_day_quota"


def test_decide_autonomous_prefers_worker_when_queued(tmp_path: Path, monkeypatch) -> None:
    prof = RepoProfile.model_validate({"name": "t"})
    stored = StoredRepo(name="x", repo_root=str(tmp_path), profile_path=str(tmp_path / "p.yaml"))

    def fake_count(_b: Path, _r: Path) -> int:
        return 3

    monkeypatch.setattr(orch, "count_queued_tasks", fake_count)
    bp = tmp_path / "b.json"
    rp = tmp_path / "r.jsonl"
    bp.write_text('{"tasks":[]}', encoding="utf-8")
    rp.write_text("", encoding="utf-8")
    job = decide_autonomous_job(stored, prof, bp, rp)
    assert job is not None
    assert job.kind == "run_cycle"
    assert job.skip_discover is True

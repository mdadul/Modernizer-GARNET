"""Dashboard repos + SSE analysis stream."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.dashboard.services.backlog_board import kanban_column
from legacy_modernizer.web_server import create_app


def _reset_dashboard_store() -> None:
    import legacy_modernizer.dashboard.store as st

    st._store_singleton = None


@pytest.fixture
def dash_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("MODERNIZER_WEB_DATA", str(tmp_path))
    _reset_dashboard_store()
    client = TestClient(create_app())
    yield client
    _reset_dashboard_store()


def test_dashboard_repos_crud(dash_client: TestClient, tmp_path: Path) -> None:
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    prof_src = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"
    prof = tmp_path / "profile.yaml"
    shutil.copyfile(prof_src, prof)

    r = dash_client.post(
        "/api/dashboard/repos",
        json={
            "name": "Fixture repo",
            "repo_root": str(repo_dir),
            "profile_path": str(prof),
        },
    )
    assert r.status_code == 200
    rid = r.json()["repo"]["id"]

    r2 = dash_client.get("/api/dashboard/repos")
    assert r2.status_code == 200
    assert len(r2.json()["repos"]) == 1

    r3 = dash_client.patch(
        f"/api/dashboard/repos/{rid}",
        json={
            "analysis_guidance": "Legacy: raw SQL\nModern: ORM",
            "pattern_intents": [],
        },
    )
    assert r3.status_code == 200
    assert "raw SQL" in r3.json()["repo"]["analysis_guidance"]

    r4 = dash_client.delete(f"/api/dashboard/repos/{rid}")
    assert r4.status_code == 200
    r5 = dash_client.get("/api/dashboard/repos")
    assert r5.json()["repos"] == []


def test_get_repo_by_id(dash_client: TestClient, tmp_path: Path) -> None:
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    prof_src = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"
    prof = tmp_path / "profile.yaml"
    shutil.copyfile(prof_src, prof)

    r = dash_client.post(
        "/api/dashboard/repos",
        json={"name": "One", "repo_root": str(repo_dir), "profile_path": str(prof)},
    )
    rid = r.json()["repo"]["id"]

    g = dash_client.get(f"/api/dashboard/repos/{rid}")
    assert g.status_code == 200
    assert g.json()["repo"]["id"] == rid

    g404 = dash_client.get("/api/dashboard/repos/deadbeefdeadbeefdeadbeefdeadbeef")
    assert g404.status_code == 404


def test_analyze_stream_includes_done(
    dash_client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    prof_src = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"
    prof = tmp_path / "profile.yaml"
    shutil.copyfile(prof_src, prof)

    class _Env:
        tasks: list = []

    def _fake_discover(*_a: object, **_k: object) -> dict:
        return {"envelope": _Env()}

    monkeypatch.setattr(
        "legacy_modernizer.dashboard.services.repo_analysis.run_discover",
        _fake_discover,
    )

    r = dash_client.post(
        "/api/dashboard/repos",
        json={"name": "S", "repo_root": str(repo_dir), "profile_path": str(prof)},
    )
    rid = r.json()["repo"]["id"]

    with dash_client.stream(
        "GET",
        f"/api/dashboard/repos/{rid}/analyze-stream",
        params={"dry_run": "true"},
    ) as resp:
        assert resp.status_code == 200
        body = resp.read().decode("utf-8")

    assert "data:" in body
    assert "done" in body
    assert "Discovery" in body or "thought" in body


def test_analyze_stream_streams_operator_guidance(
    dash_client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    prof_src = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"
    prof = tmp_path / "profile.yaml"
    shutil.copyfile(prof_src, prof)

    def _fake_discover(*_a: object, **_k: object) -> dict:
        class _Env:
            tasks: list = []

        return {"envelope": _Env()}

    monkeypatch.setattr(
        "legacy_modernizer.dashboard.services.repo_analysis.run_discover",
        _fake_discover,
    )

    r = dash_client.post(
        "/api/dashboard/repos",
        json={"name": "S", "repo_root": str(repo_dir), "profile_path": str(prof)},
    )
    rid = r.json()["repo"]["id"]
    marker = "UNIQUE_GUIDANCE_MARKER_zz42"
    rp = dash_client.patch(
        f"/api/dashboard/repos/{rid}",
        json={"analysis_guidance": marker, "pattern_intents": []},
    )
    assert rp.status_code == 200

    with dash_client.stream(
        "GET",
        f"/api/dashboard/repos/{rid}/analyze-stream",
        params={"dry_run": "true"},
    ) as resp:
        assert resp.status_code == 200
        body = resp.read().decode("utf-8")

    assert marker in body
    assert "Operator guidance" in body


def test_api_from_github_import_mocked(
    dash_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import legacy_modernizer.dashboard.services.github_setup as gs

    def fake_clone(_url: str, dest: Path, _branch: str | None) -> str:
        d = Path(dest)
        d.mkdir(parents=True, exist_ok=True)
        (d / "package.json").write_text('{"name":"x"}', encoding="utf-8")
        (d / "README.md").write_text("x", encoding="utf-8")
        return "ok"

    monkeypatch.setattr(gs, "_run_git_clone", fake_clone)
    monkeypatch.setattr(gs, "_github_api_default_branch", lambda _o, _r: "main")

    r = dash_client.post(
        "/api/dashboard/repos/from-github",
        json={"github_url": "https://github.com/acme/lib", "display_name": "Lib"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["repo"]["github_repository"] == "acme/lib"
    assert data["repo"]["name"] == "Lib"
    assert data["setup"]["detected_language"] == "javascript"


def test_analyze_jobs_post_and_poll_complete(
    dash_client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    prof_src = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"
    prof = tmp_path / "profile.yaml"
    shutil.copyfile(prof_src, prof)

    def _fake_discover(*_a: object, **_k: object) -> dict:
        class _Env:
            tasks: list = []

        return {"envelope": _Env()}

    monkeypatch.setattr(
        "legacy_modernizer.dashboard.services.repo_analysis.run_discover",
        _fake_discover,
    )

    r = dash_client.post(
        "/api/dashboard/repos",
        json={"name": "Job test", "repo_root": str(repo_dir), "profile_path": str(prof)},
    )
    assert r.status_code == 200
    rid = r.json()["repo"]["id"]

    j = dash_client.post(f"/api/dashboard/repos/{rid}/analyze-jobs?dry_run=true")
    assert j.status_code == 200
    body = j.json()
    assert "job_id" in body
    assert "/analyze-jobs/" in body["stream_url"]

    deadline = time.time() + 5.0
    status = ""
    while time.time() < deadline:
        st = dash_client.get(f"/api/dashboard/repos/{rid}/analyze-jobs/{body['job_id']}")
        assert st.status_code == 200
        status = st.json()["status"]
        if status in ("completed", "failed"):
            break
        time.sleep(0.02)

    assert status == "completed"


def test_kanban_column_mapping() -> None:
    assert kanban_column(BacklogTask(task_id="q", status="queued")) == "todo"
    assert kanban_column(BacklogTask(task_id="d", status="in_progress")) == "doing"
    assert kanban_column(
        BacklogTask(
            task_id="r",
            status="in_progress",
            pr_url="https://github.com/a/b/pull/1",
        )
    ) == "review"
    assert kanban_column(BacklogTask(task_id="x", status="done")) == "done"
    assert kanban_column(BacklogTask(task_id="b", status="blocked")) == "attention"
    assert kanban_column(BacklogTask(task_id="e", status="error")) == "attention"


def test_backlog_board_endpoint(dash_client: TestClient, tmp_path: Path) -> None:
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    prof_src = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"
    prof = tmp_path / "profile.yaml"
    shutil.copyfile(prof_src, prof)
    backlog_file = tmp_path / "backlog.json"
    backlog_file.write_text(
        json.dumps(
            {
                "version": 1,
                "updated_at": "2026-05-01T12:00:00+00:00",
                "tasks": [
                    {"task_id": "a" * 32, "status": "queued", "pattern_id": "p1"},
                    {"task_id": "b" * 32, "status": "in_progress", "pattern_id": "p2"},
                    {
                        "task_id": "c" * 32,
                        "status": "in_progress",
                        "pattern_id": "p3",
                        "pr_url": "https://github.com/x/y/pull/9",
                    },
                    {"task_id": "d" * 32, "status": "done", "pattern_id": "p4"},
                    {"task_id": "e" * 32, "status": "error", "pattern_id": "p5", "last_error": "x"},
                ],
            }
        ),
        encoding="utf-8",
    )

    r = dash_client.post(
        "/api/dashboard/repos",
        json={
            "name": "Board repo",
            "repo_root": str(repo_dir),
            "profile_path": str(prof),
            "backlog_path": str(backlog_file),
            "runs_log_path": str(tmp_path / "runs.jsonl"),
        },
    )
    assert r.status_code == 200
    rid = r.json()["repo"]["id"]

    g = dash_client.get(f"/api/dashboard/repos/{rid}/backlog-board")
    assert g.status_code == 200
    data = g.json()
    assert data["hint"] == ""
    assert data["runs_log_path"].endswith("runs.jsonl")
    assert data["updated_at"] == "2026-05-01T12:00:00+00:00"
    by_id = {t["task_id"]: t["kanban_column"] for t in data["tasks"]}
    assert by_id["a" * 32] == "todo"
    assert by_id["b" * 32] == "doing"
    assert by_id["c" * 32] == "review"
    assert by_id["d" * 32] == "done"
    assert by_id["e" * 32] == "attention"


def test_backlog_board_empty_when_no_file(dash_client: TestClient, tmp_path: Path) -> None:
    repo_dir = tmp_path / "repo2"
    repo_dir.mkdir()
    prof_src = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"
    prof = tmp_path / "profile2.yaml"
    shutil.copyfile(prof_src, prof)
    missing = tmp_path / "nope_backlog.json"
    r = dash_client.post(
        "/api/dashboard/repos",
        json={
            "name": "Empty board",
            "repo_root": str(repo_dir),
            "profile_path": str(prof),
            "backlog_path": str(missing),
        },
    )
    assert r.status_code == 200
    rid = r.json()["repo"]["id"]
    g = dash_client.get(f"/api/dashboard/repos/{rid}/backlog-board")
    assert g.status_code == 200
    assert g.json()["tasks"] == []
    assert "No backlog file" in g.json()["hint"]


def test_backlog_board_404_unknown_repo(dash_client: TestClient) -> None:
    r = dash_client.get("/api/dashboard/repos/deadbeefdeadbeefdeadbeefdeadbeef/backlog-board")
    assert r.status_code == 404


def test_backlog_task_detail_endpoint(dash_client: TestClient, tmp_path: Path) -> None:
    repo_dir = tmp_path / "repo_td"
    repo_dir.mkdir()
    prof_src = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"
    prof = tmp_path / "profile_td.yaml"
    shutil.copyfile(prof_src, prof)
    backlog_file = tmp_path / "backlog_td.json"
    tid = "f" * 32
    backlog_file.write_text(
        json.dumps(
            {
                "version": 1,
                "updated_at": "2026-05-02T12:00:00+00:00",
                "tasks": [
                    {
                        "task_id": tid,
                        "status": "in_progress",
                        "pattern_id": "sql-injection",
                        "priority": 10,
                        "findings": [
                            {
                                "id": "fid1",
                                "file_path": "src/db.php",
                                "line": 42,
                                "pattern_id": "sql-injection",
                                "snippet": "$q = 'SELECT ...'",
                                "snippet_hash": "abc",
                                "severity": "high",
                            }
                        ],
                        "meta": {"claimed_at": "2026-05-02T11:00:00+00:00"},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    runs_file = tmp_path / "runs_td.jsonl"
    runs_file.write_text(
        json.dumps(
            {
                "run_id": "run-1",
                "task_id": tid,
                "started_at": "2026-05-02T11:05:00+00:00",
                "outcome": "dry_run_go_path",
                "pr_url": None,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    r = dash_client.post(
        "/api/dashboard/repos",
        json={
            "name": "Detail repo",
            "repo_root": str(repo_dir),
            "profile_path": str(prof),
            "backlog_path": str(backlog_file),
            "runs_log_path": str(runs_file),
        },
    )
    assert r.status_code == 200
    rid = r.json()["repo"]["id"]

    d = dash_client.get(f"/api/dashboard/repos/{rid}/backlog-tasks/{tid}")
    assert d.status_code == 200
    body = d.json()
    assert body["task"]["task_id"] == tid
    assert body["task"]["findings"][0]["file_path"] == "src/db.php"
    assert body["task"]["meta"]["claimed_at"].startswith("2026-05-02")
    assert len(body["worker_runs"]) == 1
    assert body["worker_runs"][0]["outcome"] == "dry_run_go_path"
    assert Path(body["runs_log_path"]).name == "runs_td.jsonl"

    missing = dash_client.get(f"/api/dashboard/repos/{rid}/backlog-tasks/{'0' * 32}")
    assert missing.status_code == 404


def test_recover_stale_endpoint(dash_client: TestClient, tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    from legacy_modernizer.backlog.models import BacklogEnvelope, BacklogTask, Finding

    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    prof_src = Path(__file__).resolve().parent / "fixtures" / "profile_minimal.yaml"
    prof = tmp_path / "profile.yaml"
    shutil.copyfile(prof_src, prof)

    backlog_dir = repo_dir / "data" / "processed"
    backlog_dir.mkdir(parents=True)
    backlog_path = backlog_dir / "backlog.json"
    claimed = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    f = Finding(
        id="f1",
        file_path="a.php",
        line=1,
        pattern_id="legacy_mysql_api",
        snippet="x",
        snippet_hash="h",
        severity="warning",
    )
    tid = "a" * 32
    task = BacklogTask(
        task_id=tid,
        status="in_progress",
        pattern_id="legacy_mysql_api",
        findings=[f],
        content_hash="cc",
        meta={"claimed_at": claimed},
    )
    env = BacklogEnvelope(tasks=[task])
    backlog_path.write_text(env.model_dump_json(indent=2), encoding="utf-8")
    runs_path = backlog_dir / "worker_runs.jsonl"
    runs_path.write_text("", encoding="utf-8")

    r = dash_client.post(
        "/api/dashboard/repos",
        json={
            "name": "Recover test",
            "repo_root": str(repo_dir),
            "profile_path": str(prof),
            "backlog_path": str(backlog_path),
            "runs_log_path": str(runs_path),
        },
    )
    assert r.status_code == 200
    rid = r.json()["repo"]["id"]

    rr = dash_client.post(
        f"/api/dashboard/repos/{rid}/recover-stale",
        json={"older_than_minutes": 90},
    )
    assert rr.status_code == 200
    assert rr.json()["recovered_tasks"] == 1
    data = json.loads(backlog_path.read_text(encoding="utf-8"))
    assert data["tasks"][0]["status"] == "queued"

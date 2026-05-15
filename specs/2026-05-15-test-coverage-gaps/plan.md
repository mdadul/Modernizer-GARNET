# Test Coverage Gaps — Implementation Plan

**Reference:** `specs/2026-05-15-test-coverage-gaps/requirements.md`

---

## Step 1 — New file `tests/test_worker_nodes.py`

Create this file with the following test groups.

### 1a. `_pick_task` — priority ordering and stop signal

```python
from legacy_modernizer.graphs.worker import _pick_task, _route_after_pick
from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.profile import RepoProfile

def _minimal_state(tmp_path, tasks):
    backlog = tmp_path / "backlog.json"
    runs = tmp_path / "runs.jsonl"
    store = JsonBacklogStore(backlog)
    from legacy_modernizer.backlog.models import BacklogEnvelope
    store.save(BacklogEnvelope(tasks=tasks))
    profile = RepoProfile.load(PROFILE_MINIMAL)
    return {
        "backlog_path": str(backlog),
        "runs_path": str(runs),
        "profile": profile,
        "dry_run": True,
        "worker_collection_month": "",
        "worker_target_week": "",
    }

def test_pick_task_selects_lowest_priority_number(tmp_path):
    tasks = [
        BacklogTask(task_id="a", status="queued", priority=50),
        BacklogTask(task_id="b", status="queued", priority=10),
    ]
    state = _pick_task(_minimal_state(tmp_path, tasks))
    assert state["task"].task_id == "b"

def test_pick_task_returns_stop_when_no_queued(tmp_path):
    state = _pick_task(_minimal_state(tmp_path, []))
    assert state["stop"] is True
    assert state["task"] is None

def test_pick_task_skips_done_tasks(tmp_path):
    tasks = [BacklogTask(task_id="done1", status="done", priority=1)]
    state = _pick_task(_minimal_state(tmp_path, tasks))
    assert state["stop"] is True

def test_route_after_pick_stop_true():
    assert _route_after_pick({"stop": True}) == "end"  # or the actual end node name

def test_route_after_pick_stop_false():
    from legacy_modernizer.backlog.models import BacklogTask
    task = BacklogTask(task_id="t1", status="queued")
    result = _route_after_pick({"stop": False, "task": task})
    assert result != "end"
```

### 1b. `_impact_gate` — score thresholds

```python
from legacy_modernizer.graphs.worker import _impact_gate, _route_after_gate

def test_impact_gate_passes_high_score(tmp_path, monkeypatch):
    # Stub impact_for_task to return a high score
    monkeypatch.setattr(
        "legacy_modernizer.services.impact.impact_for_task",
        lambda task, profile: {"score": 90, "reason": "high"},
    )
    state = _build_state_with_task(tmp_path)
    out = _impact_gate(state)
    assert out["gate_result"] == "pass"

def test_impact_gate_blocks_low_score(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "legacy_modernizer.services.impact.impact_for_task",
        lambda task, profile: {"score": 5, "reason": "low"},
    )
    out = _impact_gate(_build_state_with_task(tmp_path))
    assert out["gate_result"] == "block"

def test_route_after_gate_pass():
    assert _route_after_gate({"gate_result": "pass"}) != END_NODE_NAME

def test_route_after_gate_block():
    assert _route_after_gate({"gate_result": "block"}) == END_NODE_NAME  # or "finalize_no_pr"
```

### 1c. `_route_after_supervisor` — outcome routing

```python
from legacy_modernizer.graphs.worker import _route_after_supervisor

def test_route_after_supervisor_done():
    result = _route_after_supervisor({"supervisor_outcome": "done"})
    assert result == "code_review"  # or whatever the actual next node is

def test_route_after_supervisor_abort():
    result = _route_after_supervisor({"supervisor_outcome": "abort"})
    assert "finalize" in result  # routes to a finalize node

def test_route_after_supervisor_error():
    result = _route_after_supervisor({"supervisor_outcome": "error"})
    assert "finalize" in result
```

### 1d. `_route_after_code_review` — approval / rejection

```python
from legacy_modernizer.graphs.worker import _route_after_code_review

def test_route_after_code_review_approved():
    result = _route_after_code_review({"code_review_result": "approved"})
    assert result == "apply_and_pr"  # or actual next node

def test_route_after_code_review_rejected():
    result = _route_after_code_review({"code_review_result": "rejected"})
    assert "finalize" in result
```

### 1e. `_finalize` — outcome written to backlog

```python
from legacy_modernizer.graphs.worker import _finalize

def test_finalize_writes_done_status(tmp_path, monkeypatch):
    # Build state with task in-progress, pr_url set
    state = _build_in_progress_state(tmp_path, pr_url="https://github.com/org/repo/pull/1")
    monkeypatch.setattr("legacy_modernizer.integrations.slack_client.notify_pr_created", lambda *a, **k: None)
    out = _finalize(state)
    # Reload backlog, check task status
    store = JsonBacklogStore(Path(state["backlog_path"]))
    env = store.load()
    task = next(t for t in env.tasks if t.task_id == state["task"].task_id)
    assert task.status == "done"
    assert out["final_outcome"] == "done"
```

---

## Step 2 — Additions to `tests/test_guardrails.py`

```python
import pytest
from legacy_modernizer.profile import GuardrailsConfig
from legacy_modernizer.services.guardrails import assert_write_path_allowed, redact_secrets_in_text

@pytest.mark.parametrize("path", [
    "config/.ENV",
    "secrets/.Key",
    "src/.env.production",
])
def test_assert_write_blocks_env_variants(path):
    cfg = GuardrailsConfig()
    with pytest.raises(GuardrailError):
        assert_write_path_allowed(path, cfg)

@pytest.mark.parametrize("path", [
    "src/main.py",
    "templates/index.html",
    "README.txt",
])
def test_assert_write_allows_normal_paths(path):
    cfg = GuardrailsConfig()
    # Should not raise
    assert_write_path_allowed(path, cfg)

def test_assert_write_blocks_custom_substring():
    cfg = GuardrailsConfig(blocked_path_substrings=["credentials"])
    with pytest.raises(GuardrailError):
        assert_write_path_allowed("config/credentials.json", cfg)

@pytest.mark.parametrize("text,should_redact", [
    ("key=ASIA0123456789ABCDEF", True),
    ("-----BEGIN RSA PRIVATE KEY-----", True),
    ("normal text without secrets", False),
])
def test_redact_secrets_parametrized(text, should_redact):
    out = redact_secrets_in_text(text)
    if should_redact:
        assert "[REDACTED]" in out
    else:
        assert out == text

def test_read_repo_file_bounded_rejects_path_outside_root(tmp_path):
    from legacy_modernizer.services.guardrails import read_repo_file_bounded
    from legacy_modernizer.profile import GuardrailsConfig
    with pytest.raises(Exception):
        read_repo_file_bounded(tmp_path, "../etc/passwd", GuardrailsConfig())
```

---

## Step 3 — Additions to `tests/test_recovery.py`

```python
import threading
from pathlib import Path
from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import BacklogEnvelope, BacklogTask, WorkerRunRecord

def test_append_run_creates_parent_dir(tmp_path):
    nested = tmp_path / "deeply" / "nested" / "runs.jsonl"
    store = JsonBacklogStore(tmp_path / "backlog.json", runs_path=nested)
    store.append_run(WorkerRunRecord(
        run_id="r1", task_id="t1", started_at="2026-01-01T00:00:00Z", outcome="done"
    ))
    assert nested.exists()
    assert "run_id" in nested.read_text()

def test_fail_stuck_noop_when_no_in_progress_tasks(tmp_path):
    store = JsonBacklogStore(tmp_path / "backlog.json", runs_path=tmp_path / "runs.jsonl")
    env = BacklogEnvelope(tasks=[BacklogTask(task_id="t1", status="queued")])
    store.save(env)
    from legacy_modernizer.backlog.recovery import fail_stuck_in_progress_tasks
    affected = fail_stuck_in_progress_tasks(store, run_id="r1", error_message="oops")
    assert affected == []

def test_recover_stale_future_claimed_at_not_recovered(tmp_path):
    from datetime import UTC, datetime, timedelta
    from legacy_modernizer.backlog.recovery import recover_stale_in_progress_tasks
    future = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    env = BacklogEnvelope(tasks=[
        BacklogTask(task_id="t1", status="in_progress", meta={"claimed_at": future})
    ])
    _, n = recover_stale_in_progress_tasks(env, max_age_minutes=30)
    assert n == 0

def test_concurrent_save_produces_valid_json(tmp_path):
    backlog = tmp_path / "backlog.json"
    store = JsonBacklogStore(backlog)
    barrier = threading.Barrier(2)
    errors = []

    def write_n(n):
        try:
            barrier.wait()
            tasks = [BacklogTask(task_id=f"t{n}-{i}", status="queued") for i in range(5)]
            store.save(BacklogEnvelope(tasks=tasks))
        except Exception as e:
            errors.append(e)

    t1 = threading.Thread(target=write_n, args=(1,))
    t2 = threading.Thread(target=write_n, args=(2,))
    t1.start(); t2.start()
    t1.join(); t2.join()

    assert not errors
    import json
    data = json.loads(backlog.read_text())
    assert "tasks" in data
```

---

## Implementation Order Summary

1. Add `tests/test_worker_nodes.py` — node + router unit tests (largest chunk)
2. Extend `tests/test_guardrails.py` — parametrised path and redaction tests
3. Extend `tests/test_recovery.py` — auto-mkdir, no-op, future-timestamp,
   concurrent-save

Run `make test-python` after each step to verify no regression.

---

## Files Changed

| File | Kind |
|---|---|
| `tests/test_worker_nodes.py` | New |
| `tests/test_guardrails.py` | Modify (additions only) |
| `tests/test_recovery.py` | Modify (additions only) |

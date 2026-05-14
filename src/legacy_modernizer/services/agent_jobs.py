"""Background agent jobs: discover, worker, governance, run-cycle (dashboard)."""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException

from legacy_modernizer.core.paths import optional_allowed_path, resolve_allowed_path, workspace_root
from legacy_modernizer.graphs.discovery import run_discover
from legacy_modernizer.graphs.worker import run_worker
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.schemas.agent import AgentJobStartBody
from legacy_modernizer.schemas.repo import StoredRepoPatch
from legacy_modernizer.services import orchestration
from legacy_modernizer.services.governance_checklist import write_governance_checklist
from legacy_modernizer.services.pr_review_sweep import iter_pr_review_events
from legacy_modernizer.services.store import get_repo_store

logger = logging.getLogger(__name__)

JobStatus = Literal["queued", "running", "completed", "failed"]

_MAX_BUFFER = 400
_MAX_JOBS = 48
_MAX_CONCURRENT_AGENT_JOBS = 2

_job_slot = threading.Semaphore(_MAX_CONCURRENT_AGENT_JOBS)
_registry_lock = threading.Lock()
_jobs: dict[str, AgentJob] = {}
_running_repo_ids: set[str] = set()


def _resolve_paths(
    profile: RepoProfile,
    backlog: Path | None,
    runs: Path | None,
) -> tuple[Path, Path]:
    b = backlog or Path(profile.persistence.backlog_path)
    r = runs or Path(profile.persistence.runs_log_path)
    return b.resolve(), r.resolve()


@dataclass
class AgentJob:
    id: str
    repo_id: str
    kind: str
    dry_run: bool
    created_at: float = field(default_factory=lambda: time.time())
    status: JobStatus = "queued"
    error: str | None = None
    summary: dict[str, Any] | None = None
    _buffer: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=_MAX_BUFFER))
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _thread: threading.Thread | None = None

    def append_event(self, payload: dict[str, Any]) -> None:
        with self._lock:
            self._buffer.append(payload)

    def snapshot_events(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._buffer)

    def read_events_after(self, start_index: int) -> tuple[list[dict[str, Any]], int, JobStatus]:
        with self._lock:
            buf = list(self._buffer)
            st: JobStatus = self.status
        n = len(buf)
        return buf[start_index:n], n, st


def _count_worker_done_tasks(worker_results: Any) -> int:
    if not isinstance(worker_results, list):
        return 0
    return sum(
        1
        for r in worker_results
        if isinstance(r, dict) and str(r.get("final_outcome") or "") == "done"
    )


def _quota_deltas(body: AgentJobStartBody, summary: dict[str, Any] | None) -> tuple[int, int, int]:
    """Returns (discover_runs, worker_tasks_done, pr_review_cycles) to record on success."""
    kind = "run_cycle" if body.kind == "first_start" else body.kind
    s = summary or {}
    if kind == "pr_review":
        return 0, 0, 1
    if kind == "discover":
        return 1, 0, 0
    if kind == "worker":
        return 0, _count_worker_done_tasks(s.get("worker_results")), 0
    if kind == "run_cycle":
        dr = 0 if body.skip_discover else 1
        return dr, _count_worker_done_tasks(s.get("worker_results")), 0
    return 0, 0, 0


def sse_line(data: dict[str, Any]) -> str:
    return f"data: {json.dumps(data, default=str)}\n\n"


def _prune_jobs_unlocked() -> None:
    while len(_jobs) > _MAX_JOBS:
        finished = [
            (j.created_at, jid)
            for jid, j in _jobs.items()
            if j.status in ("completed", "failed")
        ]
        if not finished:
            break
        _, victim = min(finished)
        del _jobs[victim]


def get_agent_job(job_id: str) -> AgentJob | None:
    with _registry_lock:
        return _jobs.get(job_id)


def _thought(msg: str, *, agent: str = "Orchestrator") -> dict[str, Any]:
    return {"type": "thought", "agent": agent, "message": msg}


def iter_agent_job_events(repo_id: str, body: AgentJobStartBody) -> Iterator[dict[str, Any]]:
    store = get_repo_store()
    store.load()
    stored = store.get(repo_id)
    if stored is None:
        yield {"type": "error", "message": f"Unknown repository id: {repo_id}"}
        yield {"type": "done"}
        return

    yield _thought(f'Starting agent job ({body.kind}) for “{stored.name}”.')

    try:
        root = resolve_allowed_path(stored.repo_root, must_exist=True, is_dir=True)
        prof_path = resolve_allowed_path(stored.profile_path, must_exist=True, is_dir=False)
    except HTTPException as e:
        yield {"type": "error", "message": str(e.detail)}
        yield {"type": "done"}
        return

    prof = RepoProfile.load(prof_path)
    backlog_path, runs_path = _resolve_paths(
        prof,
        optional_allowed_path(stored.backlog_path),
        optional_allowed_path(stored.runs_log_path),
    )
    if workspace_root() is not None:
        for p in (backlog_path, runs_path):
            resolve_allowed_path(str(p), must_exist=False)

    yield _thought(f"Repository root: {root}\nProfile: {prof_path.name}\nBacklog: {backlog_path}")

    import os

    region = (prof.bedrock.region or "").strip() or os.environ.get("AWS_REGION", "")
    llm = prof.agents.discovery_llm_enabled or prof.agents.governance_llm_enabled
    if llm and not region and not body.dry_run:
        yield {
            "type": "thought",
            "agent": "Config",
            "message": (
                "Tip: set `bedrock.region` in the profile or `AWS_REGION` for Bedrock-backed steps."
            ),
        }

    kind = body.kind
    if kind == "first_start":
        kind = "run_cycle"

    cm = (stored.agent_collection_month or "").strip() or None
    cw = (stored.agent_collection_week or "").strip() or None
    wk = (stored.agent_worker_target_week or "").strip() or None
    max_new = stored.agent_max_new_tasks

    try:
        if kind == "pr_review":
            yield _thought(
                "PR review sweep: fetching inline comments and optional replies.",
                agent="PRReview",
            )
            yield from iter_pr_review_events(
                root,
                prof,
                backlog_path,
                runs_path,
                pr_number=body.pr_number,
                dry_run=body.dry_run,
            )
            return

        if kind == "governance":
            out = (stored.governance_output_path or "").strip()
            if not out:
                yield {
                    "type": "error",
                    "message": "Set governance_output_path on the repo to run governance.",
                }
                yield {"type": "done"}
                return
            gov_out = resolve_allowed_path(out, must_exist=False)
            doc_paths: list[Path] = []
            for raw in stored.pattern_doc_paths or []:
                p = (raw or "").strip()
                if not p:
                    continue
                doc_paths.append(resolve_allowed_path(p, must_exist=True, is_dir=False))
            yield _thought(f"Writing governance checklist to {gov_out}", agent="Governance")
            write_governance_checklist(
                prof,
                doc_paths,
                gov_out,
                dry_run=body.dry_run,
                force_template=body.dry_run,
                repo_root=root,
            )
            yield {
                "type": "summary",
                "message": "Governance file written.",
                "data": {"path": str(gov_out)},
            }
            yield {"type": "done"}
            return

        if kind == "worker" or (kind == "run_cycle" and body.skip_discover):
            yield _thought("Running worker pipeline (no discover).", agent="Worker")
            mt = prof.policies.tasks_per_invocation
            results = run_worker(
                root,
                prof,
                backlog_path,
                runs_path,
                dry_run=body.dry_run,
                max_tasks=mt,
                worker_collection_month=cm,
                worker_target_week=wk,
            )
            yield {
                "type": "summary",
                "message": "Worker finished.",
                "data": {"worker_results": results},
            }
            yield {"type": "done"}
            return

        if kind == "discover":
            yield _thought("Running discovery merge into backlog.", agent="Discovery")
            d_out = run_discover(
                root,
                prof,
                backlog_path,
                runs_path,
                analysis_guidance=stored.analysis_guidance or "",
                collection_month=cm,
                collection_week=cw,
                max_new_tasks=max_new,
                dry_run=body.dry_run,
            )
            env = d_out.get("envelope")
            n_tasks = len(env.tasks) if env is not None else 0
            yield {
                "type": "summary",
                "message": f"Discovery finished. {n_tasks} task(s) merged into backlog envelope.",
                "data": {"tasks": n_tasks, "backlog": str(backlog_path)},
            }
            yield {"type": "done"}
            return

        if kind == "run_cycle":
            if not body.skip_governance and (stored.governance_output_path or "").strip():
                out = (stored.governance_output_path or "").strip()
                try:
                    gov_out = resolve_allowed_path(out, must_exist=False)
                    doc_paths: list[Path] = []
                    for raw in stored.pattern_doc_paths or []:
                        p = (raw or "").strip()
                        if not p:
                            continue
                        doc_paths.append(resolve_allowed_path(p, must_exist=True, is_dir=False))
                    yield _thought(f"Governance → {gov_out}", agent="Governance")
                    write_governance_checklist(
                        prof,
                        doc_paths,
                        gov_out,
                        dry_run=body.dry_run,
                        force_template=body.dry_run,
                        repo_root=root,
                    )
                except Exception as e:  # noqa: BLE001
                    logger.exception("governance step failed")
                    yield {"type": "error", "message": f"Governance failed: {e}"}
                    yield {"type": "done"}
                    return

            yield _thought("Discover: scanning and merging backlog.", agent="Discovery")
            d_out = run_discover(
                root,
                prof,
                backlog_path,
                runs_path,
                analysis_guidance=stored.analysis_guidance or "",
                collection_month=cm,
                collection_week=cw,
                max_new_tasks=max_new,
                dry_run=body.dry_run,
            )
            env = d_out.get("envelope")
            n_tasks = len(env.tasks) if env is not None else 0
            yield {
                "type": "thought",
                "agent": "Discovery",
                "message": f"Discover complete ({n_tasks} tasks in envelope). Starting worker…",
            }

            mt = prof.policies.tasks_per_invocation
            results = run_worker(
                root,
                prof,
                backlog_path,
                runs_path,
                dry_run=body.dry_run,
                max_tasks=mt,
                worker_collection_month=cm,
                worker_target_week=wk,
            )
            yield {
                "type": "summary",
                "message": "Run cycle finished (discover + worker).",
                "data": {
                    "discover_tasks": n_tasks,
                    "worker_results": results,
                    "backlog": str(backlog_path),
                },
            }
            yield {"type": "done"}
            return

        yield {"type": "error", "message": f"Unsupported job kind: {kind}"}
        yield {"type": "done"}
    except Exception as e:  # noqa: BLE001
        logger.exception("agent job failed")
        yield {"type": "error", "message": str(e)}
        yield {"type": "done"}


def start_agent_job(repo_id: str, body: AgentJobStartBody) -> AgentJob:
    store = get_repo_store()
    store.load()
    stored = store.get(repo_id)
    if stored is None:
        raise ValueError("Repository not found")
    try:
        resolve_allowed_path(stored.repo_root, must_exist=True, is_dir=True)
        prof_path = resolve_allowed_path(stored.profile_path, must_exist=True, is_dir=False)
        prof_loaded = RepoProfile.load(prof_path)
        backlog_path, runs_path = _resolve_paths(
            prof_loaded,
            optional_allowed_path(stored.backlog_path),
            optional_allowed_path(stored.runs_log_path),
        )
        if workspace_root() is not None:
            for p in (backlog_path, runs_path):
                resolve_allowed_path(str(p), must_exist=False)
    except HTTPException as e:
        raise ValueError(str(e.detail)) from e

    orchestration.sync_quota_periods(repo_id)
    orchestration.assert_quota_allows(repo_id, prof_loaded, body)

    if not _job_slot.acquire(blocking=False):
        msg = "Too many agent jobs running; retry shortly."
        raise RuntimeError(msg)

    store.load()
    if store.get(repo_id) is None:
        _job_slot.release()
        raise ValueError("Repository not found")

    with _registry_lock:
        if repo_id in _running_repo_ids:
            _job_slot.release()
            raise RuntimeError("An agent job is already running for this repository.")
        _prune_jobs_unlocked()

    job = AgentJob(
        id=uuid.uuid4().hex,
        repo_id=repo_id,
        kind=body.kind,
        dry_run=body.dry_run,
    )

    def _run() -> None:
        try:
            with _registry_lock:
                _running_repo_ids.add(repo_id)
            job.status = "running"
            try:
                for ev in iter_agent_job_events(repo_id, body):
                    job.append_event(ev)
                    if ev.get("type") == "summary" and isinstance(ev.get("data"), dict):
                        job.summary = ev["data"]  # type: ignore[assignment]
                    if ev.get("type") == "error" and isinstance(ev.get("message"), str):
                        job.error = ev["message"]
                snap = job.snapshot_events()
                if not snap or snap[-1].get("type") != "done":
                    job.append_event({"type": "done"})
                job.status = "failed" if job.error else "completed"
                if job.status == "completed" and not body.dry_run:
                    dr, wt, prc = _quota_deltas(body, job.summary)
                    orchestration.record_job_quota_usage(
                        repo_id,
                        body,
                        discover_runs=dr,
                        worker_tasks_completed=wt,
                        pr_review_cycles=prc,
                    )
                    get_repo_store().update(
                        repo_id,
                        StoredRepoPatch(
                            agent_last_cycle_at=datetime.now(tz=UTC).isoformat(),
                            agent_last_failed_at=None,
                        ),
                    )
                elif job.status == "failed" and not body.dry_run:
                    get_repo_store().update(
                        repo_id,
                        StoredRepoPatch(agent_last_failed_at=datetime.now(tz=UTC).isoformat()),
                    )
            except Exception as e:  # noqa: BLE001
                job.status = "failed"
                job.error = str(e)
                job.append_event({"type": "error", "message": str(e)})
                job.append_event({"type": "done"})
                if not body.dry_run:
                    get_repo_store().update(
                        repo_id,
                        StoredRepoPatch(agent_last_failed_at=datetime.now(tz=UTC).isoformat()),
                    )
        finally:
            with _registry_lock:
                _running_repo_ids.discard(repo_id)
            _job_slot.release()

    t = threading.Thread(target=_run, name=f"agent-{job.id}", daemon=True)
    job._thread = t
    with _registry_lock:
        _jobs[job.id] = job
    t.start()
    return job


def is_repo_agent_busy(repo_id: str) -> bool:
    with _registry_lock:
        return repo_id in _running_repo_ids


def list_all_agent_jobs() -> list[AgentJob]:
    with _registry_lock:
        return list(_jobs.values())

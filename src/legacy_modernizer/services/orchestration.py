"""Macro orchestration: quota windows, effective limits, autonomous job selection."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.schemas.agent import AgentJobStartBody
from legacy_modernizer.schemas.repo import StoredRepo, StoredRepoPatch
from legacy_modernizer.services.store import get_repo_store

logger = logging.getLogger(__name__)


def utc_day_key(now: datetime | None = None) -> str:
    d = (now or datetime.now(tz=UTC)).astimezone(UTC).date()
    return d.isoformat()


def iso_week_key(now: datetime | None = None) -> str:
    d = (now or datetime.now(tz=UTC)).astimezone(UTC)
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


@dataclass(frozen=True)
class EffectiveOrchestrationLimits:
    max_discover_runs_per_day: int | None
    max_discover_runs_per_week: int | None
    max_worker_tasks_per_day: int | None
    max_pr_review_cycles_per_day: int | None


def effective_limits(stored: StoredRepo, profile: RepoProfile) -> EffectiveOrchestrationLimits:
    o = profile.orchestration
    return EffectiveOrchestrationLimits(
        max_discover_runs_per_day=_coalesce_int(
            stored.agent_orchestration_max_discover_per_day,
            o.max_discover_runs_per_day,
        ),
        max_discover_runs_per_week=_coalesce_int(
            stored.agent_orchestration_max_discover_per_week,
            o.max_discover_runs_per_week,
        ),
        max_worker_tasks_per_day=_coalesce_int(
            stored.agent_orchestration_max_worker_tasks_per_day,
            o.max_worker_tasks_per_day,
        ),
        max_pr_review_cycles_per_day=_coalesce_int(
            stored.agent_orchestration_max_pr_review_cycles_per_day,
            o.max_pr_review_cycles_per_day,
        ),
    )


def _coalesce_int(override: int | None, base: int | None) -> int | None:
    if override is not None:
        return override if override > 0 else None
    return base if base is not None and base > 0 else None


def _reset_buckets_if_needed(stored: StoredRepo, now: datetime) -> dict[str, Any]:
    """Return patch fields to align quota buckets with current UTC day/week (partial dict)."""
    day = utc_day_key(now)
    week = iso_week_key(now)
    patch: dict[str, Any] = {}
    if stored.agent_quota_day_utc is None or stored.agent_quota_day_utc != day:
        patch["agent_quota_day_utc"] = day
        patch["agent_quota_discover_day"] = 0
        patch["agent_quota_worker_tasks_day"] = 0
        patch["agent_quota_pr_review_day"] = 0
    if stored.agent_quota_week_iso is None or stored.agent_quota_week_iso != week:
        patch["agent_quota_week_iso"] = week
        patch["agent_quota_discover_week"] = 0
    return patch


def sync_quota_periods(repo_id: str) -> StoredRepo | None:
    """Load repo, roll quota counters to current day/week if needed, persist."""
    store = get_repo_store()
    store.load()
    cur = store.get(repo_id)
    if cur is None:
        return None
    patch_dict = _reset_buckets_if_needed(cur, datetime.now(tz=UTC))
    if not patch_dict:
        return cur
    return store.update(repo_id, StoredRepoPatch.model_validate(patch_dict))


def count_queued_tasks(backlog_path: Path, runs_path: Path) -> int:
    try:
        env = JsonBacklogStore(backlog_path, runs_path).load()
    except Exception:
        logger.warning("orchestration: could not load backlog at %s", backlog_path, exc_info=True)
        return 0
    return sum(1 for t in env.tasks if t.status == "queued")


def quota_allows_start(
    stored: StoredRepo,
    profile: RepoProfile,
    body: AgentJobStartBody,
) -> tuple[bool, str]:
    """Return (ok, reason_if_not). Dry-run jobs do not consume quotas."""
    if body.dry_run:
        return True, ""
    lim = effective_limits(stored, profile)
    if body.kind == "pr_review":
        if lim.max_pr_review_cycles_per_day is not None:
            if stored.agent_quota_pr_review_day >= lim.max_pr_review_cycles_per_day:
                return False, "pr_review_day_quota"
        return True, ""

    uses_discover = body.kind == "discover" or (
        body.kind == "run_cycle" and not body.skip_discover
    )
    if uses_discover:
        if lim.max_discover_runs_per_day is not None:
            if stored.agent_quota_discover_day >= lim.max_discover_runs_per_day:
                return False, "discover_day_quota"
        if lim.max_discover_runs_per_week is not None:
            if stored.agent_quota_discover_week >= lim.max_discover_runs_per_week:
                return False, "discover_week_quota"

    uses_worker = body.kind in ("worker", "run_cycle")
    if uses_worker and body.kind not in ("discover", "governance", "pr_review"):
        n = max(1, int(profile.policies.tasks_per_invocation))
        if lim.max_worker_tasks_per_day is not None:
            if stored.agent_quota_worker_tasks_day + n > lim.max_worker_tasks_per_day:
                return False, "worker_tasks_day_quota"

    return True, ""


def record_job_quota_usage(
    repo_id: str,
    body: AgentJobStartBody,
    *,
    discover_runs: int,
    worker_tasks_completed: int,
    pr_review_cycles: int,
) -> None:
    """Increment counters after successful non-dry-run completion."""
    if body.dry_run:
        return
    store = get_repo_store()
    store.load()
    cur = store.get(repo_id)
    if cur is None:
        return
    patch_roll = _reset_buckets_if_needed(cur, datetime.now(tz=UTC))
    merged = {**cur.model_dump(), **patch_roll}
    cur2 = StoredRepo.model_validate(merged)

    store.update(
        repo_id,
        StoredRepoPatch(
            agent_quota_day_utc=cur2.agent_quota_day_utc,
            agent_quota_week_iso=cur2.agent_quota_week_iso,
            agent_quota_discover_day=cur2.agent_quota_discover_day + discover_runs,
            agent_quota_discover_week=cur2.agent_quota_discover_week + discover_runs,
            agent_quota_worker_tasks_day=cur2.agent_quota_worker_tasks_day + worker_tasks_completed,
            agent_quota_pr_review_day=cur2.agent_quota_pr_review_day + pr_review_cycles,
        ),
    )


def assert_quota_allows(repo_id: str, profile: RepoProfile, body: AgentJobStartBody) -> None:
    """Raise RuntimeError when quotas block a non-dry-run start."""
    if body.dry_run:
        return
    synced = sync_quota_periods(repo_id)
    if synced is None:
        raise RuntimeError("Repository not found")
    ok, reason = quota_allows_start(synced, profile, body)
    if not ok:
        raise RuntimeError(
            f"Quota exceeded ({reason}). Increase limits or wait for the next UTC day/week.",
        )


def decide_autonomous_job(
    stored: StoredRepo,
    profile: RepoProfile,
    backlog_path: Path,
    runs_path: Path,
) -> AgentJobStartBody | None:
    """Pick the next autonomous job respecting quotas and backlog depth."""
    store = get_repo_store()
    store.load()
    cur = store.get(stored.id) or stored
    now = datetime.now(tz=UTC)
    patch = _reset_buckets_if_needed(cur, now)
    if patch:
        store.update(stored.id, StoredRepoPatch.model_validate(patch))
        store.load()
        cur = store.get(stored.id) or cur

    lim = effective_limits(cur, profile)
    queued = count_queued_tasks(backlog_path, runs_path)

    worker_body = AgentJobStartBody(
        kind="run_cycle",
        dry_run=False,
        skip_governance=False,
        skip_discover=True,
    )
    discover_body = AgentJobStartBody(
        kind="discover",
        dry_run=False,
        skip_governance=False,
        skip_discover=False,
    )
    full_cycle = AgentJobStartBody(
        kind="run_cycle",
        dry_run=False,
        skip_governance=False,
        skip_discover=False,
    )

    if queued > 0:
        ok_w, _ = quota_allows_start(cur, profile, worker_body)
        if ok_w:
            return worker_body

    ok_d, _ = quota_allows_start(cur, profile, discover_body)
    if ok_d:
        return discover_body

    ok_f, _ = quota_allows_start(cur, profile, full_cycle)
    if ok_f:
        return full_cycle

    if lim.max_worker_tasks_per_day is not None and queued > 0:
        logger.info(
            "autonomous_decide_noop repo_id=%s reason=worker_quota_blocked queued=%s",
            stored.id,
            queued,
        )
    elif lim.max_discover_runs_per_day is not None:
        logger.info("autonomous_decide_noop repo_id=%s reason=discover_quota_blocked", stored.id)
    return None

# Auto-Requeue Blocking Comments — Implementation Plan

**References:** `specs/2026-05-15-auto-requeue-blocking-comments/requirements.md`

---

## Step Group 1 — Extend `BacklogTask` and profile config

**File:** `src/legacy_modernizer/backlog/models.py`

Add two new optional fields to `BacklogTask`. Place them after the existing
`implementation_notes` field, before the agile ticket block:

```python
review_context: list[dict] | None = None
"""Inline PR review comments (TriageResult dicts) from a prior reviewer pass.
Injected into the Engineer's prompt by the pr-comment-task-context feature."""

requeue_count: int = 0
"""Number of times this task has been re-created via the auto-requeue service."""
```

**File:** `src/legacy_modernizer/profile.py`

Locate `OrchestrationConfig` (or equivalent Pydantic model for orchestration
settings) and add:

```python
requeue_stale_pr_after_days: int = 3
"""Days an open modernizer PR with must_fix comments must be unchanged before
a follow-up BacklogTask is created."""

max_requeue_per_task: int = 2
"""Maximum follow-up tasks spawned from a single original task."""

enable_auto_requeue: bool = True
"""Master switch for the auto-requeue service."""
```

---

## Step Group 2 — `GitHubClient.get_pull` method

**File:** `src/legacy_modernizer/integrations/github_client.py`

Add after `list_pull_request_review_comments`:

```python
def get_pull(self, pull_number: int) -> dict[str, Any]:
    """Return the full PR resource dict from the GitHub API.

    Relevant keys: ``state`` (open/closed), ``merged_at`` (str|None),
    ``updated_at`` (ISO-8601 str), ``html_url``.
    """
    r = self._http.get(
        f"/repos/{self.owner}/{self.repo}/pulls/{pull_number}"
    )
    r.raise_for_status()
    return r.json()
```

---

## Step Group 3 — `JsonBacklogStore.add_task` helper

**File:** `src/legacy_modernizer/backlog/json_store.py`

Add a convenience method that appends a new task to the envelope, deduplicating
by `task_id`:

```python
def add_task(self, task: "BacklogTask") -> bool:
    """Append *task* to the backlog envelope and persist.

    Returns False (no-op) if a task with the same ``task_id`` already exists.
    """
    env = self.load()
    if any(t.task_id == task.task_id for t in env.tasks):
        return False
    env.tasks.append(task)
    self.save(env)
    return True
```

---

## Step Group 4 — `services/requeue.py` (new file)

```python
"""Auto-requeue stale PRs with unresolved must_fix review comments."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import BacklogTask
from legacy_modernizer.integrations.github_client import (
    GitHubClient,
    parse_github_repository,
    parse_pr_number_from_url,
    resolve_token,
)
from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)


def check_and_requeue_stale_prs(
    repo_root: Path,
    backlog_path: Path,
    runs_path: Path,
    profile: RepoProfile,
) -> list[str]:
    """Check open modernizer PRs for unresolved must_fix comments and requeue.

    Returns a list of newly created task IDs.
    """
    if not getattr(profile.orchestration, "enable_auto_requeue", True):
        return []

    stale_days = getattr(profile.orchestration, "requeue_stale_pr_after_days", 3)
    max_requeue = getattr(profile.orchestration, "max_requeue_per_task", 2)
    token = resolve_token()
    if not token:
        logger.warning("check_and_requeue_stale_prs: GH_TOKEN not set, skipping")
        return []

    owner, repo = parse_github_repository(profile)
    store = JsonBacklogStore(backlog_path, runs_path)
    env = store.load()
    now = datetime.now(tz=UTC)
    created: list[str] = []

    with GitHubClient(token, owner, repo) as gh:
        for task in env.tasks:
            if task.status != "done" or not task.pr_url:
                continue
            pr_number = parse_pr_number_from_url(task.pr_url)
            if pr_number is None:
                continue
            if task.requeue_count >= max_requeue:
                continue

            try:
                pr = gh.get_pull(pr_number)
            except Exception as exc:  # noqa: BLE001
                logger.warning("get_pull #%s failed: %s", pr_number, exc)
                continue

            if pr.get("state") != "open":
                continue

            updated_raw = pr.get("updated_at") or ""
            try:
                updated_at = datetime.fromisoformat(updated_raw.replace("Z", "+00:00"))
            except ValueError:
                continue

            if (now - updated_at) < timedelta(days=stale_days):
                continue

            triage: list[dict] = task.meta.get("triage", [])
            must_fix = [t for t in triage if t.get("classification") == "must_fix"]
            if not must_fix:
                continue

            new_id = f"{task.task_id}-requeue-{task.requeue_count + 1}"
            new_task = BacklogTask(
                task_id=new_id,
                pattern_id=task.pattern_id,
                findings=list(task.findings),
                priority=max(task.priority - 10, 1),
                review_context=must_fix,
                description=(
                    f"Follow-up for stalled PR {task.pr_url}: "
                    f"address {len(must_fix)} must_fix review comment(s)."
                ),
                requeue_count=task.requeue_count + 1,
                meta={"requeued_from_pr": task.pr_url},
            )
            if store.add_task(new_task):
                created.append(new_id)
                logger.info(
                    "requeue: created follow-up task %s for stalled PR %s",
                    new_id,
                    task.pr_url,
                )

    return created
```

---

## Step Group 5 — Scheduler integration

**File:** `src/legacy_modernizer/services/autonomous_scheduler.py`

Import and call `check_and_requeue_stale_prs` at the end of each scheduler tick,
inside the existing per-repo loop. Wrap in a try/except so a single repo failure
does not abort the whole tick:

```python
from legacy_modernizer.services.requeue import check_and_requeue_stale_prs

# ... inside the per-repo tick block ...
try:
    requeued = check_and_requeue_stale_prs(
        repo_root=Path(stored.local_path),
        backlog_path=backlog_path,
        runs_path=runs_path,
        profile=profile,
    )
    if requeued:
        logger.info("scheduler: requeued %d stale PR task(s): %s", len(requeued), requeued)
except Exception as exc:  # noqa: BLE001
    logger.warning("auto-requeue check failed for %s: %s", stored.id, exc)
```

---

## Step Group 6 — Unit tests

**File:** `tests/test_requeue.py` (new)

Key test scenarios:
- PR is open and older than `stale_days`, has `must_fix` triage → new task created
- PR is open but updated recently → no requeue
- PR is closed/merged → no requeue
- `requeue_count >= max_requeue` → no requeue
- No `triage` meta or only `suggestion` triage → no requeue
- `enable_auto_requeue=False` → returns `[]` immediately

---

## Implementation Order Summary

1. Extend `BacklogTask` with `review_context` and `requeue_count` (Step 1)
2. Add profile config keys to `OrchestrationConfig` (Step 1)
3. Add `GitHubClient.get_pull` (Step 2)
4. Add `JsonBacklogStore.add_task` (Step 3)
5. Create `services/requeue.py` (Step 4)
6. Wire into `autonomous_scheduler.py` (Step 5)
7. Write tests (Step 6)
8. Run `make lint && make test-python`

---

## Files Changed Table

| File | Action |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Edit — add `review_context`, `requeue_count` |
| `src/legacy_modernizer/profile.py` | Edit — add orchestration config fields |
| `src/legacy_modernizer/integrations/github_client.py` | Edit — add `get_pull` |
| `src/legacy_modernizer/backlog/json_store.py` | Edit — add `add_task` |
| `src/legacy_modernizer/services/requeue.py` | Create |
| `src/legacy_modernizer/services/autonomous_scheduler.py` | Edit — call requeue check |
| `tests/test_requeue.py` | Create |

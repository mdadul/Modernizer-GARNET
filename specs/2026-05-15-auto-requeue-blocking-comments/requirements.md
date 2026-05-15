# Auto-Requeue Blocking Comments

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

A modernizer-generated PR can stall indefinitely when a reviewer leaves `must_fix`
comments and the PR is neither merged nor closed. Currently there is no automated
mechanism to detect this state and schedule a follow-up worker run. The operator
must manually inspect open PRs, read the blocking comments, create a new
`BacklogTask`, and re-trigger the worker. This breaks the closed-loop automation
promise of GARNET and allows technical debt items to accumulate without resolution.

---

## Goal

Implement a scheduled or webhook-triggered check that identifies open PRs produced
by the modernizer which have unresolved `must_fix` review comments and have not
been updated for N days (configurable via profile). When such a PR is detected,
automatically create a follow-up `BacklogTask` with the review thread attached as
`review_context`, so the next worker run has full visibility into what the reviewer
required.

---

## Scope

### In scope

- New service function `services/requeue.py:check_and_requeue_stale_prs(repo_root, backlog_path, runs_path, profile)`
  that:
  1. Reads all `BacklogTask` records where `status == "done"` and `pr_url` is set
  2. Fetches the PR state from GitHub (open/closed/merged)
  3. If the PR is still open, checks `meta["triage"]` for any `must_fix` entries
  4. If `must_fix` comments exist and the PR `updated_at` is older than
     `profile.orchestration.requeue_stale_pr_after_days` (default 3), creates a
     new `BacklogTask` with `status="queued"`, `review_context` populated from the
     triage results, and `meta["requeued_from_pr"]` set to the original PR URL
- New field `review_context: list[dict] | None` on `BacklogTask` (used by the
  `pr-comment-task-context` feature to pass reviewer intent to the Engineer)
- Configuration key `requeue_stale_pr_after_days: int = 3` added to the
  `OrchestrationConfig` section of `RepoProfile`
- The check is invoked from `services/autonomous_scheduler.py` as part of the
  existing autonomous scheduling loop (no new background thread required)
- Unit tests for `check_and_requeue_stale_prs` with stubbed GitHub responses

### Out of scope

- Closing or commenting on the original stalled PR (the new task's worker run
  handles that via `pr_review_sweep`)
- Re-running the same git branch; the follow-up task always creates a fresh branch
- Requeue logic for PRs that were closed without merging (that is the
  `merge-rate-dashboard` feature)
- Requeue triggered by GitHub webhook `pull_request` events (poll-based only in
  this spec; webhook integration is a follow-up)

---

## Architecture Overview

### Profile configuration

```python
# profile.py — OrchestrationConfig additions
requeue_stale_pr_after_days: int = 3
"""Days an open PR with must_fix comments must remain unchanged before requeue."""
max_requeue_per_task: int = 2
"""Maximum number of times a single original task can spawn follow-up requeue tasks."""
```

### BacklogTask extension

```python
# backlog/models.py — BacklogTask additions
review_context: list[dict] | None = None
"""Inline PR review comments (TriageResult dicts) injected into the next worker run."""
requeue_count: int = 0
"""Number of times this task has been re-created from a stalled PR."""
```

### `check_and_requeue_stale_prs` logic (pseudocode)

```
for each task in backlog where status=="done" and pr_url is set:
    pr_number = parse_pr_number_from_url(task.pr_url)
    pr_state = github_client.get_pull(pr_number)  # new GitHubClient method
    if pr_state["state"] != "open":
        continue
    if pr_state["updated_at"] is < now - requeue_stale_pr_after_days:
        continue  # recently updated; give reviewer time
    triage = task.meta.get("triage", [])
    must_fix = [t for t in triage if t["classification"] == "must_fix"]
    if not must_fix:
        continue
    requeue_count = task.requeue_count or task.meta.get("requeue_count", 0)
    if requeue_count >= profile.orchestration.max_requeue_per_task:
        logger.warning("max requeue reached for task %s", task.task_id)
        continue
    new_task = BacklogTask(
        task_id=f"{task.task_id}-requeue-{requeue_count + 1}",
        pattern_id=task.pattern_id,
        findings=task.findings,
        priority=task.priority - 10,  # higher priority than original
        review_context=must_fix,
        description=f"Follow-up for stalled PR {task.pr_url}: address must_fix comments.",
        meta={"requeued_from_pr": task.pr_url, "requeue_count": requeue_count + 1},
    )
    backlog_store.add_task(new_task)
```

### New `GitHubClient.get_pull` method

```python
def get_pull(self, pull_number: int) -> dict[str, Any]:
    """Return the PR resource dict (state, updated_at, merged_at, etc.)."""
    r = self._http.get(f"/repos/{self.owner}/{self.repo}/pulls/{pull_number}")
    r.raise_for_status()
    return r.json()
```

### Scheduler integration

`services/autonomous_scheduler.py` already runs a periodic loop. Add a call to
`check_and_requeue_stale_prs` at the end of each scheduler tick, guarded by a
new `profile.orchestration.enable_auto_requeue: bool = True` flag.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `review_context` and `requeue_count` fields to `BacklogTask` |
| `src/legacy_modernizer/profile.py` | Add `requeue_stale_pr_after_days`, `max_requeue_per_task`, `enable_auto_requeue` to `OrchestrationConfig` |
| `src/legacy_modernizer/integrations/github_client.py` | Add `GitHubClient.get_pull(pull_number)` |
| `src/legacy_modernizer/services/requeue.py` | New file — `check_and_requeue_stale_prs` |
| `src/legacy_modernizer/backlog/json_store.py` | Add `add_task(task)` convenience method if not already present |
| `src/legacy_modernizer/services/autonomous_scheduler.py` | Call `check_and_requeue_stale_prs` each tick |
| `tests/test_requeue.py` | New test file |

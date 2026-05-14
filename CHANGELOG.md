# Changelog

## 0.2.0

### Breaking

- Removed the **`modernize`** Typer CLI entry point and `src/legacy_modernizer/cli.py`. Use **`modernize-web`** (dashboard + autonomous agent), synchronous **`POST /api/*`**, **`modernizer-run-web-job`**, or **`curl`** to `/api/dashboard/repos/{id}/agent-jobs` instead.
- Dropped the **`typer`** dependency.

### Added

- **`POST /api/dashboard/repos/{repo_id}/recover-stale`** — re-queue stale `in_progress` backlog tasks (replaces `modernize recover-stale`).
- **`GET /api/health`** — includes autonomous scheduler snapshot: `autonomous_scheduler_poll_seconds`, `autonomous_repos_enabled`, `autonomous_repos_busy`.
- Autonomous scheduler **cooldown** (~15 minutes) after a failed non–dry-run agent job before starting another `run_cycle`, plus structured **skip** logs (busy, interval, cooldown).
- **`agent_last_failed_at`** on stored repos for UI and cooldown.
- Agent tab: clearer server-first copy, approximate next autonomous run, failed-job hint, **Recover stale in_progress** button.

### Repo maintenance

- **CI** for this repository: [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (Ruff, pytest, web lint/test/build). Optional consumer snippet: [`docs/snippets/gha-trigger-agent-job.yml`](docs/snippets/gha-trigger-agent-job.yml).

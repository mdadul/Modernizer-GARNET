# Simple local server setup

The agent is easiest to run as a **single machine** with:

1. **`modernize-web`** + the **Vite** UI (or built static UI) so operators use the **Agent** tab and optional **autonomous** scheduling—no separate CLI install required.
2. A **fixed directory** that holds one git clone of the target repo (import from GitHub in the UI, or `git clone` / `git pull` yourself).
3. **`gh` (GitHub CLI)** for `git push` + `gh pr create` and `gh api` (see the [gh command manual](https://cli.github.com/manual/gh)) so you avoid hand-built PAT URLs in git remotes.

**Operations:** `GET /api/health` returns `workspace_root`, `dashboard_catalog`, and autonomous scheduler fields (`autonomous_repos_enabled`, `autonomous_repos_busy`, `autonomous_scheduler_poll_seconds`). After a failed agent job, autonomous retries wait **~15 minutes** before another `run_cycle` (cooldown); check server logs for `autonomous_tick_skip` with reasons (`job_busy`, `interval`, `cooldown_after_failure`).

**Optional headless automation:** use **`modernizer-run-web-job`** or `curl` against **`/api/dashboard/repos/{id}/agent-jobs`** from cron instead of a local Typer CLI (removed in v0.2.0). Prefer **autonomous** in the dashboard when you want discover+worker on an interval.

GitHub Actions remains optional — see [deployment.md](deployment.md) if you still want CI.

---

## 1. Pick a workspace path

Example:

```text
/opt/legacy-agent/repos/myorg-monolith
```

Put backlog JSON **outside** the clone if you prefer (profile `persistence.backlog_path`), or keep it under `data/processed/` inside the clone — your choice.

---

## 2. One-time: install tools on the server

- Python **3.11+**, this package (`pip install -e .`), **`git`**, **[GitHub CLI `gh`](https://cli.github.com/)** ([command manual](https://cli.github.com/manual/gh)).
- AWS CLI / credentials only if you use Bedrock.

---

## 3. Clone (or refresh) the target repo

Use plain **git** (or import from GitHub in the dashboard UI, which clones under `MODERNIZER_WEB_DATA/workspaces/`).

**First time:**

```bash
git clone https://github.com/myorg/monolith.git /opt/legacy-agent/repos/myorg-monolith
```

**Later** (refresh before agent work):

```bash
git -C /opt/legacy-agent/repos/myorg-monolith fetch origin
git -C /opt/legacy-agent/repos/myorg-monolith checkout main
git -C /opt/legacy-agent/repos/myorg-monolith pull --ff-only origin main
```

---

## 4. Log in with `gh` (once per server)

Interactive:

```bash
gh auth login
gh auth setup-git
```

Non-interactive (automation): set **`GH_TOKEN`** (classic PAT with `repo` scope) and:

```bash
gh auth login --with-token < pat.txt   # or use GH_TOKEN per gh docs
gh auth setup-git
```

After `gh auth setup-git`, **`git push origin <branch>`** uses the same credentials as `gh` — no need to embed a PAT in the remote URL.

---

## 5. Profile: repo id + use `gh` for PRs

```yaml
github:
  repository: "myorg/monolith"   # owner/repo — no GITHUB_REPOSITORY env needed
  base_branch: main
  use_gh_cli: true               # push to origin + `gh pr create`
```

With **`use_gh_cli: true`**, the worker runs **`git push -u origin <branch>`** then **`gh pr create --repo owner/repo ...`**. Install `gh` on PATH.

**PR review + validation on PRs (local MVP):** With **`github.use_gh_cli: true`** and **`gh`** on `PATH`, **`pr_review`** jobs list inline comments and post replies via **`gh api`** from the repo checkout (same **`gh auth`** as `gh pr create`). **`policies.on_validation_failure`** (`comment_pr`, `draft_pr`) also uses **`gh api`** in that mode, so you do not need **`GH_TOKEN`** for those steps. If **`use_gh_cli: false`**, set **`GH_TOKEN`** / **`GITHUB_TOKEN`** for HTTPS API calls instead.

Labels in `pr_labels` must **exist** in the GitHub repo, or remove them — otherwise `gh pr create` may fail.

---

## 5b. Human-in-the-loop and autonomy (recommended)

```yaml
human_loop:
  publish_mode: draft_pr              # draft_pr | ready_pr | branch_only
  critical_path_publish: draft_only   # block | draft_only | allow
  pr_reviewers: []                    # optional GitHub usernames
  review_checklist:
    - "Confirm CI and behavior on touched paths."

autonomy:
  preflight_enabled: true
  require_clean_worktree: true       # refuse dirty trees before each task
  git_fetch_before_pick: true
```

- **`publish_mode`**: default **draft PRs** so humans merge when ready; **branch_only** pushes the branch and skips opening a PR (open from the compare URL in Slack).
- **`critical_path_publish`**: when impact marks payment/auth-like paths, **block** stops the task, **draft_only** forces a draft even if you use `ready_pr` elsewhere.
- **Preflight** runs before each real task: clean working tree (so the agent does not overwrite local edits) and `git fetch origin`.

If a worker process dies mid-task, tasks can stay **`in_progress`**. From the **Agent** tab use **Recover stale in_progress**, or call **`POST /api/dashboard/repos/{repo_id}/recover-stale`** with JSON `{"older_than_minutes": 90}` (same behavior as the former `recover-stale` CLI command).

---

## 6. Run the agent (dashboard first)

1. Start **`modernize-web`** and the SPA (see main [README](../README.md#web-ui-browser)).
2. Add or import the repo, open **Agent**, run **preflight**, then **Start** (`run_cycle` / `first_start`) or enable **autonomous**.

**Optional — cron without opening the UI:** refresh the clone then call **`modernizer-run-web-job`** (install this package on the host; set `MODERNIZER_WEB_HOST` / port so the job reaches the API):

```cron
*/30 * * * * git -C /opt/legacy-agent/repos/myorg-monolith pull --ff-only origin main && /opt/legacy-agent/.venv/bin/modernizer-run-web-job --base-url http://127.0.0.1:8765 --repo-id <uuid-from-dashboard> --kind run_cycle >>/var/log/legacy-agent.log 2>&1
```

---

## 7. Without `gh` (REST + PAT in remote)

Set **`github.use_gh_cli: false`** (default). Then set **`GH_TOKEN`** and the worker uses the HTTPS remote with an embedded token for `git push` and the REST API for PR creation (same as before).

---

## Summary

| Piece | Role |
|-------|------|
| Git clone | Stable copy the agent scans and branches from |
| `git fetch` / `git pull` | Refresh `main` (or your base branch) before work |
| `gh auth` + `use_gh_cli` | Simple push + PR from the server |
| `modernizer-run-web-job` | Optional headless trigger for `run_cycle` when not using the Agent tab |

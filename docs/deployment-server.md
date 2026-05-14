# Simple local server setup

The agent is easiest to run as a **single machine** with:

1. A **fixed directory** that holds one git clone of the target repo (pulled before each run).
2. **`gh` (GitHub CLI)** for `git push` + `gh pr create` so you avoid hand-built PAT URLs in git remotes.
3. **`modernize run-cycle`** (discover → worker → PR → Slack).

GitHub Actions is optional — see [deployment.md](deployment.md) if you still want CI.

---

## 1. Pick a workspace path

Example:

```text
/opt/legacy-agent/repos/myorg-monolith
```

Put backlog JSON **outside** the clone if you prefer (profile `persistence.backlog_path`), or keep it under `data/processed/` inside the clone — your choice.

---

## 2. One-time: install tools on the server

- Python **3.11+**, this package (`pip install -e .`), **`git`**, **[GitHub CLI `gh`](https://cli.github.com/)**.
- AWS CLI / credentials only if you use Bedrock.

---

## 3. Clone (or refresh) the target repo

**First time** (creates the directory):

```bash
modernize clone-workspace \
  --url https://github.com/myorg/monolith.git \
  --dest /opt/legacy-agent/repos/myorg-monolith \
  --branch main
```

**Later** (same command updates: `fetch`, checkout `main`, `pull`):

```bash
modernize clone-workspace \
  --url https://github.com/myorg/monolith.git \
  --dest /opt/legacy-agent/repos/myorg-monolith \
  --branch main
```

Equivalent manual commands are fine; this is just a small helper.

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

If a worker process dies mid-task, tasks can stay **`in_progress`**. Re-queue stale claims:

```bash
modernize recover-stale --profile /path/to/profile.yaml --older-than-minutes 90
```

---

## 6. Run the agent

```bash
export AWS_REGION=us-east-1          # if using Bedrock
export SLACK_WEBHOOK_URL=...        # optional; enable slack in profile

modernize run-cycle \
  --repo-root /opt/legacy-agent/repos/myorg-monolith \
  --profile /opt/legacy-agent/profile.yaml
```

Typical **cron** (pull then cycle):

```cron
*/30 * * * * modernize clone-workspace --url https://github.com/myorg/monolith.git --dest /opt/legacy-agent/repos/myorg-monolith --branch main && /opt/legacy-agent/.venv/bin/modernize run-cycle --repo-root /opt/legacy-agent/repos/myorg-monolith --profile /opt/legacy-agent/profile.yaml >>/var/log/legacy-agent.log 2>&1
```

---

## 7. Without `gh` (REST + PAT in remote)

Set **`github.use_gh_cli: false`** (default). Then set **`GH_TOKEN`** and the worker uses the HTTPS remote with an embedded token for `git push` and the REST API for PR creation (same as before).

---

## Summary

| Piece | Role |
|-------|------|
| `--dest` clone | Stable copy the agent scans and branches from |
| `clone-workspace` | Refresh `main` (or your base branch) before work |
| `gh auth` + `use_gh_cli` | Simple push + PR from the server |
| `run-cycle` | Discover → worker → PR → Slack |

# Legacy Modernizer

Profile-driven modernization for **many repositories**: each repo has its own YAML profile, optional pattern docs, backlog paths, and automation (cron / registry). **Slack is optional and off by default** (integration exists but is not the focus).

**Primary control plane:** use the **web dashboard** (`modernize-web` + Vite UI) to add repos, edit guidance, run live analysis, open the **Agent** tab to run discover+worker cycles, and optionally enable **autonomous** background scheduling. The `modernize` CLI remains available for automation and advanced operators until you migrate jobs to HTTP (see `modernizer-run-web-job` and `/api/dashboard/repos/{id}/agent-jobs` in OpenAPI).

<img width="1666" height="1001" alt="image" src="https://github.com/user-attachments/assets/883c1e33-8e24-4c03-a6b0-ca9672b193a1" />


Read **[docs/platform-overview.md](docs/platform-overview.md)** for multi-repo flow, monthly discovery, governance checklist, queue/cron, and the planned PR-comment loop. Server setup: [docs/deployment-server.md](docs/deployment-server.md).

## Install (development)

```bash
cd legacy-moderizer
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

**LLM agents:** `agents.governance_llm_enabled` / `agents.discovery_llm_enabled` (defaults on) drive **Bedrock** governance Markdown and post-scan discovery refinement; use `--no-llm` or disable in YAML to force templates / raw regex order only. Worker still runs **Analyst → Architect → Engineer** via the same Bedrock stack.

## CLI and CI (legacy / automation)

The **`modernize`** Typer CLI is still the reference for **scripted** discover/worker/registry flows and matches the examples in GitHub Actions snippets in the docs. For **HTTP-only** automation against a running `modernize-web` instance, install the package and use:

```bash
modernizer-run-web-job --base-url http://127.0.0.1:8765 --repo-id <dashboard-repo-uuid> --kind run_cycle
```

Equivalent `curl` calls are documented in [docs/platform-overview.md](docs/platform-overview.md). A future release may narrow the CLI surface once every workflow is exposed under `/api/dashboard/...`.

```bash
# One repo cycle: discover → worker (PR + validation)
modernize run-cycle --repo-root /path/to/monolith --profile data/profiles/example-php.yaml

# Monthly intake: tag new tasks with YYYY-MM and cap how many enqueue this run
modernize discover --repo-root /path/to/monolith --profile data/profiles/example-php.yaml \
  --collection-month 2026-05 --max-new-tasks 40

# Worker only for that month’s queue
modernize worker --repo-root /path/to/monolith --profile data/profiles/example-php.yaml \
  --collection-month 2026-05 --max-tasks 1

# Governance checklist (do/don’t) from profile + pattern docs
modernize governance --profile data/profiles/example-php.yaml \
  --output data/governance/example.md --pattern-doc docs/repos/example/patterns.md

# Multi-repo registry (copy data/registry.example.yaml → data/registry.yaml)
modernize list-repos --registry data/registry.example.yaml
modernize run-registry --registry data/registry.yaml --collection-month 2026-05
```

**Secrets / config:** `GH_TOKEN` or `GITHUB_REPOSITORY` / `github.repository`, Bedrock (`AWS_REGION`, IAM) when LLM steps run. See deployment docs.

## Web UI (browser)

Run the same flows as the CLI from a **dashboard** (Tailwind + shadcn-style components). Prefer **`?tab=agent`** after onboarding to drive **run_cycle**-equivalent jobs without pasting filesystem paths into curl.

1. **API:** `modernize-web` (listens on `127.0.0.1:8765` by default). OpenAPI: [http://127.0.0.1:8765/docs](http://127.0.0.1:8765/docs). Keep this running while you use the UI.
2. **Frontend:** `cd web && npm install && npm run dev` → [http://localhost:5173](http://localhost:5173). Vite proxies `/api` to the API. The dev proxy uses the same **`MODERNIZER_WEB_HOST`** / **`MODERNIZER_WEB_PORT`** as `modernize-web` (defaults above), so a **502** on `/api/...` usually means the API is not listening on that host/port.

**Journey:** paste a **GitHub URL** → the API **clones** into `MODERNIZER_WEB_DATA/workspaces/<id>/source`, writes **`profile.yaml`** (with `github.repository`, absolute backlog paths, language-specific starter patterns when markers exist), then you add **one long guidance note** (patterns + targets), run **Live analysis**, and use the **Agent** tab to **preflight**, save discover/worker filters, **start the first discover+worker cycle**, and optionally turn on **autonomous** scheduling (server-side interval). Use **Manual paths** only if you already have a checkout. Private repos: set **`GITHUB_TOKEN`** on the API host (HTTPS clone).

**Persistence:** registered repos and pattern intents are stored under **`MODERNIZER_WEB_DATA`** (default: `<cwd>/.modernizer/web_repos.json`). Add `.modernizer/` to `.gitignore` if you do not want local state committed.

Environment (optional):

- **`MODERNIZER_WEB_ROOT`** — absolute root directory; all `repo_root`, `profile`, backlog/runs overrides, registry path, governance paths must resolve under it. Use this whenever the API is not strictly localhost-only.
- **`MODERNIZER_WEB_DIST`** — if set to the absolute path of `web/dist` after `npm run build`, the API process also serves the built UI at `/` (API remains under `/api/...`).
- **`MODERNIZER_WEB_HOST`** / **`MODERNIZER_WEB_PORT`** — bind address and port for `modernize-web`.

## Layout

The backend uses a **src layout**: installable code lives under `src/<package>/` so tests and tools resolve the **same** package the wheel would ship (see `pyproject.toml`: `sources = ["src"]`, `pythonpath = ["src"]` for pytest). The inner folder **`legacy_modernizer/`** is the **Python import root**—it must match `from legacy_modernizer…` everywhere and the `[project.scripts]` entry points (`modernize`, `modernize-web`, `modernizer-run-web-job`). The PyPI-style project name is `legacy-modernizer` (hyphen); Python modules use underscores. Renaming that folder would mean renaming the **package** (large churn across imports, scripts, and docs).

- `src/legacy_modernizer/` — CLI, LangGraph graphs, backlog, GitHub helpers, registry, `web_server.py` (FastAPI), `dashboard/` (`routes/` + `services/` for repos, GitHub import, discovery SSE/jobs), `http_paths.py`.
- `web/` — Vite + React control panel.
- `data/profiles/` — example per-repo profiles.
- `data/registry.example.yaml` — multi-repo manifest template.
- `tests/fixtures/php_monolith/` — minimal PHP tree for tests.

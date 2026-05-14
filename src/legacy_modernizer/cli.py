"""Typer CLI entrypoint."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path

import typer

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.recovery import recover_stale_from_store
from legacy_modernizer.graphs.discovery import run_discover
from legacy_modernizer.graphs.worker import run_worker
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.registry import RegistryFile, governance_output_path, resolve_repo_entry
from legacy_modernizer.services.governance_checklist import write_governance_checklist

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

app = typer.Typer(no_args_is_help=True, add_completion=False)


def _resolve_paths(
    profile: RepoProfile,
    backlog: Path | None,
    runs: Path | None,
) -> tuple[Path, Path]:
    b = backlog or Path(profile.persistence.backlog_path)
    r = runs or Path(profile.persistence.runs_log_path)
    return b, r


@app.command()
def discover(
    repo_root: Path = typer.Option(Path("."), "--repo-root", help="Monolith checkout root."),
    profile: Path = typer.Option(
        Path("data/profiles/example-php.yaml"),
        "--profile",
        help="Path to repo profile YAML.",
    ),
    backlog: Path | None = typer.Option(
        None,
        "--backlog",
        help="Override backlog JSON path (default from profile).",
    ),
    runs: Path | None = typer.Option(
        None,
        "--runs-log",
        help="Override worker_runs.jsonl path (default from profile).",
    ),
    collection_month: str | None = typer.Option(
        None,
        "--collection-month",
        help="YYYY-MM: stamp new tasks with meta.collection_month (monthly intake).",
    ),
    collection_week: str | None = typer.Option(
        None,
        "--collection-week",
        help="ISO week label (e.g. 2026-W20): stamp new tasks with meta.target_week.",
    ),
    max_new_tasks: int | None = typer.Option(
        None,
        "--max-new-tasks",
        help="Cap new tasks produced this discover run (after sort by priority).",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Skip Bedrock discovery refinement (regex scan still runs).",
    ),
) -> None:
    """Scan repository and merge findings into backlog JSON."""
    prof = RepoProfile.load(profile)
    backlog_path, runs_path = _resolve_paths(prof, backlog, runs)
    cm = (collection_month or "").strip() or None
    cw = (collection_week or "").strip() or None
    out = run_discover(
        repo_root.resolve(),
        prof,
        backlog_path,
        runs_path,
        collection_month=cm,
        collection_week=cw,
        max_new_tasks=max_new_tasks,
        dry_run=dry_run,
    )
    env = out.get("envelope")
    n_tasks = len(env.tasks) if env is not None else 0
    typer.echo(
        json.dumps(
            {
                "tasks": n_tasks,
                "backlog": str(backlog_path),
                "collection_month": cm,
                "collection_week": cw,
                "max_new_tasks": max_new_tasks,
            },
            indent=2,
        )
    )


@app.command()
def worker(
    repo_root: Path = typer.Option(Path("."), "--repo-root", help="Monolith checkout root."),
    profile: Path = typer.Option(
        Path("data/profiles/example-php.yaml"),
        "--profile",
        help="Path to repo profile YAML.",
    ),
    backlog: Path | None = typer.Option(None, "--backlog", help="Override backlog JSON path."),
    runs: Path | None = typer.Option(None, "--runs-log", help="Override worker runs log path."),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Simulate without mutating backlog status.",
    ),
    max_tasks: int | None = typer.Option(
        None,
        "--max-tasks",
        help="Tasks to attempt; default is profile.policies.tasks_per_invocation.",
    ),
    collection_month: str | None = typer.Option(
        None,
        "--collection-month",
        help="YYYY-MM: only pick queued tasks with this meta.collection_month (overrides profile).",
    ),
    worker_target_week: str | None = typer.Option(
        None,
        "--worker-target-week",
        help="ISO week (e.g. 2026-W20): only pick queued tasks with this meta.target_week.",
    ),
) -> None:
    """Pick next queued task(s) and run worker pipeline."""
    prof = RepoProfile.load(profile)
    backlog_path, runs_path = _resolve_paths(prof, backlog, runs)
    mt = max_tasks if max_tasks is not None else prof.policies.tasks_per_invocation
    results = run_worker(
        repo_root.resolve(),
        prof,
        backlog_path,
        runs_path,
        dry_run=dry_run,
        max_tasks=mt,
        worker_collection_month=(collection_month or "").strip() or None,
        worker_target_week=(worker_target_week or "").strip() or None,
    )
    typer.echo(json.dumps(results, default=str, indent=2))


@app.command()
def run_cycle(
    repo_root: Path = typer.Option(
        Path("."),
        "--repo-root",
        help="Git clone root of the target repository.",
    ),
    profile: Path = typer.Option(
        Path("data/profiles/example-php.yaml"),
        "--profile",
        help="Path to repo profile YAML.",
    ),
    backlog: Path | None = typer.Option(None, "--backlog", help="Override backlog JSON path."),
    runs: Path | None = typer.Option(None, "--runs-log", help="Override worker runs log path."),
    skip_discover: bool = typer.Option(
        False,
        "--skip-discover",
        help="Only run worker (backlog already up to date).",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Worker dry-run: no git push or PR. Skips LLM discovery refine when discover runs.",
    ),
    max_tasks: int | None = typer.Option(
        None,
        "--max-tasks",
        help="Max backlog tasks per worker run; default profile.policies.tasks_per_invocation.",
    ),
    collection_month: str | None = typer.Option(
        None,
        "--collection-month",
        help="YYYY-MM: discover stamps new tasks; worker only picks tasks for this month.",
    ),
    collection_week: str | None = typer.Option(
        None,
        "--collection-week",
        help="ISO week: discover stamps meta.target_week on new tasks.",
    ),
    worker_target_week: str | None = typer.Option(
        None,
        "--worker-target-week",
        help="Worker only: pick tasks where meta.target_week matches.",
    ),
    max_new_tasks: int | None = typer.Option(
        None,
        "--max-new-tasks",
        help="Discover only: cap new tasks this run (requires --collection-month for meaning).",
    ),
) -> None:
    """Discover legacy code, then worker: gates, subagents, PR, validation."""
    prof = RepoProfile.load(profile)
    backlog_path, runs_path = _resolve_paths(prof, backlog, runs)
    root = repo_root.resolve()
    summary: dict[str, object] = {"repo_root": str(root)}
    cm = (collection_month or "").strip() or None
    cw = (collection_week or "").strip() or None
    wk = (worker_target_week or "").strip() or None
    if not skip_discover:
        d_out = run_discover(
            root,
            prof,
            backlog_path,
            runs_path,
            collection_month=cm,
            collection_week=cw,
            max_new_tasks=max_new_tasks,
            dry_run=dry_run,
        )
        env = d_out.get("envelope")
        summary["discover_tasks"] = len(env.tasks) if env is not None else 0
    mt = max_tasks if max_tasks is not None else prof.policies.tasks_per_invocation
    w_out = run_worker(
        root,
        prof,
        backlog_path,
        runs_path,
        dry_run=dry_run,
        max_tasks=mt,
        worker_collection_month=cm,
        worker_target_week=wk,
    )
    summary["worker_results"] = w_out
    typer.echo(json.dumps(summary, default=str, indent=2))


@app.command()
def governance(
    profile: Path = typer.Option(
        ...,
        "--profile",
        help="Repo profile YAML.",
    ),
    output: Path = typer.Option(
        ...,
        "--output",
        help="Where to write the governance checklist markdown.",
    ),
    pattern_doc: list[Path] = typer.Option(
        [],
        "--pattern-doc",
        help="Markdown path (repeat for multiple files).",
    ),
    repo_root: Path | None = typer.Option(
        None,
        "--repo-root",
        help="Repository checkout; enables repo operator markdown in governance LLM prompts.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Skip Bedrock governance; template unless subagents.run_llm_in_dry_run.",
    ),
    no_llm: bool = typer.Option(
        False,
        "--no-llm",
        help="Force deterministic template; do not call Bedrock.",
    ),
) -> None:
    """Write do/don't + best-practice checklist from profile + optional pattern docs."""
    prof = RepoProfile.load(profile)
    docs = [p.resolve() for p in pattern_doc]
    out = write_governance_checklist(
        prof,
        docs,
        output.resolve(),
        dry_run=dry_run,
        force_template=no_llm,
        repo_root=repo_root.resolve() if repo_root else None,
    )
    typer.echo(json.dumps({"governance": str(out)}, indent=2))


@app.command("list-repos")
def list_repos(
    registry: Path = typer.Option(
        Path("data/registry.yaml"),
        "--registry",
        help="Path to registry YAML.",
    ),
) -> None:
    """List repositories declared in the registry file."""
    reg = RegistryFile.load(registry)
    rows = [
        {"id": r.id, "enabled": r.enabled, "profile": r.profile, "repo_root": r.repo_root}
        for r in reg.repos
    ]
    typer.echo(json.dumps(rows, indent=2))


@app.command("run-registry")
def run_registry(
    registry: Path = typer.Option(
        Path("data/registry.yaml"),
        "--registry",
        help="Path to registry YAML.",
    ),
    repo_id: str | None = typer.Option(
        None,
        "--repo-id",
        help="If set, run only this registry entry id.",
    ),
    skip_discover: bool = typer.Option(
        False,
        "--skip-discover",
        help="Only run worker for each repo.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Worker dry-run for each repo.",
    ),
    max_tasks: int | None = typer.Option(
        None,
        "--max-tasks",
        help="Max worker tasks per repo; default profile.policies.tasks_per_invocation.",
    ),
    collection_month: str | None = typer.Option(
        None,
        "--collection-month",
        help="YYYY-MM for discover stamp + worker filter.",
    ),
    collection_week: str | None = typer.Option(
        None,
        "--collection-week",
        help="ISO week stamped as meta.target_week on discover.",
    ),
    worker_target_week: str | None = typer.Option(
        None,
        "--worker-target-week",
        help="Worker filter on meta.target_week.",
    ),
    max_new_tasks: int | None = typer.Option(
        None,
        "--max-new-tasks",
        help="Discover cap per repo (when discover runs).",
    ),
) -> None:
    """Run discover (+ worker) for each enabled repo in the registry."""
    reg_path = registry.resolve()
    reg = RegistryFile.load(reg_path)
    cm = (collection_month or "").strip() or None
    cw = (collection_week or "").strip() or None
    wk = (worker_target_week or "").strip() or None
    summaries: list[dict[str, object]] = []
    for entry in reg.repos:
        if not entry.enabled:
            continue
        if repo_id and entry.id != repo_id:
            continue
        root, prof = resolve_repo_entry(reg_path, entry)
        backlog_path, runs_path = _resolve_paths(prof, None, None)
        item: dict[str, object] = {"repo_id": entry.id, "repo_root": str(root)}
        mt = max_tasks if max_tasks is not None else prof.policies.tasks_per_invocation
        if not skip_discover:
            run_discover(
                root,
                prof,
                backlog_path,
                runs_path,
                collection_month=cm,
                collection_week=cw,
                max_new_tasks=max_new_tasks,
                dry_run=dry_run,
            )
        w_out = run_worker(
            root,
            prof,
            backlog_path,
            runs_path,
            dry_run=dry_run,
            max_tasks=mt,
            worker_collection_month=cm,
            worker_target_week=wk,
        )
        item["worker_results"] = w_out
        summaries.append(item)
    typer.echo(json.dumps({"registry": str(reg_path), "ran": summaries}, default=str, indent=2))


@app.command("governance-registry")
def governance_registry(
    registry: Path = typer.Option(
        Path("data/registry.yaml"),
        "--registry",
        help="Path to registry YAML.",
    ),
    repo_id: str | None = typer.Option(
        None,
        "--repo-id",
        help="If set, only this entry.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Skip Bedrock for governance generation.",
    ),
    no_llm: bool = typer.Option(
        False,
        "--no-llm",
        help="Force template output for every repo.",
    ),
) -> None:
    """Generate governance markdown for each registry repo from its pattern_docs."""
    reg_path = registry.resolve()
    reg = RegistryFile.load(reg_path)
    written: list[str] = []
    for entry in reg.repos:
        if not entry.enabled:
            continue
        if repo_id and entry.id != repo_id:
            continue
        root, prof = resolve_repo_entry(reg_path, entry)
        out_path = governance_output_path(reg_path, entry)
        doc_paths = []
        base = reg_path.parent
        for rel in entry.pattern_docs:
            p = Path(rel)
            doc_paths.append(p if p.is_absolute() else (base / p).resolve())
        write_governance_checklist(
            prof,
            doc_paths,
            out_path,
            dry_run=dry_run,
            force_template=no_llm,
            repo_root=root,
        )
        written.append(str(out_path))
    typer.echo(json.dumps({"governance_files": written}, indent=2))


@app.command()
def clone_workspace(
    url: str = typer.Option(
        ...,
        "--url",
        help="Git remote URL to clone (HTTPS or SSH).",
    ),
    dest: Path = typer.Option(
        ...,
        "--dest",
        help="Working copy path: `git clone` if missing, else fetch/checkout/pull.",
    ),
    branch: str = typer.Option(
        "main",
        "--branch",
        help="Branch to sync when the directory already exists.",
    ),
) -> None:
    """Keep a local copy of the target repo in a fixed directory (simple server layout)."""
    dest = dest.resolve()
    if dest.exists() and (dest / ".git").is_dir():
        subprocess.run(["git", "-C", str(dest), "fetch", "origin"], check=True)
        subprocess.run(["git", "-C", str(dest), "checkout", branch], check=True)
        subprocess.run(["git", "-C", str(dest), "pull", "origin", branch], check=True)
        typer.echo(json.dumps({"action": "updated", "path": str(dest), "branch": branch}, indent=2))
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", url, str(dest)], check=True)
        typer.echo(json.dumps({"action": "cloned", "path": str(dest)}, indent=2))


@app.command()
def recover_stale(
    profile: Path = typer.Option(
        Path("data/profiles/example-php.yaml"),
        "--profile",
        help="Path to repo profile YAML (for backlog path).",
    ),
    backlog: Path | None = typer.Option(
        None,
        "--backlog",
        help="Override backlog JSON path.",
    ),
    older_than_minutes: int = typer.Option(
        90,
        "--older-than-minutes",
        help="Re-queue in_progress tasks claimed longer ago than this (or with no claim time).",
    ),
) -> None:
    """Re-queue stale `in_progress` tasks (after a crash or killed worker)."""
    prof = RepoProfile.load(profile)
    backlog_path = backlog or Path(prof.persistence.backlog_path)
    store = JsonBacklogStore(backlog_path, Path(prof.persistence.runs_log_path))
    n = recover_stale_from_store(store, older_than_minutes)
    typer.echo(json.dumps({"recovered_tasks": n, "backlog": str(backlog_path)}, indent=2))


def main() -> None:
    try:
        app()
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()

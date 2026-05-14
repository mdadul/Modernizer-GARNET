"""LangGraph: worker pipeline (single task default)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import BacklogTask, WorkerRunRecord
from legacy_modernizer.backlog.recovery import fail_stuck_in_progress_tasks
from legacy_modernizer.graphs.agent_branch import format_agent_branch
from legacy_modernizer.graphs.subagents import run_analyst, run_architect, run_engineer, run_planner
from legacy_modernizer.integrations.gh_cli import (
    gh_available,
    gh_create_issue_comment,
    gh_pr_create,
    gh_set_pull_draft,
    git_push_origin,
)
from legacy_modernizer.integrations.github_client import (
    GitHubClient,
    authenticated_remote_url,
    git_checkout,
    git_checkout_new_branch,
    git_commit_all,
    git_push,
    git_sync_base_branch,
    parse_github_repository,
    parse_pr_number_from_url,
    resolve_token,
)
from legacy_modernizer.integrations.slack_client import notify_pr_created
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.guardrails import assert_write_path_allowed
from legacy_modernizer.services.impact import impact_for_task
from legacy_modernizer.services.preflight import run_repo_preflight
from legacy_modernizer.services.validation_runner import run_validations

logger = logging.getLogger(__name__)


def _github_compare_url(owner: str, repo: str, base: str, head: str) -> str:
    return f"https://github.com/{owner}/{repo}/compare/{base}...{head}"


def _pick_task(state: dict[str, Any]) -> dict[str, Any]:
    store = JsonBacklogStore(Path(state["backlog_path"]), Path(state["runs_path"]))
    profile: RepoProfile = state["profile"]
    env = store.load()
    eff_month = (
        str(state.get("worker_collection_month") or "").strip()
        or profile.policies.worker_collection_month.strip()
    )
    eff_week = (
        str(state.get("worker_target_week") or "").strip()
        or profile.policies.worker_target_week.strip()
    )
    queued_all = sorted(
        [t for t in env.tasks if t.status == "queued"],
        key=lambda t: (t.priority, t.task_id),
    )
    if eff_month:
        queued = [t for t in queued_all if (t.meta or {}).get("collection_month") == eff_month]
        if not queued:
            logger.info("worker.pick: no queued tasks for collection_month=%s", eff_month)
            return {**state, "task": None, "stop": True}
    elif eff_week:
        queued = [t for t in queued_all if (t.meta or {}).get("target_week") == eff_week]
        if not queued:
            logger.info("worker.pick: no queued tasks for target_week=%s", eff_week)
            return {**state, "task": None, "stop": True}
    else:
        queued = queued_all
    if not queued:
        logger.info("worker.pick: empty backlog")
        return {**state, "task": None, "stop": True}
    task = queued[0]
    dry_run = bool(state.get("dry_run"))
    if not dry_run:
        for t in env.tasks:
            if t.task_id == task.task_id:
                t.status = "in_progress"
                meta = dict(t.meta or {})
                meta["claimed_at"] = datetime.now(UTC).isoformat()
                t.meta = meta
        store.save(env)
    logger.info("worker.pick: task_id=%s dry_run=%s", task.task_id, dry_run)
    rid = state.get("run_id") or str(uuid.uuid4())
    return {**state, "task": task, "stop": False, "run_id": rid}


def _route_after_pick(state: dict[str, Any]) -> str:
    if state.get("stop"):
        return "end"
    return "impact"


def _impact_gate(state: dict[str, Any]) -> dict[str, Any]:
    profile = state["profile"]
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    impact = impact_for_task(repo_root, profile, task)
    gt = profile.gate_thresholds
    no_go = False
    reasons: list[str] = []
    if len(impact.callers) > gt.max_callers:
        no_go = True
        reasons.append("too_many_callers")
    if impact.blast_radius > gt.max_blast_radius:
        no_go = True
        reasons.append("blast_radius")
    go = not no_go
    force_draft_pr = False
    if go and impact.critical_path:
        hp = profile.human_loop.critical_path_publish
        if hp == "block":
            no_go = True
            reasons.append("critical_path_requires_human")
        elif hp == "draft_only":
            force_draft_pr = True
    go = not no_go
    logger.info(
        "worker.gate: go=%s reasons=%s critical_path=%s force_draft=%s",
        go,
        reasons,
        impact.critical_path,
        force_draft_pr,
    )
    return {
        **state,
        "impact": impact,
        "go": go,
        "gate_reasons": reasons,
        "force_draft_pr": force_draft_pr,
    }


def _route_after_gate(state: dict[str, Any]) -> str:
    if not state.get("go"):
        return "finalize_no_pr"
    profile = state["profile"]
    if profile.subagents.enabled and profile.subagents.planner_enabled:
        return "planner"
    if profile.subagents.enabled:
        return "analyst"
    return "engineer"


def _planner_node(state: dict[str, Any]) -> dict[str, Any]:
    profile = state["profile"]
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    impact = state["impact"]
    dry_run = bool(state.get("dry_run"))
    out = run_planner(profile, repo_root, task, impact, dry_run=dry_run)
    return {**state, **out}


def _analyst_node(state: dict[str, Any]) -> dict[str, Any]:
    profile = state["profile"]
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    impact = state["impact"]
    dry_run = bool(state.get("dry_run"))
    planner_payload = state.get("planner_payload")
    out = run_analyst(
        profile,
        repo_root,
        task,
        impact,
        dry_run=dry_run,
        planner_payload=planner_payload,
    )
    merged = {**state, **out}
    if not out.get("analyst_go", True):
        reasons = list(state.get("gate_reasons") or [])
        reasons.append("analyst_veto")
        merged["gate_reasons"] = reasons
        merged["go"] = False
    return merged


def _route_after_analyst(state: dict[str, Any]) -> str:
    if state.get("analyst_go", True):
        return "architect"
    return "finalize_no_pr"


def _architect_node(state: dict[str, Any]) -> dict[str, Any]:
    profile = state["profile"]
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    impact = state["impact"]
    dry_run = bool(state.get("dry_run"))
    analyst_report = state.get("analyst_report") or {}
    planner_payload = state.get("planner_payload")
    out = run_architect(
        profile, repo_root, task, impact, analyst_report, dry_run=dry_run,
        planner_payload=planner_payload,
    )
    return {**state, **out}


def _engineer_node(state: dict[str, Any]) -> dict[str, Any]:
    profile = state["profile"]
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    dry_run = bool(state.get("dry_run"))
    out = run_engineer(
        profile,
        repo_root,
        task,
        analyst_report=state.get("analyst_report") or {},
        refactoring_plan=str(state.get("refactoring_plan") or ""),
        architect_payload=state.get("architect_payload") or {},
        dry_run=dry_run,
    )
    return {**state, **out}


def _apply_and_pr(state: dict[str, Any]) -> dict[str, Any]:
    if state.get("dry_run"):
        logger.info("worker.pr: dry_run skip git/github")
        return {**state, "pr_url": None, "branch_compare_url": None, "pr_number": None}
    profile: RepoProfile = state["profile"]
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    owner, repo = parse_github_repository(profile)
    branch = format_agent_branch(profile, task, repo_root)
    git_checkout_new_branch(repo_root, profile.github.base_branch, branch)
    n_writes = 0
    for change in state.get("file_changes") or []:
        rel = change.get("path")
        content = change.get("content")
        if not rel or content is None:
            continue
        assert_write_path_allowed(str(rel), profile.guardrails)
        target = (repo_root / rel).resolve()
        if repo_root not in target.parents and target != repo_root:
            raise ValueError(f"Refusing to write outside repo_root: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(content), encoding="utf-8")
        n_writes += 1
    git_commit_all(
        repo_root,
        f"chore(modernizer): task {task.task_id}",
        allow_empty=not bool(state.get("file_changes")),
    )
    title = f"Modernize {task.pattern_id} ({task.task_id[:8]})"
    plan = str(state.get("refactoring_plan") or "").strip()
    if len(plan) > 6000:
        plan = plan[:6000] + "\n\n… (truncated)"
    analyst = state.get("analyst_report") or {}
    analyst_block = ""
    if isinstance(analyst, dict) and analyst:
        risk = str(analyst.get("risk_notes", ""))[:2000]
        fm = analyst.get("failure_modes") or []
        align = str(analyst.get("modernization_alignment", ""))[:1500]
        opps = analyst.get("modernization_opportunities") or []
        opps_s = ", ".join(str(x) for x in opps[:12])[:2000]
        analyst_block = (
            f"## Analyst\n{risk}\n\nFailure modes: `{fm!s}`\n\n"
            f"**Modernization alignment:** {align or '_(n/a)_'}\n\n"
            f"**Opportunities:** {opps_s or '_(n/a)_'}\n"
        )
    arch = state.get("architect_payload") or {}
    arch_extra = ""
    if isinstance(arch, dict) and arch:
        steps = arch.get("modernization_steps") or []
        apis = arch.get("target_apis") or []
        if steps or apis:
            arch_extra = (
                "\n## Architect — target stack\n"
                f"Steps: `{steps!s}`\n"
                f"APIs: `{apis!s}`\n"
            )
    hl = profile.human_loop
    val_lines: list[str] = []
    if profile.validation_steps:
        val_lines.extend(["## Automated validation (profile)", ""])
        for step in profile.validation_steps[:24]:
            sid = getattr(step, "id", "")
            cmd = getattr(step, "command", "")
            val_lines.append(f"- [ ] `{sid}`: `{cmd[:220]}`")
        val_lines.append("")

    checklist_lines: list[str] = []
    if hl.review_checklist:
        checklist_lines.extend(["## Human review checklist", ""])
        for item in hl.review_checklist:
            line = str(item).strip()
            if line:
                checklist_lines.append(f"- [ ] {line}")
        checklist_lines.append("")

    empty_banner = ""
    if n_writes == 0:
        empty_banner = (
            "## Patch status\n"
            "_No files were written after sanitization — empty or filtered patch. "
            "This PR is opened as **draft** when applicable._\n\n"
        )

    body_lines = [
        f"Task `{task.task_id}`",
        f"Pattern: `{task.pattern_id}`",
        f"Summary: {state.get('refactor_summary','')}",
        "",
        empty_banner,
        analyst_block,
        arch_extra,
        "## Architect plan",
        plan or "_(none)_",
        "",
        *val_lines,
        *checklist_lines,
        "_Automated change — human review required before merge._",
    ]
    body_text = "\n".join(body_lines)

    mode = hl.publish_mode
    branch_only = mode == "branch_only"
    if branch_only:
        is_draft = False
    elif mode == "draft_pr":
        is_draft = True
    else:
        is_draft = bool(state.get("force_draft_pr"))
    if n_writes == 0 and not branch_only:
        is_draft = True

    reviewers = [r.strip() for r in hl.pr_reviewers if r.strip()]
    compare_url = _github_compare_url(owner, repo, profile.github.base_branch, branch)

    if branch_only:
        if profile.github.use_gh_cli:
            if not gh_available():
                raise RuntimeError(
                    "profile.github.use_gh_cli is true but `gh` was not found on PATH. "
                    "Install GitHub CLI or disable use_gh_cli."
                )
            git_push_origin(repo_root, branch)
        else:
            token = resolve_token()
            if not token:
                raise RuntimeError(
                    "GitHub token missing: set GH_TOKEN or GITHUB_TOKEN, "
                    "or use github.use_gh_cli with gh auth for push."
                )
            remote = authenticated_remote_url(token, owner, repo)
            git_push(repo_root, remote, branch)
        return {
            **state,
            "pr_url": None,
            "branch_name": branch,
            "branch_compare_url": compare_url,
            "pr_number": None,
        }

    pr_url: str | None = None
    pr_number: int | None = None
    if profile.github.use_gh_cli:
        if not gh_available():
            raise RuntimeError(
                "profile.github.use_gh_cli is true but `gh` was not found on PATH. "
                "Install GitHub CLI or disable use_gh_cli."
            )
        git_push_origin(repo_root, branch)
        pr_url = gh_pr_create(
            repo_root,
            owner,
            repo,
            head=branch,
            base=profile.github.base_branch,
            title=title,
            body=body_text,
            labels=profile.github.pr_labels,
            draft=is_draft,
            reviewers=reviewers,
        )
        pr_number = parse_pr_number_from_url(pr_url)
    else:
        token = resolve_token()
        if not token:
            raise RuntimeError(
                "GitHub token missing: set GH_TOKEN or GITHUB_TOKEN, or enable github.use_gh_cli "
                "with `gh auth login` / `gh auth setup-git` for push + PR."
            )
        remote = authenticated_remote_url(token, owner, repo)
        git_push(repo_root, remote, branch)
        with GitHubClient(token, owner, repo) as gh:
            pr_url, pr_number = gh.open_pull(
                head=branch,
                base=profile.github.base_branch,
                title=title,
                body=body_text,
                draft=is_draft,
                labels=profile.github.pr_labels,
            )
            gh.request_pr_reviewers(pr_number, reviewers)
    return {
        **state,
        "pr_url": pr_url,
        "branch_name": branch,
        "branch_compare_url": compare_url,
        "pr_number": pr_number,
    }


def _validate_node(state: dict[str, Any]) -> dict[str, Any]:
    profile: RepoProfile = state["profile"]
    repo_root = Path(state["repo_root"])
    outcomes = run_validations(repo_root, profile)
    ok = all(o.ok for o in outcomes) if outcomes else True
    bad = [f"{o.step_id}:exit={o.returncode}" for o in outcomes if not o.ok]
    detail = "; ".join(bad)[:2000] if bad else ""
    return {
        **state,
        "validation_ok": ok,
        "validation_outcomes": outcomes,
        "validation_detail": detail,
    }


def _validation_policy_node(state: dict[str, Any]) -> dict[str, Any]:
    """Apply ``policies.on_validation_failure`` when validation failed after PR creation."""
    if state.get("dry_run") or state.get("validation_ok", True):
        return state
    profile: RepoProfile = state["profile"]
    mode = profile.policies.on_validation_failure
    pr_url = state.get("pr_url")
    pr_number = state.get("pr_number")
    if pr_number is None and isinstance(pr_url, str):
        pr_number = parse_pr_number_from_url(pr_url)
    if pr_number is None:
        logger.warning("validation_policy: no PR number; skipping GitHub side-effects")
        return state
    repo_root = Path(state["repo_root"])
    owner, repo = parse_github_repository(profile)
    detail = str(state.get("validation_detail") or "").strip()[:12000]
    use_gh = profile.github.use_gh_cli and gh_available()
    token = resolve_token()
    if not use_gh and not token:
        logger.warning("validation_policy: no GitHub token and gh unavailable; skipping %s", mode)
        return state
    try:
        if mode == "comment_pr":
            body = (
                "## Automated validation failed\n\n"
                f"```\n{detail or '(no detail)'}\n```\n\n"
                "_This comment was posted by legacy-modernizer per "
                "`policies.on_validation_failure: comment_pr`._"
            )
            if use_gh:
                gh_create_issue_comment(repo_root, owner, repo, pr_number, body[:65500])
            else:
                with GitHubClient(token, owner, repo) as gh:
                    gh.create_issue_comment(pr_number, body[:65500])
        elif mode == "draft_pr":
            if use_gh:
                gh_set_pull_draft(repo_root, owner, repo, pr_number, draft=True)
            else:
                with GitHubClient(token, owner, repo) as gh:
                    gh.set_pull_draft(pr_number, draft=True)
    except Exception as e:  # noqa: BLE001
        logger.warning("validation_policy GitHub action failed: %s", e)
    return state


def _notify_slack_node(state: dict[str, Any]) -> dict[str, Any]:
    if state.get("dry_run"):
        return {**state, "slack_notified": False}
    profile: RepoProfile = state["profile"]
    if not profile.slack.enabled:
        return {**state, "slack_notified": False}
    pr_url = state.get("pr_url")
    compare = state.get("branch_compare_url")
    task = state.get("task")
    if (not pr_url and not compare) or not isinstance(task, BacklogTask):
        return {**state, "slack_notified": False}
    validation_ok = bool(state.get("validation_ok", True))
    title = f"Modernize {task.pattern_id} ({task.task_id[:8]})"
    try:
        ok = notify_pr_created(
            profile,
            pr_url=pr_url if isinstance(pr_url, str) else None,
            branch_compare_url=compare if isinstance(compare, str) else None,
            task=task,
            title=title,
            validation_ok=validation_ok,
        )
        return {**state, "slack_notified": ok}
    except Exception as e:  # noqa: BLE001
        logger.warning("Slack notification failed: %s", e)
        return {**state, "slack_notified": False, "slack_error": str(e)}


def _finalize(state: dict[str, Any]) -> dict[str, Any]:
    store = JsonBacklogStore(Path(state["backlog_path"]), Path(state["runs_path"]))
    run_id = state.get("run_id") or str(uuid.uuid4())
    started = datetime.now(UTC).isoformat()
    task: BacklogTask | None = state.get("task")
    if not task:
        return {**state, "final_outcome": "noop"}

    validation_ok = bool(state.get("validation_ok", True))
    new_status = "done" if validation_ok else "error"
    pr_url = state.get("pr_url")
    vd = str(state.get("validation_detail") or "").strip()
    fail_detail = (vd or None) if not validation_ok else None
    fail_stage = "validate" if not validation_ok else None

    env = store.load()
    for t in env.tasks:
        if t.task_id == task.task_id:
            t.status = new_status
            t.pr_url = pr_url
            t.branch_name = state.get("branch_name")
            t.last_error = None if validation_ok else (fail_detail or "validation_failed")[:2000]
    store.save(env)
    store.append_run(
        WorkerRunRecord(
            run_id=run_id,
            task_id=task.task_id,
            started_at=started,
            outcome=new_status,
            pr_url=pr_url if isinstance(pr_url, str) else None,
            failure_stage=fail_stage,
            detail=fail_detail,
        )
    )
    if not bool(state.get("dry_run")):
        profile: RepoProfile = state["profile"]
        repo_root = Path(state["repo_root"])
        try:
            git_checkout(repo_root, profile.github.base_branch)
        except Exception as exc:  # noqa: BLE001
            logger.warning("worker.finalize: could not checkout base branch: %s", exc)
    return {**state, "final_outcome": new_status}


def _finalize_no_pr(state: dict[str, Any]) -> dict[str, Any]:
    """Blocked before PR — persist status unless dry_run."""
    dry_run = bool(state.get("dry_run"))
    store = JsonBacklogStore(Path(state["backlog_path"]), Path(state["runs_path"]))
    run_id = state.get("run_id") or str(uuid.uuid4())
    started = datetime.now(UTC).isoformat()
    task: BacklogTask | None = state.get("task")
    if dry_run and task:
        store.append_run(
            WorkerRunRecord(
                run_id=run_id,
                task_id=task.task_id,
                started_at=started,
                outcome="dry_run_no_go",
                pr_url=None,
            )
        )
        return {**state, "final_outcome": "dry_run_no_go"}
    if task and not dry_run:
        env = store.load()
        for t in env.tasks:
            if t.task_id == task.task_id:
                t.status = "blocked"
                t.last_error = ",".join(state.get("gate_reasons") or ["no_go"])
        store.save(env)
        store.append_run(
            WorkerRunRecord(
                run_id=run_id,
                task_id=task.task_id,
                started_at=started,
                outcome="blocked",
                pr_url=None,
                failure_stage="gate",
                detail=",".join(state.get("gate_reasons") or ["no_go"])[:2000],
            )
        )
    return {**state, "final_outcome": "blocked"}


def _route_after_engineer(state: dict[str, Any]) -> str:
    if state.get("dry_run"):
        return "finalize_dry"
    return "pr"


def _finalize_dry(state: dict[str, Any]) -> dict[str, Any]:
    store = JsonBacklogStore(Path(state["backlog_path"]), Path(state["runs_path"]))
    run_id = state.get("run_id") or str(uuid.uuid4())
    started = datetime.now(UTC).isoformat()
    task: BacklogTask | None = state.get("task")
    if task:
        store.append_run(
            WorkerRunRecord(
                run_id=run_id,
                task_id=task.task_id,
                started_at=started,
                outcome="dry_run_go_path",
                pr_url=None,
            )
        )
    return {**state, "final_outcome": "dry_run_go_path"}


def build_worker_graph() -> Any:
    g = StateGraph(dict)
    g.add_node("pick", _pick_task)
    g.add_node("impact_gate", _impact_gate)
    g.add_node("planner", _planner_node)
    g.add_node("analyst", _analyst_node)
    g.add_node("architect", _architect_node)
    g.add_node("engineer", _engineer_node)
    g.add_node("pr", _apply_and_pr)
    g.add_node("validate", _validate_node)
    g.add_node("validation_policy", _validation_policy_node)
    g.add_node("notify_slack", _notify_slack_node)
    g.add_node("finalize", _finalize)
    g.add_node("finalize_no_pr", _finalize_no_pr)
    g.add_node("finalize_dry", _finalize_dry)

    g.add_edge(START, "pick")
    g.add_conditional_edges("pick", _route_after_pick, {"end": END, "impact": "impact_gate"})
    g.add_conditional_edges(
        "impact_gate",
        _route_after_gate,
        {
            "finalize_no_pr": "finalize_no_pr",
            "planner": "planner",
            "analyst": "analyst",
            "engineer": "engineer",
        },
    )
    g.add_edge("planner", "analyst")
    g.add_conditional_edges(
        "analyst",
        _route_after_analyst,
        {"architect": "architect", "finalize_no_pr": "finalize_no_pr"},
    )
    g.add_edge("architect", "engineer")
    g.add_conditional_edges(
        "engineer",
        _route_after_engineer,
        {"finalize_dry": "finalize_dry", "pr": "pr"},
    )
    g.add_edge("pr", "validate")
    g.add_edge("validate", "validation_policy")
    g.add_edge("validation_policy", "notify_slack")
    g.add_edge("notify_slack", "finalize")
    g.add_edge("finalize", END)
    g.add_edge("finalize_no_pr", END)
    g.add_edge("finalize_dry", END)
    return g.compile()


def run_worker(
    repo_root: Path,
    profile: RepoProfile,
    backlog_path: Path,
    runs_path: Path,
    *,
    dry_run: bool,
    max_tasks: int,
    worker_collection_month: str | None = None,
    worker_target_week: str | None = None,
) -> list[dict[str, Any]]:
    """Run worker up to max_tasks (default 1)."""
    results: list[dict[str, Any]] = []
    store = JsonBacklogStore(backlog_path, runs_path)
    root = repo_root.resolve()
    month_kw = (worker_collection_month or "").strip()
    week_kw = (worker_target_week or "").strip()
    for _ in range(max(1, max_tasks)):
        run_id = str(uuid.uuid4())
        try:
            if not dry_run:
                run_repo_preflight(root, profile)
                if profile.github.sync_before_task:
                    git_sync_base_branch(
                        root,
                        remote=profile.github.remote_name.strip() or "origin",
                        base_branch=profile.github.base_branch,
                        strategy=profile.github.sync_strategy,
                    )
            graph = build_worker_graph()
            payload: dict[str, Any] = {
                "repo_root": str(root),
                "profile": profile,
                "backlog_path": str(backlog_path),
                "runs_path": str(runs_path),
                "dry_run": dry_run,
                "run_id": run_id,
            }
            if month_kw:
                payload["worker_collection_month"] = month_kw
            if week_kw:
                payload["worker_target_week"] = week_kw
            out = graph.invoke(payload)
        except Exception as e:
            logger.exception("worker graph failed")
            if not dry_run:
                fail_stuck_in_progress_tasks(store, run_id=run_id, error_message=str(e))
                try:
                    git_checkout(root, profile.github.base_branch)
                except Exception:
                    logger.warning("post-failure checkout to base failed", exc_info=True)
            raise
        results.append(out)
        if out.get("stop"):
            break
    return results

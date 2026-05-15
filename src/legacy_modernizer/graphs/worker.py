"""LangGraph: worker pipeline (single task default)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.graph import END, START, StateGraph

from legacy_modernizer.backlog.json_store import JsonBacklogStore
from legacy_modernizer.backlog.models import BacklogTask, WorkerRunRecord
from legacy_modernizer.backlog.recovery import fail_stuck_in_progress_tasks
from legacy_modernizer.graphs.agent_branch import format_agent_branch
from legacy_modernizer.graphs.subagents import run_engineer
from legacy_modernizer.graphs.subagents.code_reviewer import run_code_reviewer
from legacy_modernizer.graphs.supervisor import build_supervisor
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


def _resolve_github_push_mode(profile: RepoProfile) -> str:
    """Return ``'gh_cli'`` or ``'token'`` — whichever is usable on this machine.

    Resolution order:
    1. ``use_gh_cli=True`` + ``gh`` on PATH → gh_cli  (preferred for local dev)
    2. ``use_gh_cli=True`` + ``gh`` missing but token set → token  (warn + fall back)
    3. ``use_gh_cli=False`` + token set → token
    4. ``use_gh_cli=False`` + no token but ``gh`` on PATH → gh_cli  (auto-upgrade)
    5. Nothing usable → raise with a clear setup message
    """
    want_gh = profile.github.use_gh_cli
    gh_on_path = gh_available()
    token = resolve_token()

    if want_gh:
        if gh_on_path:
            return "gh_cli"
        if token:
            logger.warning(
                "github.use_gh_cli=true but `gh` was not found on PATH; "
                "falling back to GH_TOKEN / GITHUB_TOKEN. "
                "Run `brew install gh && gh auth login` to use the preferred local path."
            )
            return "token"
        raise RuntimeError(
            "`gh` was not found on PATH and no GH_TOKEN / GITHUB_TOKEN is set. "
            "Run `gh auth login` to authenticate, or export GH_TOKEN."
        )
    else:
        if token:
            return "token"
        if gh_on_path:
            logger.info(
                "github.use_gh_cli is false but no token is set and `gh` is available; "
                "switching to gh CLI automatically. "
                "Set github.use_gh_cli: true in the profile to make this explicit."
            )
            return "gh_cli"
        raise RuntimeError(
            "GitHub auth missing: export GH_TOKEN / GITHUB_TOKEN, or set "
            "github.use_gh_cli: true in the profile and run `gh auth login`."
        )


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
    if profile.subagents.enabled:
        return "supervisor"
    return "engineer"


def _supervisor_node(state: dict[str, Any]) -> dict[str, Any]:
    profile = state["profile"]
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    impact = state["impact"]
    dry_run = bool(state.get("dry_run"))
    finding = task.findings[0] if task.findings else None
    try:
        supervisor, store, ctx = build_supervisor(
            profile, repo_root, task, impact, dry_run=dry_run
        )
        user_msg = (
            f"Orchestrate modernization for task {task.task_id}.\n"
            f"Pattern: {task.pattern_id}\n"
            f"File: {finding.file_path if finding else '(none)'}\n"
            "Call planner_tool → analyst_tool → architect_tool (if go) → engineer_tool (if go)."
        )
        supervisor.invoke(
            {"messages": [HumanMessage(user_msg)]},
            config={"configurable": {"context": ctx}},
        )

        def _get(key: str) -> Any:
            item = store.get(("pipeline", task.task_id), key)
            return item.value if item else None

        planner_payload = _get("planner_payload") or {}
        analyst_report = _get("analyst_report") or {}
        analyst_go_val = _get("analyst_go")
        analyst_go = analyst_go_val if analyst_go_val is not None else True
        architect_payload = _get("architect_payload") or {}
        engineer_output = _get("engineer_output") or {}

        file_changes = engineer_output.get("file_changes") or []
        refactoring_plan = str(architect_payload.get("refactoring_plan") or "")
        refactor_summary = str(engineer_output.get("refactor_summary") or "")
        scope_relaxed = bool(engineer_output.get("scope_relaxed"))

        merged: dict[str, Any] = {
            **state,
            "planner_payload": planner_payload,
            "analyst_report": analyst_report,
            "analyst_go": analyst_go,
            "architect_payload": architect_payload,
            "file_changes": file_changes,
            "refactoring_plan": refactoring_plan,
            "refactor_summary": refactor_summary,
            "scope_relaxed": scope_relaxed,
        }
        if not analyst_go:
            reasons = list(state.get("gate_reasons") or [])
            reasons.append("analyst_veto")
            merged["gate_reasons"] = reasons
            merged["go"] = False
        return merged
    except Exception as exc:
        logger.error("supervisor node failed: %s", exc, exc_info=True)
        return {
            **state,
            "planner_payload": None,
            "analyst_report": {},
            "analyst_go": False,
            "architect_payload": {},
            "file_changes": [],
            "refactoring_plan": "",
            "refactor_summary": "",
            "scope_relaxed": False,
            "supervisor_error": str(exc),
            "go": False,
            "gate_reasons": list(state.get("gate_reasons") or []) + ["supervisor_error"],
        }


def _route_after_supervisor(state: dict[str, Any]) -> str:
    if not state.get("analyst_go", True) or state.get("supervisor_error"):
        return "finalize_no_pr"
    if state.get("engineer_error"):
        return "finalize_dry"
    if not state.get("file_changes"):
        return "finalize_no_pr"
    return "code_review"


def _engineer_node(state: dict[str, Any]) -> dict[str, Any]:
    profile = state["profile"]
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    dry_run = bool(state.get("dry_run"))
    try:
        out = run_engineer(
            profile,
            repo_root,
            task,
            analyst_report=state.get("analyst_report") or {},
            refactoring_plan=str(state.get("refactoring_plan") or ""),
            architect_payload=state.get("architect_payload") or {},
            dry_run=dry_run,
        )
        merged = {**state, **out}
        if not out.get("file_changes"):
            reasons = list(state.get("gate_reasons") or []) + ["empty_patch"]
            merged["gate_reasons"] = reasons
        return merged
    except Exception as exc:
        logger.error("engineer node failed: %s", exc, exc_info=True)
        return {
            **state,
            "file_changes": [],
            "refactor_summary": "",
            "scope_relaxed": False,
            "engineer_error": str(exc),
        }


def _code_review_node(state: dict[str, Any]) -> dict[str, Any]:
    profile: RepoProfile = state["profile"]
    if not profile.subagents.code_review_enabled:
        return {**state, "code_review_approved": True, "code_review_feedback": ""}
    file_changes = state.get("file_changes") or []
    if not file_changes:
        return {**state, "code_review_approved": True, "code_review_feedback": ""}
    repo_root = Path(state["repo_root"])
    task: BacklogTask = state["task"]
    impact = state.get("impact")
    architect_payload = state.get("architect_payload") or {}
    dry_run = bool(state.get("dry_run"))
    try:
        result = run_code_reviewer(
            profile,
            repo_root,
            task,
            impact,
            file_changes=file_changes,
            architect_payload=architect_payload,
            dry_run=dry_run,
        )
        approved = result.get("approved", True)
        feedback = result.get("feedback", "")
        reasons = list(state.get("gate_reasons") or [])
        if not approved:
            reasons.append("code_review_rejected")
        logger.info(
            "worker.code_review: approved=%s scope_violation=%s",
            approved,
            result.get("scope_violation"),
        )
        return {
            **state,
            "code_review_approved": approved,
            "code_review_feedback": feedback,
            "gate_reasons": reasons,
        }
    except Exception as exc:
        logger.warning("code_review_node failed (pass-through): %s", exc, exc_info=True)
        return {**state, "code_review_approved": True, "code_review_feedback": ""}


def _route_after_code_review(state: dict[str, Any]) -> str:
    if not state.get("code_review_approved", True):
        return "finalize_no_pr"
    if state.get("dry_run"):
        return "finalize_dry"
    return "pr"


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
        if not rel or not content:
            continue
        assert_write_path_allowed(str(rel), profile.guardrails)
        target = (repo_root / rel).resolve()
        if repo_root not in target.parents and target != repo_root:
            raise ValueError(f"Refusing to write outside repo_root: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(content), encoding="utf-8")
        n_writes += 1
    if n_writes == 0:
        logger.error("worker.pr: reached _apply_and_pr with no file changes — aborting push")
        try:
            git_checkout(repo_root, profile.github.base_branch)
        except Exception:
            pass
        return {**state, "pr_url": None, "branch_compare_url": None, "pr_number": None}
    committed = git_commit_all(
        repo_root,
        f"chore(modernizer): task {task.task_id}",
        allow_empty=False,
    )
    if not committed and n_writes > 0:
        logger.warning(
            "worker.pr: %d file(s) written but git found no diff — "
            "engineer output is identical to repo HEAD; skipping push",
            n_writes,
        )
        return {
            **state,
            "pr_url": None,
            "branch_name": branch,
            "branch_compare_url": None,
            "pr_number": None,
        }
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

    scope_relaxed_banner = ""
    if state.get("scope_relaxed"):
        scope_relaxed_banner = (
            "## ⚠ Scope relaxed\n"
            "_The engineer's initial output fell outside the architect's `files_to_touch` list. "
            "The path filter was relaxed automatically. Changes may exceed the planned scope — "
            "**review carefully before merging.**_\n\n"
        )

    body_lines = [
        f"Task `{task.task_id}`",
        f"Pattern: `{task.pattern_id}`",
        f"Summary: {state.get('refactor_summary','')}",
        "",
        empty_banner,
        scope_relaxed_banner,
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

    push_mode = _resolve_github_push_mode(profile)

    if branch_only:
        if push_mode == "gh_cli":
            git_push_origin(repo_root, branch)
        else:
            token = resolve_token()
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
    if push_mode == "gh_cli":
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
    try:
        push_mode = _resolve_github_push_mode(profile)
    except RuntimeError as e:
        logger.warning("validation_policy: GitHub auth unavailable; skipping %s: %s", mode, e)
        return state
    try:
        if mode == "comment_pr":
            body = (
                "## Automated validation failed\n\n"
                f"```\n{detail or '(no detail)'}\n```\n\n"
                "_This comment was posted by legacy-modernizer per "
                "`policies.on_validation_failure: comment_pr`._"
            )
            if push_mode == "gh_cli":
                gh_create_issue_comment(repo_root, owner, repo, pr_number, body[:65500])
            else:
                token = resolve_token()
                with GitHubClient(token, owner, repo) as gh:
                    gh.create_issue_comment(pr_number, body[:65500])
        elif mode == "draft_pr":
            if push_mode == "gh_cli":
                gh_set_pull_draft(repo_root, owner, repo, pr_number, draft=True)
            else:
                token = resolve_token()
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
        reasons = state.get("gate_reasons") or ["no_go"]
        analyst_report = state.get("analyst_report") or {}
        refactoring_plan = str(state.get("refactoring_plan") or "").strip()
        node_error = state.get("analyst_error") or state.get("architect_error")
        failure_stage = "gate"
        if "empty_patch" in reasons:
            failure_stage = "engineer"
        elif "analyst_error" in reasons:
            failure_stage = "analyst"
        elif "architect_error" in reasons:
            failure_stage = "architect"

        detail_parts: list[str] = ["Reasons: " + ", ".join(reasons)]
        risk = str(analyst_report.get("risk_notes") or "").strip()
        if risk:
            detail_parts.append(f"Risk: {risk[:400]}")
        fm = analyst_report.get("failure_modes") or []
        if fm:
            detail_parts.append(f"Failure modes: {str(fm)[:300]}")
        rationale = str(analyst_report.get("rationale") or "").strip()
        if rationale:
            detail_parts.append(f"Analyst rationale: {rationale[:400]}")
        if "empty_patch" in reasons and refactoring_plan:
            detail_parts.append(f"Architect plan: {refactoring_plan[:600]}")
        if node_error:
            detail_parts.append(f"Error: {node_error[:200]}")
        detail = " | ".join(detail_parts)
        detail = detail[:2000]
        env = store.load()
        for t in env.tasks:
            if t.task_id == task.task_id:
                t.status = "blocked"
                t.last_error = detail
        store.save(env)
        store.append_run(
            WorkerRunRecord(
                run_id=run_id,
                task_id=task.task_id,
                started_at=started,
                outcome="blocked",
                pr_url=None,
                failure_stage=failure_stage,
                detail=detail,
            )
        )
    return {**state, "final_outcome": "blocked"}


def _route_after_engineer(state: dict[str, Any]) -> str:
    if state.get("engineer_error"):
        return "finalize_dry"
    if state.get("dry_run"):
        return "finalize_dry"
    if not state.get("file_changes"):
        return "finalize_no_pr"
    return "code_review"


def _finalize_dry(state: dict[str, Any]) -> dict[str, Any]:
    store = JsonBacklogStore(Path(state["backlog_path"]), Path(state["runs_path"]))
    run_id = state.get("run_id") or str(uuid.uuid4())
    started = datetime.now(UTC).isoformat()
    task: BacklogTask | None = state.get("task")
    engineer_error = state.get("engineer_error")
    outcome = "engineer_error" if engineer_error else "dry_run_go_path"
    if task:
        store.append_run(
            WorkerRunRecord(
                run_id=run_id,
                task_id=task.task_id,
                started_at=started,
                outcome=outcome,
                pr_url=None,
                failure_stage="engineer" if engineer_error else None,
                detail=str(engineer_error)[:2000] if engineer_error else None,
            )
        )
    return {**state, "final_outcome": outcome}


def build_worker_graph() -> Any:
    g = StateGraph(dict)
    g.add_node("pick", _pick_task)
    g.add_node("impact_gate", _impact_gate)
    g.add_node("supervisor", _supervisor_node)
    g.add_node("engineer", _engineer_node)
    g.add_node("code_review", _code_review_node)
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
            "supervisor": "supervisor",
            "engineer": "engineer",
        },
    )
    g.add_conditional_edges(
        "supervisor",
        _route_after_supervisor,
        {
            "finalize_dry": "finalize_dry",
            "finalize_no_pr": "finalize_no_pr",
            "code_review": "code_review",
        },
    )
    g.add_conditional_edges(
        "engineer",
        _route_after_engineer,
        {
            "finalize_dry": "finalize_dry",
            "finalize_no_pr": "finalize_no_pr",
            "code_review": "code_review",
        },
    )
    g.add_conditional_edges(
        "code_review",
        _route_after_code_review,
        {
            "pr": "pr",
            "finalize_no_pr": "finalize_no_pr",
            "finalize_dry": "finalize_dry",
        },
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

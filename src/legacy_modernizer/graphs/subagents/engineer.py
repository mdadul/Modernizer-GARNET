"""Engineer subagent: emit file_changes JSON from plan + context."""

from __future__ import annotations

import json
import logging
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from typing import Any

from legacy_modernizer.backlog.models import BacklogTask, Finding
from legacy_modernizer.graphs.llm_utils import (
    invoke_llm_json,
    invoke_llm_json_with_tools,
    maybe_repair_llm_json,
)
from legacy_modernizer.graphs.repo_prefetch import build_engineer_prefetch_block
from legacy_modernizer.graphs.subagent_schemas import (
    engineer_changes_as_dicts,
    parse_engineer_output,
)
from legacy_modernizer.graphs.subagents.context import read_surrounding_context
from legacy_modernizer.graphs.subagents.modernization_context import (
    build_modernization_context,
    engineer_modernization_system_suffix,
)
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.guardrails import GuardrailError, assert_write_path_allowed
from legacy_modernizer.tools.agent_tools import execute_run_linter, make_engineer_tools

logger = logging.getLogger(__name__)

_JSON_DISCIPLINE = """
## Output format (mandatory)
- Respond with **one raw JSON object only**. Do not wrap it in markdown fences or prose.
- Use UTF-8. Every string must be valid JSON (escape internal double quotes and newlines).
- `file_changes` is an array of objects, each with exactly `"path"` and `"content"` (string).
- `path` is **repository-relative** using forward slashes (e.g. `src/Foo.php`), never absolute.
- `content` is the **entire** new file body for that path. Prefer the smallest set of files that \
implements the plan; do not rewrite unrelated modules.
- If you cannot safely change code, return `"file_changes": []` and explain in `summary`.

## Code quality rules
- If you are unsure about a function signature or caller expectations, use `read_file` to check \
related files before writing your final output.
- Preserve all public method signatures unless the Architect plan explicitly says otherwise.
- Do not add TODO comments — either implement it or leave the existing code unchanged.
- Resolve any linter feedback (if provided in context) before finalizing.
- Align changes with **Profile validation** commands in the user context when present; \
the Architect `test_strategy` is your verification intent — do not introduce patterns that \
would obviously fail those checks.
"""

SYSTEM_SIMPLE = """You are a cautious refactoring assistant. Respond ONLY with a single JSON \
object with keys `file_changes` (array of {path, content}) and `summary` (string).
Each `content` must be the complete new file body for that path.

Rules:
- Only change what the task requires. Preserve all unrelated code exactly.
- Preserve ALL public method signatures unless explicitly told to change them.
- Match the file's existing indentation and coding style.
- Do NOT add comments, TODOs, or debug output.
- If you cannot safely make a change, return `"file_changes": []` and explain in `summary`.

## Required tool usage before writing file_changes
1. Use `list_directory_tree` to orient yourself in the module.
2. Use `find_symbol` to locate the definition you are changing, then `read_file_range` to \
   read only the relevant section.
3. Use `search_code` to verify you are not missing other call sites.
4. Use `run_linter` after producing each file change to validate syntax — fix all errors.
""" + _JSON_DISCIPLINE

SYSTEM_TEAM = """You are an expert software engineer implementing a focused modernization task. \
Your output becomes a PR — it must be production-ready, not a draft.

Respond ONLY with a single JSON object:
  {"file_changes": [{"path": "repo-relative/path", "content": "complete new file body"}], "summary": "string"}

## Non-negotiable rules
- `content` is the **entire** new file body. Never a partial snippet or a diff.
- Only change what the plan requires. Preserve all unrelated code exactly.
- Preserve ALL public method signatures, interfaces, and return types unless the plan \
  explicitly says to change them.
- Match the existing file's indentation, quote style, and import ordering exactly.
- Do NOT add TODO comments, logging, or debug prints.
- Do NOT introduce new dependencies without noting it in `summary`.
- If a subtask cannot be safely completed, explain in `summary` and skip it rather than \
  producing broken code.

## Scope rules
- Stay within the Architect's `files_to_touch` list plus the primary finding file.
- Use `find_imports` to check if any importer of the changed symbol also needs updating; \
  if yes and the file is within scope, include it.
- Do NOT touch files outside scope even if they reference the changed symbol.

## Required tool sequence (do NOT skip)
1. **`list_directory_tree`** — orient yourself in the module before touching anything.
2. **`find_symbol`** — locate the EXACT definition (file + line) of every symbol you will change.
3. **`read_file_range`** — read only the relevant section of each file (use line numbers \
   from find_symbol). Also read 1-2 related files to match style/conventions.
4. **`find_imports`** — identify every file that imports the changed symbol; update \
   callers if they are within Architect scope.
5. **`search_code`** — verify you have found ALL usages of the old pattern before writing.
6. **`run_linter`** — run the linter on every file you changed; fix all reported errors \
   before finalizing.

## Code quality bar
- Apply the exact before→after transformation shown in `code_patterns` (if provided).
- The linter must report no errors for all changed files.
- Changed functions must still pass their existing test cases (check related tests if provided).
- Never leave the file in a worse state than you found it.
""" + _JSON_DISCIPLINE


def _engineer_system_prompt(profile: RepoProfile, repo_root: Path | None = None) -> str:
    base = SYSTEM_TEAM if profile.subagents.enabled else SYSTEM_SIMPLE
    suffix = engineer_modernization_system_suffix(profile, repo_root)
    if suffix:
        return f"{base}\n\n{suffix}"
    return base


def _safe_repo_relative_path(raw: str, repo_root: Path) -> str | None:
    raw = raw.strip().replace("\\", "/")
    if not raw:
        return None
    root = repo_root.resolve()
    p = PurePosixPath(raw)
    if p.is_absolute():
        try:
            resolved = Path(raw).expanduser().resolve()
            rel = resolved.relative_to(root)
        except (ValueError, OSError):
            return None
        return rel.as_posix()
    if ".." in p.parts:
        return None
    try:
        target = (repo_root / raw).resolve()
        rel = target.relative_to(root)
    except (ValueError, OSError):
        return None
    return rel.as_posix()


def _write_allowlist_ok(rel: str, patterns: list[str]) -> bool:
    if not patterns:
        return True
    rel_posix = rel.replace("\\", "/")
    return any(fnmatch(rel_posix, pat) for pat in patterns if pat.strip())


def sanitize_engineer_file_changes(
    changes: list[Any],
    profile: RepoProfile,
    repo_root: Path,
    *,
    architect_files: list[Any],
    finding_rel: str | None,
    enforce_architect_paths: bool = False,
) -> tuple[list[dict[str, str]], list[str]]:
    """Normalize paths, guardrails, optional Architect scope; dedupe paths (last wins)."""
    warnings: list[str] = []
    gr = profile.guardrails
    max_bytes = max(4096, gr.max_engineer_file_bytes)
    max_files = max(1, gr.max_patch_files_per_task)
    allow_patterns = [p.strip() for p in gr.write_glob_allowlist if p.strip()]

    allowed: set[str] | None = None
    raw_files = [f for f in (architect_files or []) if isinstance(f, str) and f.strip()]
    if enforce_architect_paths and profile.subagents.enabled and raw_files:
        allowed = set()
        for f in raw_files:
            n = _safe_repo_relative_path(f, repo_root)
            if n:
                allowed.add(n)
        fr = _safe_repo_relative_path(finding_rel, repo_root) if finding_rel else None
        if fr:
            allowed.add(fr)

    buckets: dict[str, str] = {}
    order: list[str] = []

    for ch in changes or []:
        if not isinstance(ch, dict):
            continue
        rel_raw = ch.get("path")
        content = ch.get("content")
        if not isinstance(rel_raw, str):
            continue
        rel = _safe_repo_relative_path(rel_raw, repo_root)
        if rel is None:
            warnings.append(f"unsafe_path:{rel_raw!r}")
            continue
        try:
            assert_write_path_allowed(rel, profile.guardrails)
        except GuardrailError as err:
            warnings.append(f"guardrail:{rel}:{err}")
            continue
        if not _write_allowlist_ok(rel, allow_patterns):
            warnings.append(f"write_allowlist_rejected:{rel}")
            continue
        if allowed is not None and rel not in allowed:
            warnings.append(f"outside_architect_scope:{rel}")
            continue
        if not isinstance(content, str):
            content = str(content)
        if not content.strip():
            warnings.append(f"empty_content:{rel}")
            continue
        if len(content.encode("utf-8")) > max_bytes:
            warnings.append(f"too_large:{rel}")
            continue
        if rel not in order:
            order.append(rel)
        buckets[rel] = content

    out = [{"path": p, "content": buckets[p]} for p in order]
    if len(out) > max_files:
        warnings.append(f"truncated_to_max_patch_files:{len(out)}->{max_files}")
        out = out[:max_files]
    return (out, warnings)


_LINTER_COMMANDS: dict[str, str] = {
    "php": "php -l {path}",
    "python": "python -m py_compile {path}",
    "javascript": "node --check {path}",
    "typescript": "npx --yes tsc --noEmit --allowJs {path}",
}


def _collect_linter_feedback(
    file_changes: list[dict[str, Any]],
    repo_root: Path,
    profile: RepoProfile,
) -> str:
    """Run language-appropriate linter on changed files; return feedback string."""
    from legacy_modernizer.services.language_detector import resolve_language

    lang = resolve_language(
        profile.language,
        getattr(getattr(profile, "language_detection", None), "auto_detect", True),
        repo_root,
    )
    tmpl = _LINTER_COMMANDS.get(lang, "")
    if not tmpl:
        return ""

    feedback_parts: list[str] = []
    for ch in file_changes:
        rel = ch.get("path", "")
        if not rel:
            continue
        cmd = tmpl.replace("{path}", rel)
        result = execute_run_linter(cmd, 20, repo_root, profile)
        if result and "OK" not in result[:20]:
            feedback_parts.append(f"{rel}: {result[:600]}")
        if len("\n".join(feedback_parts)) > 3000:
            feedback_parts.append("… (lint output truncated)")
            break

    return "\n".join(feedback_parts)


def _invoke_engineer_round(
    profile: RepoProfile,
    repo_root: Path,
    finding: Finding,
    *,
    analyst_report: dict[str, Any],
    refactoring_plan: str,
    architect_payload: dict[str, Any],
    ctx: str,
    mod: str,
    system: str,
    prefetch_block: str,
    subtask_hint: str,
    linter_feedback: str = "",
    task_intent: str = "",
) -> dict[str, Any]:
    raw_ft = (architect_payload or {}).get("files_to_touch") or []
    ft = [x for x in raw_ft if isinstance(x, str)]
    scope_extra = ""
    if ft:
        scope_extra = (
            "\n\nArchitect `files_to_touch` (repo-relative; stay within this set plus the "
            "finding file unless the plan names one new path explicitly):\n"
            f"{json.dumps(ft[:48], indent=2)}\n"
        )
    st = subtask_hint.strip()
    sub_block = f"\n\n## Current focus\n{st}\n" if st else ""
    linter_block = (
        f"\n\n## Linter feedback from previous round (must resolve)\n{linter_feedback}\n"
        if linter_feedback
        else ""
    )

    patterns = (architect_payload or {}).get("code_patterns") or []
    patterns_block = ""
    if patterns:
        examples = "\n\n".join(
            f"**{p.get('file', '')}**\nBefore:\n```\n{p.get('before', '')}\n```\n"
            f"After:\n```\n{p.get('after', '')}\n```"
            for p in patterns[:6]
            if isinstance(p, dict)
        )
        if examples:
            patterns_block = f"\n\n## Concrete examples (apply these exact patterns)\n{examples}\n"

    intent_block = f"\n{task_intent}" if task_intent else ""

    user = f"""Implement the following for pattern `{finding.pattern_id}`.{intent_block}

Finding:
- file: {finding.file_path}
- line: {finding.line}
- snippet: {finding.snippet}

Architect plan:
{refactoring_plan[:6000]}

Architect structured hints:
{json.dumps(architect_payload, indent=2)[:4000]}

Analyst notes:
{json.dumps(analyst_report, indent=2)[:4000]}

File context:
{ctx}

{prefetch_block}

{mod}{scope_extra}{patterns_block}{sub_block}{linter_block}
"""
    use_tools = profile.subagents.enabled
    if use_tools:
        data = invoke_llm_json_with_tools(
            profile, user, make_engineer_tools(repo_root, profile), system_prompt=system
        )
    else:
        data = invoke_llm_json(profile, user, system_prompt=system)

    data = maybe_repair_llm_json(
        profile,
        data,
        system_prompt=system,
        original_task_hint=user[:12000],
    )
    try:
        parsed = parse_engineer_output(data)
        return {"file_changes": engineer_changes_as_dicts(parsed), "summary": parsed.summary}
    except Exception as e:  # noqa: BLE001
        logger.warning("engineer: pydantic parse failed: %s", e)
        fc = data.get("file_changes") or []
        if not isinstance(fc, list):
            fc = []
        return {"file_changes": fc, "summary": str(data.get("summary", ""))}


_SELF_REVIEW_SYSTEM = """You are a senior code reviewer performing a final pass on auto-generated \
file changes.

Your job:
1. Read each changed file using the `read_file` tool.
2. Verify every architect subtask is addressed in the changes.
3. Check that the modern coding patterns from `code_patterns` are applied correctly.
4. Fix any gaps — missing subtasks, wrong patterns, leftover old code, lint issues.

## Output (raw JSON only)
If the changes are correct and complete:
  {"approved": true, "notes": "one-line confirmation"}

If you found issues and fixed them:
  {"approved": false, "notes": "what you changed and why", "file_changes": [{"path": "...", "content": "..."}]}

Rules:
- `file_changes` in the fix response must include the COMPLETE new file body, not a diff.
- Only output `file_changes` for files you actually changed during review.
- If a subtask cannot be completed without additional context, note it in `notes` and approve.
- Do NOT expand scope beyond the original files_to_touch list.
"""


def _run_self_review(
    profile: RepoProfile,
    repo_root: Path,
    changes: list[dict[str, str]],
    *,
    architect_payload: dict[str, Any],
    refactoring_plan: str,
    task_intent: str,
    arch_files: list[Any],
    finding_rel: str,
) -> list[dict[str, str]]:
    """One-pass self-review: read changed files, verify against plan, return corrected changes."""
    subtasks = (architect_payload or {}).get("subtasks") or []
    patterns = (architect_payload or {}).get("code_patterns") or []
    paths_changed = [c.get("path", "") for c in changes if isinstance(c, dict)]

    intent_block = f"\n{task_intent}" if task_intent else ""
    user = f"""Review these auto-generated file changes against the architect plan.{intent_block}

Files changed: {json.dumps(paths_changed)}

Architect subtasks (ALL must be addressed):
{json.dumps(subtasks, indent=2)[:3000]}

Code patterns to verify:
{json.dumps(patterns, indent=2)[:2000]}

Refactoring plan:
{refactoring_plan[:3000]}

## Your steps
1. Call `read_file` on each changed file to inspect the current content.
2. Verify each subtask is fulfilled.
3. Verify the modern pattern is applied (not the old pattern).
4. If everything is correct, output {{"approved": true, "notes": "..."}}.
5. If you find gaps, fix them and output the corrected file_changes.
"""
    try:
        data = invoke_llm_json_with_tools(
            profile,
            user,
            make_engineer_tools(repo_root, profile),
            system_prompt=_SELF_REVIEW_SYSTEM,
        )
        data = maybe_repair_llm_json(
            profile, data, system_prompt=_SELF_REVIEW_SYSTEM, original_task_hint=user[:12000]
        )
    except Exception as exc:
        logger.warning("engineer self-review failed: %s", exc)
        return changes

    if data.get("approved"):
        logger.info("engineer self-review: approved — %s", str(data.get("notes", ""))[:200])
        return changes

    revised_fc = data.get("file_changes")
    if not isinstance(revised_fc, list) or not revised_fc:
        logger.info("engineer self-review: no revised file_changes returned, keeping original")
        return changes

    try:
        parsed = parse_engineer_output(data)
        revised = engineer_changes_as_dicts(parsed)
    except Exception:
        revised = [
            {"path": c["path"], "content": c["content"]}
            for c in revised_fc
            if isinstance(c, dict) and c.get("path") and c.get("content")
        ]

    revised, review_warns = sanitize_engineer_file_changes(
        revised,
        profile,
        repo_root,
        architect_files=arch_files,
        finding_rel=finding_rel,
        enforce_architect_paths=False,
    )
    if review_warns:
        logger.warning("engineer self-review sanitize warns: %s", review_warns[:6])

    if not revised:
        logger.info("engineer self-review: revised changes empty after sanitize — keeping original")
        return changes

    merged: dict[str, str] = {c["path"]: c["content"] for c in changes}
    for c in revised:
        merged[c["path"]] = c["content"]
    logger.info(
        "engineer self-review: applied fixes — notes=%s revised=%s",
        str(data.get("notes", ""))[:200],
        len(revised),
    )
    return [{"path": p, "content": c} for p, c in merged.items()]


def run_engineer(
    profile: RepoProfile,
    repo_root: Path,
    task: BacklogTask,
    *,
    analyst_report: dict[str, Any],
    refactoring_plan: str,
    architect_payload: dict[str, Any],
    dry_run: bool,
) -> dict[str, Any]:
    finding = task.findings[0] if task.findings else None
    if not finding:
        return {"file_changes": [], "refactor_summary": "no-finding"}

    if dry_run and not profile.subagents.run_llm_in_dry_run:
        return {
            "file_changes": [],
            "refactor_summary": "dry_run: engineer LLM skipped",
        }

    ctx = read_surrounding_context(
        repo_root,
        finding.file_path,
        finding.line,
        profile.subagents.max_file_context_chars,
    )
    mod = build_modernization_context(profile, repo_root, finding.pattern_id, dry_run=dry_run)
    system = _engineer_system_prompt(profile, repo_root)
    arch_files = (architect_payload or {}).get("files_to_touch") or []
    ft_list = [x for x in arch_files if isinstance(x, str)]
    prefetch = ""
    if profile.subagents.enabled and ft_list:
        prefetch = build_engineer_prefetch_block(
            profile, repo_root, ft_list, finding.snippet or "", finding_rel=finding.file_path
        )

    task_intent = ""
    if task.description:
        task_intent = f"## Task intent\n{task.description}\n"
        if task.implementation_notes:
            task_intent += "Implementation notes:\n" + "\n".join(
                f"- {n}" for n in task.implementation_notes
            ) + "\n"

    if not profile.subagents.enabled:
        intent_prefix = f"{task_intent}\n" if task_intent else ""
        user = (
            f"{intent_prefix}Task: modernize legacy pattern in {finding.file_path} line {finding.line}.\n"
            f"Snippet: {finding.snippet[:800]}\n\nContext:\n{ctx}\n\n{prefetch}\n{mod}"
        )
        data = invoke_llm_json(profile, user, system_prompt=system)
        data = maybe_repair_llm_json(
            profile,
            data,
            system_prompt=system,
            original_task_hint=user[:12000],
        )
        try:
            parsed = parse_engineer_output(data)
            merged_changes = engineer_changes_as_dicts(parsed)
            summary = parsed.summary or str(data.get("_raw", ""))[:500]
        except Exception:
            merged_changes = data.get("file_changes") or []
            summary = str(data.get("summary", "")).strip() or str(data.get("_raw", ""))[:500]
    else:
        subtasks = [
            str(s).strip()
            for s in ((architect_payload or {}).get("subtasks") or [])
            if str(s).strip()
        ]
        rounds = max(1, min(profile.subagents.max_engineer_rounds, 5))
        merged: dict[str, str] = {}
        summaries: list[str] = []
        if subtasks and rounds > 1:
            steps = subtasks[: rounds]
            linter_fb = ""
            for i, st in enumerate(steps):
                out = _invoke_engineer_round(
                    profile,
                    repo_root,
                    finding,
                    analyst_report=analyst_report,
                    refactoring_plan=refactoring_plan,
                    architect_payload=architect_payload,
                    ctx=ctx,
                    mod=mod,
                    system=system,
                    prefetch_block=prefetch,
                    subtask_hint=f"Step {i + 1}/{len(steps)}: {st}",
                    linter_feedback=linter_fb,
                    task_intent=task_intent,
                )
                for ch in out.get("file_changes") or []:
                    if isinstance(ch, dict) and isinstance(ch.get("path"), str):
                        merged[ch["path"]] = str(ch.get("content", ""))
                if out.get("summary"):
                    summaries.append(str(out["summary"]))
                # Run linter on any new file changes and feed back to next round
                linter_fb = _collect_linter_feedback(
                    out.get("file_changes") or [],
                    repo_root,
                    profile,
                )
            merged_changes = [{"path": p, "content": c} for p, c in merged.items()]
            summary = "\n---\n".join(summaries) if summaries else ""
        else:
            out = _invoke_engineer_round(
                profile,
                repo_root,
                finding,
                analyst_report=analyst_report,
                refactoring_plan=refactoring_plan,
                architect_payload=architect_payload,
                ctx=ctx,
                mod=mod,
                system=system,
                prefetch_block=prefetch,
                subtask_hint="",
                task_intent=task_intent,
            )
            merged_changes = out.get("file_changes") or []
            summary = str(out.get("summary", ""))

    if not isinstance(merged_changes, list):
        merged_changes = []

    raw_before: list[dict[str, Any]] = [dict(x) for x in merged_changes if isinstance(x, dict)]

    changes, warns = sanitize_engineer_file_changes(
        merged_changes,
        profile,
        repo_root,
        architect_files=arch_files,
        finding_rel=finding.file_path,
        enforce_architect_paths=True,
    )
    scope_relaxed = False
    if (
        not changes
        and raw_before
        and profile.subagents.relax_architect_scope_if_empty
        and profile.subagents.enabled
        and [f for f in arch_files if isinstance(f, str) and f.strip()]
    ):
        logger.error(
            "engineer: architect path filter returned empty — relaxing scope. "
            "Changes may fall outside the planned files_to_touch; human review required."
        )
        changes, warns2 = sanitize_engineer_file_changes(
            merged_changes,
            profile,
            repo_root,
            architect_files=arch_files,
            finding_rel=finding.file_path,
            enforce_architect_paths=False,
        )
        warns = warns + warns2 + ["relaxed_architect_path_filter"]
        scope_relaxed = True

    summary = (summary or "").strip() or ""
    if warns:
        tail = "; ".join(warns[:12])
        extra = f"\n[sanitize] {tail}" if summary else f"[sanitize] {tail}"
        summary = (summary + extra)[:8000]

    if (
        changes
        and profile.subagents.enabled
        and profile.subagents.engineer_self_review
        and not dry_run
    ):
        changes = _run_self_review(
            profile,
            repo_root,
            changes,
            architect_payload=architect_payload,
            refactoring_plan=refactoring_plan,
            task_intent=task_intent,
            arch_files=arch_files,
            finding_rel=finding.file_path,
        )

    logger.info(
        "engineer subagent: file_changes=%s warnings=%s scope_relaxed=%s",
        len(changes),
        len(warns),
        scope_relaxed,
    )
    return {"file_changes": changes, "refactor_summary": summary, "scope_relaxed": scope_relaxed}

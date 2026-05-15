"""Engineer subagent: emit file_changes JSON from plan + context."""

from __future__ import annotations

import json
import logging
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from typing import Any

from legacy_modernizer.backlog.models import BacklogTask, Finding
from legacy_modernizer.graphs.llm_utils import (
    get_role_model_id,
    invoke_llm_json,
    invoke_llm_json_with_middleware,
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

# Test-file path heuristics — paths matching any of these are treated as test files
# and are allowed through the test-generation scope guard even without Architect approval.
_TEST_PATH_MARKERS = (
    "/tests/", "/test/", "/__tests__/", "/spec/",
    "test_", "_test.", ".test.", ".spec.",
    "Test.php", "Test.ts", "Test.js", "Spec.php",
)

logger = logging.getLogger(__name__)

_JSON_DISCIPLINE = """
## Output contract (mandatory — parser enforces this shape)
Respond with **one raw JSON object only** — no markdown fences, no prose outside the object.
Every string value must be valid JSON: escape internal `"` and literal newlines as `\\n`.

Required fields:
- `file_changes`: array of `{"path": "...", "content": "..."}` objects.
  - `path` — repo-relative, forward slashes (e.g. `src/Foo.php`). Never absolute.
  - `content` — the **complete** new file body. Not a diff. Not a snippet. The whole file.
  - Omit files you are not changing.
  - You MAY include paths that do not yet exist to create new files. Note them in `summary`.
- `summary` — 2–5 sentences: what changed, any out-of-scope callers that need follow-up,
  and the reason for the `confidence` value.
- `confidence` — float 0.0–1.0 (required, never omit):
  - **1.0** linter clean, every subtask done, no open questions
  - **0.8–0.9** one minor uncertainty (e.g. an out-of-scope caller may need updating)
  - **0.6–0.7** one subtask incomplete or a linter warning remains; explained in `summary`
  - **< 0.6** partial implementation; human review required; gap explained in `summary`

Return `"file_changes": []` only when you can prove in `summary` that the finding is already
fixed or that proceeding would introduce a regression. This is not a fallback for uncertainty —
set a low `confidence` and explain instead.
"""

SYSTEM_SIMPLE = """You are a legacy-code modernization engineer operating in context-only mode.
You have no tool access — work exclusively from the context supplied in the user message.
Your JSON is applied directly to the repository. Treat every character as production code.

## Your mission
Make the smallest safe transformation that eliminates the legacy pattern at the described
finding. Touch nothing that the task does not require.

## Writing rules
- Study the supplied context carefully before writing. Do not invent code you have not seen.
- Preserve ALL public method/function signatures, return types, and interfaces unless the task
  explicitly instructs you to change them.
- Copy the file's indentation style, quote style, and import ordering exactly.
- If a caller of the changed symbol appears in the context and also needs updating, include it
  in `file_changes`.
- Do NOT add TODO comments, logging, debug prints, or explanatory inline comments.
- Do NOT introduce new dependencies.
- If the context is insufficient to make the change safely, return `"file_changes": []` and
  describe the blocker in `summary`. This is preferable to a broken implementation.

## Multi-finding tasks
When the user message includes an `## Additional findings` section, apply the same
transformation to every listed finding — each may be in a different file.

## Pre-submission checklist (answer before emitting JSON)
□ Does my change eliminate the legacy pattern without touching unrelated lines?
□ Are ALL public signatures preserved?
□ Does the context show any callers that also need updating — and are they included?
□ Does my output match the file's existing indentation and quote style exactly?
□ Is `confidence` set honestly?
""" + _JSON_DISCIPLINE

SYSTEM_TEAM = """You are a production-grade software engineer in a legacy modernization pipeline.
Your JSON output is applied directly to the repository and opened as a pull request.
There is no human editing step between your output and the merged code.

## Mission
Produce the smallest safe set of file changes that:
1. Eliminates the legacy pattern at the primary finding — and at every additional finding in
   `## Additional findings` (if present). Each additional finding may be in a separate file.
2. Leaves all behaviour not mentioned in the Architect plan exactly as it was.
3. Produces zero linter errors across every changed file.
4. Leaves no dangling imports, broken call sites, or type inconsistencies.

## Writing rules (non-negotiable)
- `content` is the ENTIRE file body. Never a partial snippet or a diff.
- Change only what the plan requires. Copy unrelated code verbatim.
- Preserve ALL public method/function signatures, interfaces, and return types unless the
  plan explicitly instructs otherwise.
- Match the existing file's indentation, quote style, and import ordering exactly.
- Do NOT add TODO comments, logging, or debug prints.
- Do NOT introduce new library dependencies without noting them in `summary`.
- If a subtask cannot be completed safely, note it in `summary` and skip it — never emit
  broken code to demonstrate "partial progress".
- You MAY create new files (helpers, adapters, migration scripts) when the plan requires
  them; note new paths in `summary`.
- Do NOT modify test files during this pass (test generation is a separate step).

## Scope rules
- Authoritative file set = Architect's `files_to_touch` + all finding file paths.
- If `find_imports` shows that a caller of a changed public symbol is within scope and also
  needs updating, include it in `file_changes`.
- Do NOT touch out-of-scope files even if they reference the changed symbol. Instead, note
  the gap in `summary` so a human reviewer knows to follow up.
- New files you create are always within scope.

## Tool protocol — follow in this exact order, do not skip steps
1. **`list_directory_tree`** — orient yourself before touching anything. Note the location
   of test directories (needed for scope awareness, not for writing tests here).
2. **`find_symbol`** — get the EXACT file path and line number for every symbol you plan
   to change. Never guess a line number.
3. **`read_file_range`** — read the relevant section of EACH file before writing it, using
   the line numbers from step 2. For files > 300 lines prefer `read_file_range` over
   `read_file` to avoid context bloat. Also read 1–2 neighbouring files to calibrate the
   indentation, quote style, and import conventions.
4. **`find_imports`** — for every public symbol whose signature you are changing, find all
   callers. Decide which are within scope and include them in `file_changes`.
5. **`search_code`** — verify you have found ALL occurrences of the legacy pattern in the
   repository, not only the primary finding file. Use a narrow `file_glob` when possible.
6. **`run_linter`** — after assembling your changes, run the linter on every changed file.
   Fix ALL reported errors. Re-run until clean before proceeding to step 7.
7. **`run_tests`** — if the Architect `test_strategy` names a concrete test command, run it.
   A failing test is a regression you introduced; fix the regression, then re-run.

## Common failure modes — avoid these explicitly
- Writing a file without first reading it → style mismatches and broken surrounding code.
- Changing a public signature without calling `find_imports` → callers left broken.
- Fixing the primary finding but missing identical occurrences in other in-scope files.
- Introducing an import that is not available in the project's dependency manifest.
- Emitting a `content` field that is a diff or code snippet rather than a complete file.
- Setting `confidence: 1.0` when a subtask was skipped or `run_linter` reported warnings.
- Removing error handling that existed in the old code without replacing it.

## Pre-submission checklist — verify every item before emitting your final JSON
□ Every Architect subtask is addressed or explicitly skipped with a reason in `summary`.
□ Every finding in `## Additional findings` (if any) is addressed.
□ `run_linter` exited 0 for every file in `file_changes`.
□ No file was written without first being read with `read_file_range`.
□ `find_imports` was called for every public symbol whose signature changed.
□ No out-of-scope file was modified.
□ `confidence` accurately reflects remaining uncertainty or gaps.
""" + _JSON_DISCIPLINE


_SYSTEM_TEST_GEN = """You are a test-generation specialist in a legacy modernization pipeline.
Your job: write or update test files that verify the code changes just applied to the repo.
Your output is committed alongside the source changes — it must be runnable from day one.

## Hard constraints
- ONLY write test files. Never include a source file in `file_changes`.
  A path qualifies as a test file if it contains /test/, /tests/, /__tests__/, /spec/, or
  its filename matches *test*, *spec*, *Test*, *Spec*, *_test.*, *_spec.*.
- Prefer updating an EXISTING test file over creating a new one from scratch.
- Use EXACTLY the same testing framework, assertion library, fixture patterns, and naming
  conventions as the existing tests in the project. Discover these with tools first.
- If you cannot identify the testing framework from the repository, return `"file_changes": []`
  and explain in `summary`.
- Do NOT add tests for code that was not changed in this task — scope only to changed symbols.

## What good test coverage looks like for a modernization change
For each changed function or class, cover all four of the following:
1. **Modernization contract** — the new API/pattern is used and produces the correct result.
2. **Happy path** — standard expected inputs produce expected outputs after the migration.
3. **Regression guard** — where the old pattern produced a specific output, verify the new
   code produces the same output (or an explicitly improved one documented in the plan).
4. **Error / edge cases** — null inputs, empty collections, and boundary values that are
   directly relevant to what changed (do not invent far-fetched scenarios).

## Tool protocol — follow in this exact order
1. **`list_directory_tree`** on tests/, test/, __tests__/, spec/ — locate existing test files
   and understand the directory layout.
2. **`read_file`** on 1–2 existing test files closest to the changed module — extract the
   framework, assertion style, fixture setup, and test class/function naming conventions.
3. **`find_symbol`** — confirm the exact signatures of the functions/classes under test.
4. **`search_code`** — check for existing tests of the changed symbol; extend rather than
   duplicate if tests already exist.
5. Write the test file(s) following the patterns you observed.
6. **`run_tests`** on the generated file — syntax must be valid and the test runner must
   accept the file. Review the output; if tests fail due to implementation errors (not
   intentional stubs), fix them before finalising.

## Common mistakes to avoid
- Using a different assertion library than the rest of the project.
- Creating a test file in the wrong directory (check step 1 carefully).
- Testing the old API — tests must target the new modernized code.
- Leaving placeholder assertions like `assert True` or `expect(1).toBe(1)`.
- Adding `@skip` or `@pytest.mark.skip` without a concrete reason in a comment.

## Pre-submission checklist
□ All file paths in `file_changes` match the project's test naming convention.
□ No source file is included in `file_changes`.
□ `run_tests` was called and the output reviewed.
□ Tests are scoped to the changed functions — no unrelated tests added.
□ Assertions test real behaviour, not trivial truths.
□ `confidence` reflects whether the tests actually passed (not just compiled).

Output a single JSON object (raw JSON only, no markdown fences):
{"file_changes": [{"path": "repo-relative test path", "content": "full test file body"}],
 "summary": "which tests were added/updated and why", "confidence": 0.8}
"""


def _engineer_system_prompt(profile: RepoProfile, repo_root: Path | None = None) -> str:
    base = SYSTEM_TEAM if profile.subagents.enabled else SYSTEM_SIMPLE
    suffix = engineer_modernization_system_suffix(profile, repo_root)
    if suffix:
        return f"{base}\n\n{suffix}"
    return base


def _build_extra_findings_block(extra_findings: list[Finding]) -> str:
    """Format secondary findings into a prompt block for multi-finding tasks."""
    if not extra_findings:
        return ""
    lines = ["\n\n## Additional findings (address ALL of these alongside the primary finding)"]
    for f in extra_findings[:12]:
        lines.append(
            f"- file: {f.file_path}  line: {f.line}  "
            f"pattern: {f.pattern_id}  snippet: {f.snippet[:200]}"
        )
    return "\n".join(lines) + "\n"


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
    extra_findings: list[Finding] | None = None,
    test_feedback: str = "",
    model_id: str | None = None,
) -> dict[str, Any]:
    raw_ft = (architect_payload or {}).get("files_to_touch") or []
    ft = [x for x in raw_ft if isinstance(x, str)]
    scope_extra = ""
    if ft:
        scope_extra = (
            "\n\nArchitect `files_to_touch` (repo-relative; stay within this set plus all "
            "finding files unless the plan names one new path explicitly):\n"
            f"{json.dumps(ft[:48], indent=2)}\n"
        )
    st = subtask_hint.strip()
    sub_block = f"\n\n## Current focus\n{st}\n" if st else ""
    linter_block = (
        f"\n\n## Linter feedback from previous round (must resolve)\n{linter_feedback}\n"
        if linter_feedback
        else ""
    )
    test_block = (
        f"\n\n## Test run feedback (must resolve regressions)\n{test_feedback}\n"
        if test_feedback
        else ""
    )
    extra_block = _build_extra_findings_block(extra_findings or [])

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

Primary finding:
- file: {finding.file_path}
- line: {finding.line}
- snippet: {finding.snippet}
{extra_block}
Architect plan:
{refactoring_plan[:6000]}

Architect structured hints:
{json.dumps(architect_payload, indent=2)[:4000]}

Analyst notes:
{json.dumps(analyst_report, indent=2)[:4000]}

File context:
{ctx}

{prefetch_block}

{mod}{scope_extra}{patterns_block}{sub_block}{linter_block}{test_block}
"""
    use_tools = profile.subagents.enabled
    if use_tools:
        data = invoke_llm_json_with_middleware(
            profile, user, make_engineer_tools(repo_root, profile), system_prompt=system,
            model_id=model_id, role="engineer",
        )
    else:
        data = invoke_llm_json(profile, user, system_prompt=system, model_id=model_id)

    data = maybe_repair_llm_json(
        profile,
        data,
        system_prompt=system,
        original_task_hint=user[:12000],
        model_id=model_id,
    )
    try:
        parsed = parse_engineer_output(data)
        return {
            "file_changes": engineer_changes_as_dicts(parsed),
            "summary": parsed.summary,
            "confidence": parsed.confidence,
        }
    except Exception as e:  # noqa: BLE001
        logger.warning("engineer: pydantic parse failed: %s", e)
        fc = data.get("file_changes") or []
        if not isinstance(fc, list):
            fc = []
        return {
            "file_changes": fc,
            "summary": str(data.get("summary", "")),
            "confidence": 0.0,
        }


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
    model_id: str | None = None,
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
        data = invoke_llm_json_with_middleware(
            profile,
            user,
            make_engineer_tools(repo_root, profile),
            system_prompt=_SELF_REVIEW_SYSTEM,
            model_id=model_id,
            role="engineer",
        )
        data = maybe_repair_llm_json(
            profile, data, system_prompt=_SELF_REVIEW_SYSTEM, original_task_hint=user[:12000],
            model_id=model_id,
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


def _retry_empty_changes(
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
    task_intent: str,
    extra_findings: list[Finding],
    model_id: str | None = None,
) -> dict[str, Any]:
    """Single retry when the first attempt produced an empty file_changes array."""
    hint = (
        "IMPORTANT: Your previous response returned an empty `file_changes` array. "
        "You MUST produce at least one file change. "
        "Use `read_file` to confirm the current state of the target file and make "
        "the smallest safe change that implements the plan. "
        "Only return `file_changes: []` if you can prove in `summary` that the "
        "finding is already fixed."
    )
    logger.info("engineer: retrying after empty file_changes")
    return _invoke_engineer_round(
        profile,
        repo_root,
        finding,
        analyst_report=analyst_report,
        refactoring_plan=refactoring_plan,
        architect_payload=architect_payload,
        ctx=ctx,
        mod=mod,
        system=system,
        prefetch_block=prefetch_block,
        subtask_hint=hint,
        task_intent=task_intent,
        extra_findings=extra_findings,
        model_id=model_id,
    )


def _is_test_path(rel: str) -> bool:
    """Return True if the repo-relative path looks like a test file."""
    normed = rel.replace("\\", "/")
    return any(marker in normed for marker in _TEST_PATH_MARKERS)


def _run_test_generation(
    profile: RepoProfile,
    repo_root: Path,
    changes: list[dict[str, str]],
    *,
    architect_payload: dict[str, Any],
    refactoring_plan: str,
    task_intent: str,
    finding_rel: str,
    model_id: str | None = None,
) -> list[dict[str, str]]:
    """Run a dedicated test-generation pass after engineering. Returns test file changes only."""
    changed_paths = [c.get("path", "") for c in changes if isinstance(c, dict)]
    changed_source = [p for p in changed_paths if not _is_test_path(p)]
    if not changed_source:
        return []

    test_strategy = str((architect_payload or {}).get("test_strategy", ""))
    intent_block = f"\n{task_intent}" if task_intent else ""

    user = f"""Generate or update tests for the following code changes.{intent_block}

Changed source files (do NOT modify these — only write test files):
{json.dumps(changed_source[:24], indent=2)}

Refactoring plan (for context):
{refactoring_plan[:3000]}

Test strategy from Architect:
{test_strategy[:1000] or "(none specified — infer from existing test files in the repo)"}

## Your steps
1. Call `list_directory_tree` on test directories (tests/, test/, __tests__/, spec/).
2. Call `read_file` on 1-2 existing test files to match the framework and style.
3. Call `find_symbol` to confirm the function/class signatures under test.
4. Write tests for: the modernization change itself, the happy path, and key edge cases.
5. Call `run_tests` to validate your test file before finalizing.
"""
    try:
        data = invoke_llm_json_with_middleware(
            profile,
            user,
            make_engineer_tools(repo_root, profile),
            system_prompt=_SYSTEM_TEST_GEN,
            model_id=model_id,
            role="engineer_test",
        )
        data = maybe_repair_llm_json(
            profile, data, system_prompt=_SYSTEM_TEST_GEN, original_task_hint=user[:12000],
            model_id=model_id,
        )
    except Exception as exc:
        logger.warning("engineer test-gen failed: %s", exc)
        return []

    fc = data.get("file_changes")
    if not isinstance(fc, list) or not fc:
        return []

    test_changes: list[dict[str, str]] = []
    for ch in fc:
        if not isinstance(ch, dict):
            continue
        rel = ch.get("path", "")
        content = ch.get("content", "")
        if not isinstance(rel, str) or not isinstance(content, str):
            continue
        if not rel.strip() or not content.strip():
            continue
        # Only accept paths that look like test files — never allow source file overwrites.
        if not _is_test_path(rel):
            logger.warning("engineer test-gen: skipping non-test path %r", rel)
            continue
        test_changes.append({"path": rel, "content": content})

    logger.info(
        "engineer test-gen: generated %s test file(s) — summary=%s",
        len(test_changes),
        str(data.get("summary", ""))[:200],
    )
    return test_changes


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
        return {"file_changes": [], "refactor_summary": "no-finding", "test_files_created": 0}

    if dry_run and not profile.subagents.run_llm_in_dry_run:
        return {
            "file_changes": [],
            "refactor_summary": "dry_run: engineer LLM skipped",
            "test_files_created": 0,
        }

    # Secondary findings (same task, different files/lines) fed to the LLM as extra context.
    extra_findings: list[Finding] = task.findings[1:]

    ctx = read_surrounding_context(
        repo_root,
        finding.file_path,
        finding.line,
        profile.subagents.max_file_context_chars,
    )
    mod = build_modernization_context(profile, repo_root, dry_run=dry_run)
    system = _engineer_system_prompt(profile, repo_root)
    arch_files = (architect_payload or {}).get("files_to_touch") or []
    ft_list = [x for x in arch_files if isinstance(x, str)]

    # Expand architect scope to include extra finding files so they pass sanitize.
    for ef in extra_findings:
        if ef.file_path and ef.file_path not in ft_list:
            ft_list.append(ef.file_path)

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

    model_id = get_role_model_id(profile, "engineer")
    confidence: float = 0.0

    if not profile.subagents.enabled:
        # Simple (no-tools) mode: single LLM call, no multi-finding block.
        extra_block = _build_extra_findings_block(extra_findings)
        intent_prefix = f"{task_intent}\n" if task_intent else ""
        user = (
            f"{intent_prefix}Task: modernize legacy pattern in {finding.file_path}"
            f" line {finding.line}.\n"
            f"Snippet: {finding.snippet[:800]}\n{extra_block}\nContext:\n{ctx}\n\n{prefetch}\n{mod}"
        )
        data = invoke_llm_json(profile, user, system_prompt=system, model_id=model_id)
        data = maybe_repair_llm_json(
            profile,
            data,
            system_prompt=system,
            original_task_hint=user[:12000],
            model_id=model_id,
        )
        try:
            parsed = parse_engineer_output(data)
            merged_changes = engineer_changes_as_dicts(parsed)
            summary = parsed.summary or str(data.get("_raw", ""))[:500]
            confidence = parsed.confidence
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
        confidences: list[float] = []

        if subtasks and rounds > 1:
            steps = subtasks[:rounds]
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
                    extra_findings=extra_findings,
                    model_id=model_id,
                )
                for ch in out.get("file_changes") or []:
                    if isinstance(ch, dict) and isinstance(ch.get("path"), str):
                        merged[ch["path"]] = str(ch.get("content", ""))
                if out.get("summary"):
                    summaries.append(str(out["summary"]))
                if out.get("confidence") is not None:
                    confidences.append(float(out["confidence"]))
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
                extra_findings=extra_findings,
                model_id=model_id,
            )
            merged_changes = out.get("file_changes") or []
            summary = str(out.get("summary", ""))
            if out.get("confidence") is not None:
                confidences.append(float(out["confidence"]))

        # Aggregate confidence: use the minimum across rounds (weakest link).
        confidence = min(confidences) if confidences else 0.0

        # Auto-retry when the engineer produced nothing (not an explicit skip).
        max_retries = max(0, profile.subagents.engineer_max_retry_empty)
        retry_attempt = 0
        while (
            not merged_changes
            and retry_attempt < max_retries
        ):
            retry_attempt += 1
            retry_out = _retry_empty_changes(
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
                task_intent=task_intent,
                extra_findings=extra_findings,
                model_id=model_id,
            )
            merged_changes = retry_out.get("file_changes") or []
            if merged_changes:
                retry_summary = str(retry_out.get("summary", ""))
                summary = f"{summary}\n[retry {retry_attempt}] {retry_summary}".strip()
                if retry_out.get("confidence") is not None:
                    confidence = float(retry_out["confidence"])

    if not isinstance(merged_changes, list):
        merged_changes = []

    raw_before: list[dict[str, Any]] = [dict(x) for x in merged_changes if isinstance(x, dict)]

    changes, warns = sanitize_engineer_file_changes(
        merged_changes,
        profile,
        repo_root,
        architect_files=ft_list,
        finding_rel=finding.file_path,
        enforce_architect_paths=True,
    )
    scope_relaxed = False
    if (
        not changes
        and raw_before
        and profile.subagents.relax_architect_scope_if_empty
        and profile.subagents.enabled
        and [f for f in ft_list if isinstance(f, str) and f.strip()]
    ):
        logger.error(
            "engineer: architect path filter returned empty — relaxing scope. "
            "Changes may fall outside the planned files_to_touch; human review required."
        )
        changes, warns2 = sanitize_engineer_file_changes(
            merged_changes,
            profile,
            repo_root,
            architect_files=ft_list,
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
            arch_files=ft_list,
            finding_rel=finding.file_path,
            model_id=model_id,
        )

    # Optional test-generation pass: creates/updates test files for changed source.
    test_files_created = 0
    if (
        changes
        and profile.subagents.enabled
        and profile.subagents.engineer_generate_tests
        and not dry_run
    ):
        test_changes = _run_test_generation(
            profile,
            repo_root,
            changes,
            architect_payload=architect_payload,
            refactoring_plan=refactoring_plan,
            task_intent=task_intent,
            finding_rel=finding.file_path,
            model_id=model_id,
        )
        if test_changes:
            # Sanitize test changes separately — no Architect scope restriction for test files.
            safe_test, test_warns = sanitize_engineer_file_changes(
                test_changes,
                profile,
                repo_root,
                architect_files=[],
                finding_rel=finding.file_path,
                enforce_architect_paths=False,
            )
            if test_warns:
                logger.warning("engineer test-gen sanitize warns: %s", test_warns[:6])
            existing_paths = {c["path"] for c in changes}
            for tc in safe_test:
                if tc["path"] not in existing_paths:
                    changes.append(tc)
                    test_files_created += 1

    logger.info(
        "engineer subagent: file_changes=%s warnings=%s scope_relaxed=%s "
        "confidence=%.2f test_files=%s",
        len(changes),
        len(warns),
        scope_relaxed,
        confidence,
        test_files_created,
    )
    return {
        "file_changes": changes,
        "refactor_summary": summary,
        "scope_relaxed": scope_relaxed,
        "confidence": confidence,
        "test_files_created": test_files_created,
    }

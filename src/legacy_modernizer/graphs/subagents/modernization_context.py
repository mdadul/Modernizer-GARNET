"""Build prompt context for modernization targets (stack + per-pattern hints)."""

from __future__ import annotations

from pathlib import Path

from legacy_modernizer.profile import PatternSpec, RepoProfile
from legacy_modernizer.services.language_detector import resolve_language
from legacy_modernizer.services.repo_agent_context import format_repo_operator_context_section
from legacy_modernizer.services.runtime_hints import composer_php_hint
from legacy_modernizer.tools import read_repo_file_for_agent


def _pattern_for(profile: RepoProfile, pattern_id: str) -> PatternSpec | None:
    for p in profile.patterns:
        if p.id == pattern_id:
            return p
    return None


def format_validation_steps_reminder(profile: RepoProfile) -> str:
    """Short reminder of profile shell checks so plans and patches stay testable."""
    steps = profile.validation_steps
    if not steps:
        return ""
    lines: list[str] = [
        "## Profile validation commands (your plan and code should pass these)",
        "_The Engineer runs these after the PR; Architect `test_strategy` should align._",
        "",
    ]
    for s in steps[:16]:
        sid = getattr(s, "id", "") or "step"
        cmd = str(getattr(s, "command", "")).strip()
        if cmd:
            lines.append(f"- `{sid}`: `{cmd[:220]}`")
    return "\n".join(lines)


def _subagent_quality_bar() -> str:
    return (
        "## Cross-agent quality bar (mandatory)\n"
        "- Prefer the **smallest correct change**; avoid unrelated refactors or new dependencies "
        "unless the Architect plan requires them.\n"
        "- Treat **repo operator / agent markdown** in this block as binding when it does not "
        "conflict with the profile.\n"
        "- Honor **migration hints** and **avoid_in_fix** for this pattern (see above); do not "
        "contradict them.\n"
        "- If unsure about behavior or signatures, use tools to **read/search** before asserting.\n"
    )


def build_modernization_context(
    profile: RepoProfile,
    repo_root: Path,
    pattern_id: str,
    *,
    dry_run: bool = False,
) -> str:
    """Single text block appended to subagent user prompts."""
    m = profile.modernization
    lines: list[str] = ["## Modernization targets (profile — follow these)"]

    if m.infer_runtime_from_composer:
        ch = composer_php_hint(repo_root, m.composer_path)
        if ch:
            lines.append(f"- {ch}")

    if m.target_php.strip():
        lines.append(f"- **Target PHP:** {m.target_php.strip()}")
    if m.framework.strip():
        lines.append(f"- **Framework / stack:** {m.framework.strip()}")

    for pr in m.principles:
        if pr.strip():
            lines.append(f"- {pr.strip()}")

    for lib in m.libraries_preferred:
        if lib.strip():
            lines.append(f"- Prefer library/API: {lib.strip()}")

    for url in m.reference_urls:
        if url.strip():
            lines.append(f"- Reference: {url.strip()}")

    spec = _pattern_for(profile, pattern_id)
    if spec:
        if spec.modern_equivalent.strip():
            lines.append(
                f"- **For pattern `{spec.id}` target style:** {spec.modern_equivalent.strip()}"
            )
        for h in spec.migration_hints:
            if h.strip():
                lines.append(f"  - Hint: {h.strip()}")
        for a in spec.avoid_in_fix:
            if a.strip():
                lines.append(f"  - **Do not:** {a.strip()}")

    if len(lines) == 1:
        lines.append("- (No extra modernization hints in profile.)")

    op = format_repo_operator_context_section(profile, repo_root, dry_run=dry_run)
    if op:
        lines.append("")
        lines.append(op)

    bp = build_best_practices_context(profile, repo_root)
    if bp:
        lines.append("")
        lines.append(bp)

    val = format_validation_steps_reminder(profile)
    if val:
        lines.append("")
        lines.append(val)

    lines.append("")
    lines.append(_subagent_quality_bar())

    return "\n".join(lines)


def build_best_practices_context(profile: RepoProfile, repo_root: Path) -> str:
    """Bounded CONTRIBUTING / style guide excerpts for prompts."""
    m = profile.modernization
    chunks: list[str] = []
    cap = min(12_000, profile.guardrails.max_repo_read_bytes)
    if m.contributing_path.strip():
        try:
            txt = read_repo_file_for_agent(profile, repo_root, m.contributing_path.strip())
            if txt.strip():
                chunks.append("## Repo contributing / conventions\n" + txt[:cap])
        except Exception:
            pass
    root = repo_root.resolve()
    for g in m.style_guide_globs[:8]:
        g = g.strip()
        if not g:
            continue
        try:
            for p in sorted(root.glob(g))[:2]:
                if p.is_file():
                    rel = str(p.relative_to(root))
                    txt = read_repo_file_for_agent(profile, repo_root, rel)
                    if txt.strip():
                        chunks.append(f"## Style reference (`{rel}`)\n" + txt[: min(8000, cap)])
                    break
        except Exception:
            continue
    return "\n\n".join(chunks).strip()


# ---------------------------------------------------------------------------
# Language-specific Engineer system prompt suffixes
# ---------------------------------------------------------------------------


def _php_suffix(profile: RepoProfile) -> str:
    m = profile.modernization
    php = m.target_php.strip() or "8.2+"
    extra = ""
    if m.enforce_strict_types:
        extra = (
            "\n- If the file begins with `<?php` and has no `declare(strict_types=1);`, add it "
            "immediately after the opening tag when you rewrite the file (only if you output "
            "that file)."
        )
    return f"""## Engineer — PHP modernization rules (mandatory)
- Target idioms for **PHP {php}**: typed properties where applicable, `readonly` only when \
semantics allow, constructor property promotion when it simplifies new code.
- Prefer **PDO** (prepared statements), **mysqli** with prepared statements, or framework DB \
layers — **never** introduce new `mysql_*` calls.
- Prefer `Throwable` / typed exceptions; avoid bare `exit`/`die` for control flow in new code.
- Use nullsafe `?->` and union types only when they improve clarity and match project style.
- Preserve **public API** and runtime behavior unless the Architect plan explicitly allows a \
behavior change.{extra}"""


def _python_suffix(profile: RepoProfile) -> str:
    m = profile.modernization
    # target_php field repurposed as version label for non-PHP repos
    version = m.target_php.strip() if m.target_php.strip() and m.target_php != "8.2" else "3.11+"
    return f"""## Engineer — Python modernization rules (mandatory)
- Target **Python {version}**: add type annotations on all new or modified functions/methods.
- Replace bare `except:` with specific exception types (e.g. `except ValueError:`).
- Use f-strings instead of `%`-formatting or `.format()` where it improves readability.
- Prefer `pathlib.Path` over `os.path` for file system operations in modified code.
- Use `with` statements for file I/O — no bare `open()` without context manager.
- Replace `print()` debug statements with `logging` in non-script code you touch.
- Use dataclasses or `TypedDict` over plain dicts for structured data in new code.
- Prefer `asyncio` natively for async code; avoid adding `threading` unless CPU-bound.
- Preserve all existing public API signatures unless the Architect plan explicitly allows \
changes."""


def _javascript_suffix(profile: RepoProfile) -> str:
    return """## Engineer — JavaScript modernization rules (mandatory)
- Replace `var` declarations with `const` (preferred) or `let`; never add new `var`.
- Convert `require()`/`module.exports` to ESM `import`/`export` only if the rest of the \
file or project already uses ESM — otherwise keep CommonJS consistent.
- Convert callback-style async code to `async/await` with `try/catch` in new or modified code.
- Avoid `.then().catch()` chains when `async/await` is clearer; keep existing chains if the \
function is not otherwise being rewritten.
- Prefer explicit names over single-letter variables in new code.
- Preserve all exported function signatures unless the Architect plan explicitly allows changes."""


def _typescript_suffix(profile: RepoProfile) -> str:
    return """## Engineer — TypeScript modernization rules (mandatory)
- Replace `var` with `const`/`let`; replace `any` with explicit types or `unknown`.
- Convert CommonJS `require()`/`module.exports` to ESM `import`/`export` only if the project \
already uses ESM — otherwise keep consistent.
- Convert callback or `.then()` chains to `async/await` with typed return signatures.
- Add explicit return types to all modified functions; use strict null checks (`T | null`).
- Prefer `interface` or `type` alias over raw object types for function parameters.
- Use optional chaining (`?.`) and nullish coalescing (`??`) over defensive `if` chains.
- Preserve all exported type signatures and public API contracts."""


def _generic_suffix(profile: RepoProfile, language: str) -> str:
    return f"""## Engineer — Modernization rules (detected language: {language})
- Follow existing project style (imports, formatting, naming conventions) in the supplied context.
- Prefer modern idioms over deprecated or removed APIs per the modernization targets above.
- Preserve all public API signatures and runtime behavior unless explicitly authorized to change.
- Do not introduce new dependencies without noting them in the `summary` field."""


_SUFFIX_DISPATCH = {
    "php": _php_suffix,
    "python": _python_suffix,
    "javascript": _javascript_suffix,
    "typescript": _typescript_suffix,
}


def engineer_modernization_system_suffix(
    profile: RepoProfile, repo_root: Path | None = None
) -> str:
    """Return language-specific Engineer system prompt suffix.

    Accepts optional ``repo_root`` for language auto-detection. The old single-arg
    signature ``engineer_modernization_system_suffix(profile)`` remains compatible.
    """
    effective_lang = resolve_language(
        profile.language,
        getattr(getattr(profile, "language_detection", None), "auto_detect", True),
        repo_root or Path("."),
    )
    fn = _SUFFIX_DISPATCH.get(effective_lang)
    return fn(profile) if fn is not None else _generic_suffix(profile, effective_lang)


def build_language_system_suffix(profile: RepoProfile, language: str) -> str:
    """Build suffix for an explicit language string (bypasses auto-detection)."""
    fn = _SUFFIX_DISPATCH.get(language.lower())
    return fn(profile) if fn is not None else _generic_suffix(profile, language)

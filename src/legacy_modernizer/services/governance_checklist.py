"""Governance checklist from profile + pattern docs (template v0, LLM-ready)."""

from __future__ import annotations

from pathlib import Path

from legacy_modernizer.profile import RepoProfile


def render_governance_markdown(
    profile: RepoProfile,
    pattern_doc_paths: list[Path],
) -> str:
    """Build a checklist markdown from profile patterns and optional user-authored pattern docs."""
    lines: list[str] = [
        "# Modernization governance checklist",
        "",
        f"_Generated for profile **{profile.name}** (`{profile.language}`)._",
        "",
        "## Global dos",
        "",
    ]
    for p in profile.modernization.principles:
        lines.append(f"- [ ] {p}")
    if profile.modernization.libraries_preferred:
        lines.extend(["", "## Preferred libraries / APIs", ""])
        for x in profile.modernization.libraries_preferred:
            lines.append(f"- [ ] Prefer: {x}")
    lines.extend(["", "## Per-pattern dos and don'ts", ""])
    for pat in profile.patterns:
        lines.append(f"### `{pat.id}` — {pat.description or '(no description)'}")
        lines.append(f"- **Do:** {pat.modern_equivalent or '_(set modern_equivalent in profile)_'}")
        if pat.migration_hints:
            lines.append("- **Concrete steps:**")
            for h in pat.migration_hints:
                lines.append(f"  - [ ] {h}")
        if pat.avoid_in_fix:
            lines.append("- **Don't:**")
            for a in pat.avoid_in_fix:
                lines.append(f"  - [ ] Avoid: {a}")
        lines.append("")
    if pattern_doc_paths:
        lines.extend(["## Repo-specific pattern notes (user / UI supplied)", ""])
        for doc in pattern_doc_paths:
            if not doc.is_file():
                lines.append(f"_(Missing file: `{doc}`)_\n")
                continue
            text = doc.read_text(encoding="utf-8", errors="replace").strip()
            if len(text) > 12000:
                text = text[:12000] + "\n\n… _(truncated)_"
            lines.append(f"### Source: `{doc}`\n")
            lines.append(text)
            lines.append("")
    lines.extend(
        [
            "## Review gates (automation)",
            "",
            "- [ ] Impact thresholds respected before code changes.",
            "- [ ] Subagent Analyst/Architect sign-off path followed when enabled.",
            "- [ ] Validation commands in profile pass after changes.",
            "- [ ] PR is draft or reviewed per `human_loop` policy.",
            "",
        ]
    )
    return "\n".join(lines)


def write_governance_checklist(
    profile: RepoProfile,
    pattern_doc_paths: list[Path],
    output: Path,
    *,
    dry_run: bool = False,
    force_template: bool = False,
    repo_root: Path | None = None,
) -> Path:
    from legacy_modernizer.graphs.agents.governance_agent import run_governance_markdown

    output.parent.mkdir(parents=True, exist_ok=True)
    text = run_governance_markdown(
        profile,
        pattern_doc_paths,
        dry_run=dry_run,
        force_template=force_template,
        repo_root=repo_root,
    )
    output.write_text(text, encoding="utf-8")
    return output.resolve()

# Feature: Pattern Doc Templates

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

The `analysis_guidance` field on `StoredRepo` is the operator's primary lever for directing the IntentDiscoveryAgent. However, operators are given no examples of what effective `analysis_guidance` looks like. Common outcomes:

1. Operators write vague guidance like "modernise the code" which produces scattered, low-value findings.
2. Operators omit `analysis_guidance` entirely, resulting in empty discovery runs.
3. Operators for different common goals (upgrade dependencies, migrate test frameworks, fix SQL safety issues, modernise APIs) must write guidance from scratch each time, producing inconsistent quality across repos.

The codebase has no templates or worked examples for common modernization goals. The `docs/` directory covers architecture and middleware decisions but has no operator-facing guidance on *what to ask the agent to do*.

---

## Goal

Provide a set of Markdown templates under `docs/pattern-templates/` that operators can use verbatim or adapt as `analysis_guidance`. Each template covers one recurring modernization category, explains what the agent will look for, suggests scope constraints, and shows an example `profile.yaml` snippet.

Templates are operator-facing documentation (not code). They are used as `analysis_guidance` inputs — the text the IntentDiscoveryAgent receives as its goal. Well-written guidance improves finding quality, reduces hallucinated file paths, and focuses engineer output.

---

## Scope

### In Scope

Four Markdown templates under `docs/pattern-templates/`:

1. `dependency-upgrade.md` — Upgrading pinned, outdated, or vulnerable dependencies
2. `test-framework-migration.md` — Migrating to a modern test framework (e.g., pytest, vitest, JUnit 5)
3. `sql-safety.md` — Finding raw SQL concatenation and replacing with parameterised queries / ORMs
4. `api-modernization.md` — Replacing deprecated HTTP client patterns, raw URL-fetch code, or legacy REST clients

Each template includes:
- **Purpose** — one-sentence summary of the modernization goal
- **When to use** — specific signals that indicate this template applies
- **Suggested `analysis_guidance` text** — ready-to-copy block operators paste into their profile or dashboard
- **Scope guidance** — how to narrow or widen the agent's focus (directory constraints, file type filters)
- **Example profile YAML snippet** — showing `analysis_guidance` and any relevant `patterns:` or `validation_steps:`
- **Definition of Done for the agent** — what a successful agent PR should include
- **Caveats** — known failure modes, files to exclude, language-specific notes

An index file `docs/pattern-templates/README` (plain text) listing all templates.

Update `docs/DEVELOPER_GUIDE.md` to reference `docs/pattern-templates/` in the "Running Discovery" section.

### Out of Scope

- Generating `analysis_guidance` programmatically from the LLM
- UI changes to expose templates in the dashboard
- Language-specific variants of each template (templates are language-agnostic with language-specific notes in the caveats section)
- More than four templates in this iteration

---

## Architecture Overview

This feature is entirely documentation. No Python code changes are required.

Templates live in `docs/pattern-templates/` and are consumed directly by human operators. The text from the "Suggested `analysis_guidance` text" section is pasted into:
- The `analysis_guidance` field in the dashboard UI (via the Patterns tab)
- Or the `analysis_guidance:` field on a `StoredRepo` YAML if the operator manages repos via config files

Templates reference real fields (`analysis_guidance`, `validation_steps`, `patterns`) from the actual `RepoProfile` schema, ensuring accuracy.

---

## Key Files Affected

| File | Change |
|---|---|
| `docs/pattern-templates/dependency-upgrade.md` | New |
| `docs/pattern-templates/test-framework-migration.md` | New |
| `docs/pattern-templates/sql-safety.md` | New |
| `docs/pattern-templates/api-modernization.md` | New |
| `docs/pattern-templates/README` | New index file |
| `docs/DEVELOPER_GUIDE.md` | Add reference to `docs/pattern-templates/` in discovery section |

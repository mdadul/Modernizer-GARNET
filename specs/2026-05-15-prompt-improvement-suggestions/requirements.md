# Prompt Improvement Suggestions

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

When a pattern consistently produces failed worker runs (PR closed without merge, NO-GO
from Analyst, or engineer errors), the root cause is often a mismatch between the pattern's
`description`, `migration_hints`, or `analysis_guidance` text and what the LLM agents
actually need to produce a correct refactor. Today, diagnosing this requires manually
diffing system prompts across runs and correlating with outcomes — there is no tooling to
surface the signal.

Specifically:
- Successful runs (outcome `"done"` with merged PR) and failed runs (outcome `"no_go"` or
  closed PR) for the same `pattern_id` likely differ in context length, task description
  wording, or `analysis_guidance` content.
- The agent has no mechanism to learn from its own run history and suggest targeted prompt
  edits to the operator.
- Operators who want to improve GO rate must guess which prompt element to edit.

---

## Goal

After a configurable threshold of runs accumulates for a pattern, compare the prompt
context of its successful and failed runs, use an LLM (`claude-haiku-4-5` by default) to
generate a concise 1–3 bullet improvement suggestion, and surface this suggestion in a new
**Insights** section on the Patterns tab. Suggestions are stored in a sidecar JSONL file
(`prompt_suggestions.jsonl`) so they persist across server restarts and are not
re-generated on every page load.

---

## Scope

### In scope

- `PromptSuggestion` Pydantic model: `pattern_id`, `generated_at` (ISO-8601),
  `go_run_ids` (list of run IDs sampled), `no_go_run_ids`, `suggestions` (list of 1–3
  strings), `model_id` (which model generated them)
- `services/prompt_improvement.py` — `generate_suggestions(pattern_id, runs_path,
  profile, *, max_sample=5)` function that samples runs, builds a diff-style prompt, and
  calls Bedrock via `invoke_llm_json` (single-turn, no tools)
- New FastAPI route `POST /api/dashboard/repos/{repo_id}/patterns/{pattern_id}/suggest`
  that triggers generation and persists the result; returns `PromptSuggestion`
- New FastAPI route `GET /api/dashboard/repos/{repo_id}/patterns/suggestions` that reads
  all stored suggestions from `prompt_suggestions.jsonl`
- `SubagentConfig.prompt_suggestion_min_each: int = 3` — minimum GO and NO-GO run count
  before generation is attempted (avoids noise from too few samples)
- **Insights** section in `PatternEffectivenessPanel.tsx` (or a sibling card) showing the
  latest suggestion bullets per pattern
- Gate: generation is skipped in `dry_run` mode

### Out of scope

- Automatic application of suggestions to the profile YAML (operator applies manually)
- Prompt diff at the token/character level (semantic summary only via LLM)
- Suggestion versioning or multi-history rollback
- Suggestions for Discovery or intent-discovery agents (worker only)

---

## Architecture Overview

### What constitutes "prompt context" for a run?

Each `WorkerRunRecord` already stores `run_id` and `task_id`. The associated
`BacklogTask` (readable from `backlog.json`) contains:

- `description` — the task's human-readable statement
- `implementation_notes` — `PatternSpec.migration_hints` at task-creation time
- `technical_notes` — Architect output snippets (if stored in `meta`)
- `user_story`, `acceptance_criteria`

In addition, `analysis_guidance` (stored per-repo in `StoredRepo.analysis_guidance`) is
constant across all runs of a repo. We treat it as shared context and do not diff it
between runs; instead we include it once in the suggestion prompt.

For the diff, we compare the `description + implementation_notes` text of sampled GO tasks
versus sampled NO-GO tasks for the same `pattern_id`. This is the most variable element
between runs because it is constructed from LLM output (planner/analyst) that differs run
to run.

### LLM call

```python
# services/prompt_improvement.py
SYSTEM = """You are a prompt engineering assistant for an AI code-modernization platform.
You will be given examples of successful (PR merged) and failed (PR closed without merge)
agent runs for the same code pattern. Your task: identify 1-3 concise improvements to the
task description or migration hints that would raise the success rate.
Respond as JSON: {"suggestions": ["...", "...", "..."]}
"""

user_prompt = f"""
Pattern ID: {pattern_id}

Analysis guidance (shared, not diffed):
{analysis_guidance[:1000]}

Successful run context samples ({len(go_samples)}):
{go_text}

Failed run context samples ({len(no_go_samples)}):
{no_go_text}

Suggest 1-3 bullet improvements.
"""
```

Single call via `invoke_llm_json(profile, user_prompt, system_prompt=SYSTEM,
model_id=get_role_model_id(profile, "discovery"))`. The `discovery` model tier (haiku)
is appropriate — this is a classification/summarisation task.

### Storage

`prompt_suggestions.jsonl` in the same directory as `worker_runs.jsonl`
(`profile.persistence.runs_log_path` parent). Each line is a `PromptSuggestion`
serialised as JSON. On `GET /suggestions`, stream-read and return all (latest-first by
`generated_at`). On `POST /suggest`, append a new line; do not deduplicate (operator can
regenerate at will).

### Frontend

A new `PatternInsightsCard.tsx` component renders below `PatternEffectivenessPanel`. For
each pattern that has stored suggestions, it shows a collapsible `<Accordion>` item with
the latest suggestion bullets as a `<ul>` list and a **Regenerate** button that fires
`POST /suggest`.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `PromptSuggestion` model |
| `src/legacy_modernizer/services/prompt_improvement.py` | New module |
| `src/legacy_modernizer/graphs/llm_utils.py` | Consumed (no change); `invoke_llm_json` + `get_role_model_id` used |
| `src/legacy_modernizer/api/routes/repos.py` | Add POST + GET suggestion routes |
| `src/legacy_modernizer/profile.py` | Add `SubagentConfig.prompt_suggestion_min_each` |
| `web/src/api/schemas.ts` | Add `PromptSuggestion` type |
| `web/src/api/client.ts` | Add `fetchSuggestions` + `triggerSuggest` helpers |
| `web/src/features/patterns/PatternInsightsCard.tsx` | New component |

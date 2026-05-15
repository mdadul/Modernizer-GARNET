# Pattern Effectiveness Scoring

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

The agent runs worker tasks against patterns defined in `RepoProfile.patterns` (each
`PatternSpec` identified by `pattern_id`). After dozens of runs the operator has no
aggregated signal about which patterns are producing merged PRs versus being consistently
closed without merge. `worker_runs.jsonl` contains a `WorkerRunRecord` per task with
`outcome` and `pr_url`, but no tooling reads across these records to compute a per-pattern
GO/NO-GO rate. Operators have to grep the JSONL file manually, and patterns with chronic
NO-GO outcomes keep consuming Bedrock budget indefinitely.

Without a scored view, the operator cannot:

- Identify patterns that have a 0 % GO rate over 20+ runs and should be retired or rewritten.
- Know which patterns are performing reliably (≥ 80 % GO) and can be set to auto-approve.
- Surface patterns that recently flipped from healthy to degraded (regression signal).

---

## Goal

After each worker run, compute a per-pattern effectiveness score
(`go_rate = merged_count / total_runs`) from `worker_runs.jsonl`. Expose the scores via a
new `GET /api/repos/{repo_id}/patterns/effectiveness` endpoint. Surface the scores in the
**Patterns tab** of the React frontend as a coloured badge (Green / Yellow / Red) next to
each pattern ID, and a sortable table view for patterns that have accumulated enough data
(configurable minimum run count `N`).

---

## Scope

### In scope

- `PatternEffectivenessRecord` Pydantic model: `pattern_id`, `total_runs`,
  `go_count`, `no_go_count`, `go_rate` (float 0–1), `badge` (`green`/`yellow`/`red`/`grey`),
  `last_run_at` (ISO-8601 or `null`)
- `compute_effectiveness(runs_path, min_runs)` pure function in a new
  `services/effectiveness.py` module that reads `worker_runs.jsonl` and returns
  `dict[str, PatternEffectivenessRecord]`
- New FastAPI route `GET /api/dashboard/repos/{repo_id}/patterns/effectiveness` returning
  a list of `PatternEffectivenessRecord`
- Patterns tab badge: coloured pill appended to each pattern row in `PatternEditor.tsx`
  (or a sibling `PatternEffectivenessPanel.tsx` component)
- Badge thresholds configurable via `SubagentConfig` (new field
  `pattern_effectiveness_min_runs: int = 5`); below `min_runs` → grey badge
- GO outcome definition: `WorkerRunRecord.outcome == "done"` and `pr_url` is non-null
- NO-GO outcome definition: `outcome in ("no_go", "error", "blocked")` or `pr_url` is null
  with `outcome == "done"` treated as ambiguous GO (counted as GO; note logged)

### Out of scope

- Automatic pattern retirement or disabling (human decision after review)
- Time-windowed scoring (last N days vs. all-time); first version is lifetime-only
- Per-file or per-finding breakdown
- Discovery-phase findings counts (that is `profile-diff-prs`, a separate feature)

---

## Architecture Overview

### Data source

`worker_runs.jsonl` is appended by `JsonBacklogStore.append_run` after every worker task.
Each line is a JSON object serialised from `WorkerRunRecord`. The `pattern_id` is present
on the associated `BacklogTask` but not currently on `WorkerRunRecord`. To link runs to
patterns without requiring a join, `WorkerRunRecord` must gain an optional
`pattern_id: str | None = None` field (additive, backward-compatible).

### Score computation

```python
# services/effectiveness.py
from legacy_modernizer.backlog.models import PatternEffectivenessRecord, WorkerRunRecord

BADGE_GREEN  = 0.75   # go_rate >= 0.75
BADGE_YELLOW = 0.40   # go_rate >= 0.40

def compute_effectiveness(
    runs_path: Path,
    min_runs: int = 5,
) -> dict[str, PatternEffectivenessRecord]:
    ...
```

Logic:
1. Stream-read `worker_runs.jsonl`; skip lines missing `pattern_id`.
2. Accumulate `(go_count, no_go_count, last_run_at)` per `pattern_id`.
3. Compute `go_rate = go_count / (go_count + no_go_count)`.
4. Assign badge: `grey` if `total_runs < min_runs`, else `green`/`yellow`/`red` by
   threshold.

### New API endpoint

Registered under the existing `repos.router` (prefix `/api/dashboard`):

```
GET /api/dashboard/repos/{repo_id}/patterns/effectiveness
```

Response: `list[PatternEffectivenessRecord]` (JSON array, sorted by `go_rate` ascending so
lowest-scoring patterns appear first for triage).

Resolves `runs_path` from the repo's `StoredRepo.runs_log_path` (falling back to
`profile.persistence.runs_log_path`). Returns `[]` when the file does not yet exist (new
repos).

### Frontend

`web/src/features/patterns/PatternEditor.tsx` currently renders a freeform textarea for
`analysis_guidance`. A new sibling component `PatternEffectivenessPanel.tsx` renders a
shadcn/ui `<Table>` of pattern scores fetched from the endpoint above. The badge is a
`<Badge variant="outline">` coloured via Tailwind:

- `green`: `text-green-700 bg-green-50 border-green-200`
- `yellow`: `text-yellow-700 bg-yellow-50 border-yellow-200`
- `red`: `text-red-700 bg-red-50 border-red-200`
- `grey`: `text-slate-500 bg-slate-50 border-slate-200` (insufficient data)

The panel is fetched once on mount and on every completed job event (SSE `type: "done"`).

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `pattern_id: str \| None = None` to `WorkerRunRecord`; add `PatternEffectivenessRecord` model |
| `src/legacy_modernizer/graphs/worker.py` | Pass `task.pattern_id` into `WorkerRunRecord` when appending |
| `src/legacy_modernizer/services/effectiveness.py` | New module — `compute_effectiveness()` |
| `src/legacy_modernizer/api/routes/repos.py` | Add `GET /{repo_id}/patterns/effectiveness` route |
| `src/legacy_modernizer/schemas/agent.py` | Add `PatternEffectivenessResponse` schema if needed |
| `web/src/api/schemas.ts` | Add `PatternEffectivenessRecord` TypeScript type |
| `web/src/api/client.ts` | Add `fetchPatternEffectiveness(repoId)` helper |
| `web/src/features/patterns/PatternEffectivenessPanel.tsx` | New component — badge table |
| `web/src/features/repos/RepoDetail.tsx` (or equivalent) | Mount `PatternEffectivenessPanel` in Patterns tab |

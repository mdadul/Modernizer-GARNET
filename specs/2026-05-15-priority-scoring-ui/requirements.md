# Priority Scoring UI

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

The Board tab displays a task's `priority` as a raw integer (e.g. `85`) and a
`priority_label` (`high`/`medium`/`low`). Operators do not know what drove the number —
whether it came from `PatternSpec.priority`, a severity modifier, or the blast-radius
estimate. Without that breakdown, tuning profiles is guesswork and triage conversations
are unproductive ("why is this high priority?").

The data to answer that question already exists across `PatternSpec.priority`,
`Finding.severity`, and the `ImpactResult` returned by `services/impact.py`, but it is not
persisted on the task. Operators must mentally reconstruct the score from multiple YAML
fields.

---

## Goal

Persist a `priority_components` breakdown dict on every `BacklogTask` at task-creation time.
Expose the components in the Board tab as a hover tooltip on the priority badge, so operators
can see at a glance what drove the score and where to tune the profile.

---

## Scope

### In scope

- Add `priority_components: dict` to `BacklogTask` with sub-keys `severity`, `blast_radius`,
  and `pattern_weight`.
- Populate `priority_components` inside `findings_to_tasks` in `services/prioritizer.py`.
- Expose `priority_components` through the existing `backlog-board` API response (no new
  endpoint; the field is already part of `BacklogTask.model_dump`).
- Add a tooltip on the priority badge in `web/src/components/TaskBoard.tsx` (or the board
  card component) using the shadcn/ui `Tooltip` component.
- Unit tests covering `priority_components` population and the API response shape.

### Out of scope

- Changing the scoring algorithm itself (component values are informational; numeric
  `priority` is still computed as today).
- A separate "priority breakdown" page or drill-down sheet (tooltip only for this spec).
- Blast-radius running at discover time for all findings (expensive; use stored value only
  if already computed, otherwise surface `null`).
- Per-operator weighting configuration.

---

## Architecture Overview

### Data model change — `BacklogTask`

```python
priority_components: dict = Field(
    default_factory=dict,
    description=(
        "Breakdown of the numeric priority score. "
        "Keys: severity (str), blast_radius (int|None), pattern_weight (int)."
    ),
)
```

Example value:

```json
{
  "severity": "error",
  "blast_radius": 12,
  "pattern_weight": 40
}
```

`severity` — the `Finding.severity` string (`"info"`, `"warning"`, `"error"`).
`blast_radius` — `None` if impact has not been run at discover time; integer otherwise.
`pattern_weight` — the raw `PatternSpec.priority` value (lower = higher priority, 1–100).

### Population in `findings_to_tasks`

In `prioritizer.py`, after `priority = pmap.get(f.pattern_id, 100)` is resolved, add:

```python
priority_components = {
    "severity": f.severity,
    "blast_radius": None,   # populated by worker if impact is run later
    "pattern_weight": priority,
}
```

Pass to `BacklogTask(... priority_components=priority_components ...)`.

For intent-discovery findings the same applies; `blast_radius` defaults to `None`.

### Blast-radius back-fill (worker path)

In `graphs/worker.py`, the `_node_impact_gate` already calls `impact_for_task`. After the
result is computed, update `task.priority_components["blast_radius"]` with
`impact_result.blast_radius` before continuing. This is an in-memory update persisted when
the task status is written back.

### API

No schema change required. `BacklogTask.model_dump(mode="json")` already serialises all
fields; `priority_components` is included automatically.

### Frontend — Tooltip on priority badge

**File:** `web/src/components/TaskBoard.tsx` (or the card sub-component that renders the
priority badge).

Use the shadcn/ui `Tooltip` / `TooltipContent` already available in the design system:

```tsx
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/components/ui/tooltip'

function PriorityBadge({ task }: { task: BacklogTask }) {
  const c = task.priority_components ?? {}
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className={priorityClass(task.priority_label)}>
          {task.priority_label}
        </span>
      </TooltipTrigger>
      <TooltipContent side="top" className="text-[11px]">
        <table className="border-separate border-spacing-x-2">
          <tbody>
            <tr><td className="text-[#9AA3BE]">Severity</td><td>{c.severity ?? '—'}</td></tr>
            <tr><td className="text-[#9AA3BE]">Blast radius</td><td>{c.blast_radius ?? '—'}</td></tr>
            <tr><td className="text-[#9AA3BE]">Pattern weight</td><td>{c.pattern_weight ?? '—'}</td></tr>
          </tbody>
        </table>
      </TooltipContent>
    </Tooltip>
  )
}
```

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `priority_components: dict` to `BacklogTask` |
| `src/legacy_modernizer/services/prioritizer.py` | Populate `priority_components` in `findings_to_tasks` |
| `src/legacy_modernizer/graphs/worker.py` | Back-fill `blast_radius` after `_node_impact_gate` |
| `web/src/components/TaskBoard.tsx` | `PriorityBadge` with shadcn Tooltip |
| `web/src/api/schemas.ts` | Add `priority_components` field to `BacklogTask` TypeScript type |
| `tests/test_prioritizer.py` | Assert `priority_components` populated correctly |
| `tests/test_backlog_board_api.py` (new or extend) | Assert API response includes `priority_components` |

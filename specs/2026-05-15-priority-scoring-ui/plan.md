# Priority Scoring UI — Implementation Plan

**Ref:** `requirements.md` (2026-05-15)

---

## Step Groups

### Step 1 — Add `priority_components` to `BacklogTask`

**File:** `src/legacy_modernizer/backlog/models.py`

Add after `priority_label`:

```python
priority_components: dict = Field(
    default_factory=dict,
    description=(
        "Score breakdown: severity (str), blast_radius (int|None), pattern_weight (int)."
    ),
)
```

Default `{}` keeps all existing `backlog.json` files valid — old tasks deserialise with an
empty dict, and the tooltip will render `—` for missing keys.

---

### Step 2 — Populate `priority_components` in `findings_to_tasks`

**File:** `src/legacy_modernizer/services/prioritizer.py`

In the `for f in findings:` loop, immediately after `priority = pmap.get(f.pattern_id, 100)`:

```python
priority_components: dict = {
    "severity": f.severity,
    "blast_radius": None,
    "pattern_weight": priority,
}
```

Pass it to `BacklogTask(...)`:

```python
tasks.append(
    BacklogTask(
        ...
        priority_components=priority_components,
    )
)
```

No existing callers change signature; `priority_components` has a default.

---

### Step 3 — Back-fill `blast_radius` in the worker pipeline

**File:** `src/legacy_modernizer/graphs/worker.py`

Locate `_node_impact_gate` (the node that calls `impact_for_task`). After computing
`result: ImpactResult`, update the task in state:

```python
task = state["task"]
result = impact_for_task(repo_root, profile, task)
# back-fill blast_radius into components
components = dict(task.priority_components)
components["blast_radius"] = result.blast_radius
task = task.model_copy(update={"priority_components": components})
return {**state, "task": task, "impact": result}
```

`model_copy` is the Pydantic v2 immutable-update pattern consistent with the architecture
rule of not mutating state in place.

---

### Step 4 — TypeScript type update

**File:** `web/src/api/schemas.ts`

Add to the `BacklogTask` interface (or type):

```typescript
priority_components?: {
  severity?: string
  blast_radius?: number | null
  pattern_weight?: number
}
```

`?` throughout because old tasks from an existing backlog may lack the key.

---

### Step 5 — `PriorityBadge` component with tooltip

**File:** `web/src/components/TaskBoard.tsx`

1. Import shadcn Tooltip primitives (already in `web/src/components/ui/tooltip.tsx`):

```tsx
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip'
```

2. Define `PriorityBadge`:

```tsx
const PRIORITY_CLASS: Record<string, string> = {
  high:   'bg-[#FEE2E2] text-[#DC2626] border-[#FCA5A5]',
  medium: 'bg-[#FEF9C3] text-[#CA8A04] border-[#FDE047]',
  low:    'bg-[#F0FDF4] text-[#16A34A] border-[#86EFAC]',
}

function PriorityBadge({ task }: { task: BacklogTask }) {
  const label = task.priority_label ?? 'medium'
  const c = task.priority_components ?? {}
  const rows: [string, string | number][] = [
    ['Severity',      c.severity      ?? '—'],
    ['Blast radius',  c.blast_radius  ?? '—'],
    ['Pattern weight',c.pattern_weight ?? '—'],
  ]
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <span
            className={
              `inline-flex cursor-default items-center rounded border px-1.5 py-0.5 ` +
              `text-[10px] font-semibold uppercase tracking-wide ` +
              (PRIORITY_CLASS[label] ?? PRIORITY_CLASS.medium)
            }
          >
            {label}
          </span>
        </TooltipTrigger>
        <TooltipContent side="top" className="min-w-[160px] p-2 text-[11px]">
          <table className="border-separate border-spacing-x-3">
            <tbody>
              {rows.map(([k, v]) => (
                <tr key={k}>
                  <td className="text-[#9AA3BE]">{k}</td>
                  <td className="font-medium text-[#1A2332]">{String(v)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  )
}
```

3. Replace any existing raw priority badge in `TaskBoard.tsx` with `<PriorityBadge task={task} />`.

---

### Step 6 — Tests

See `validation.md` for test table.

**File:** `tests/test_prioritizer.py` — extend existing file with:

- `test_findings_to_tasks_populates_priority_components`
- `test_priority_components_severity_matches_finding`
- `test_priority_components_blast_radius_default_none`
- `test_priority_components_pattern_weight_from_spec`

---

## Implementation Order

1. `models.py` — add field (no behaviour change)
2. `prioritizer.py` — populate at task creation
3. `worker.py` — back-fill blast radius
4. `schemas.ts` — TypeScript type
5. `TaskBoard.tsx` — `PriorityBadge` with tooltip
6. Tests

---

## Files Changed

| File | Nature of change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `priority_components: dict` |
| `src/legacy_modernizer/services/prioritizer.py` | Populate `priority_components` in `findings_to_tasks` |
| `src/legacy_modernizer/graphs/worker.py` | Back-fill `blast_radius` in `_node_impact_gate` |
| `web/src/api/schemas.ts` | Add `priority_components` to `BacklogTask` |
| `web/src/components/TaskBoard.tsx` | `PriorityBadge` with shadcn Tooltip |
| `tests/test_prioritizer.py` | 4 new test cases |

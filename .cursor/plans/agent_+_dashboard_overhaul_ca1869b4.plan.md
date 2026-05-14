---
name: Agent + Dashboard Overhaul
overview: Upgrade the Planner→Analyst→Architect→Engineer pipeline with smarter tools, stronger prompts, and pipeline correctness fixes; then fully redesign the dashboard UI (same Tailwind v4 + shadcn stack) with a clear information architecture and real-time agent visibility.
todos:
  - id: tools-new
    content: Add list_directory_tree, find_symbol, read_file_range tools to agent_tools.py and tool_executor.py; improve search_code (context lines, file glob) and find_imports (language-aware regex)
    status: pending
  - id: prompts-upgrade
    content: "Upgrade system prompts for Planner, Analyst, Architect, Engineer: inject Pydantic JSON schemas, require tool usage before output, fix PHP/Python suffix heuristic in modernization_context.py"
    status: pending
  - id: pipeline-fixes
    content: Fix Architect hard-stop on analyst veto, Engineer multi-round merge strategy, Discovery batching all-batch accumulation, ToolExecutor pre-execution cap check
    status: pending
  - id: ui-shell
    content: Redesign AppShell.tsx into a three-panel layout (repo sidebar, main content, right detail panel); update dashboard-url.ts with panel param
    status: pending
  - id: ui-overview-board
    content: Redesign Overview tab (Repo Health Card + progress checklist) and Board tab (functional + buttons, richer cards, SSE task detail)
    status: pending
  - id: ui-agent-tab
    content: Redesign Agent tab with pipeline progress stepper (Planner→Analyst→Architect→Engineer→PR), wire SSE instead of polling, expose recover_stale input, show quota rings
    status: pending
  - id: ui-analysis-patterns
    content: Improve Analysis tab (collapsible finding cards, Accept button) and Patterns tab (markdown preview, Test pattern dry-run)
    status: pending
  - id: ui-components
    content: Add Stepper, ProgressRing, LogStream, StatusBadge to components/ui/; add Notification Center drawer; add dark/light mode toggle
    status: pending
isProject: false
---

# Agent + Dashboard Overhaul

## Part 1 — Agent Capabilities

### 1A. Better Tools (`src/legacy_modernizer/tools/agent_tools.py` + `tool_executor.py`)

Current gaps → fixes:

- **`search_code`**: drops `--max-count 1`; adds `-C 3` context lines; adds optional `file_glob` filter; returns match count header
- **`find_imports`**: replace naive substring `rg` with language-aware import regex patterns (PHP `use/require/include`, Python `import/from`, JS/TS `import/require`)
- **`list_directory_tree`** *(new)*: recursive `find`/`rg --files` with depth cap and extension filter; gives agents structural orientation before reading
- **`find_symbol`** *(new)*: locate function/class/method definitions by name using `rg` with language-specific patterns (e.g. `def foo`, `function foo`, `class Foo`); returns file + line number
- **`read_file_range`** *(new)*: read a specific line range from a file (avoids full-file reads for large files)

Register all five new tools in `ToolExecutor._EXECUTOR_MAP` and define Bedrock-compatible schemas.

**Tool sets per agent:**
- Planner/Analyst/Architect: add `list_directory_tree`, `find_symbol`, `read_file_range`; keep `find_imports` (improved)
- Engineer: add `list_directory_tree`, `read_file_range`; keep `run_linter`

### 1B. Stronger Prompts

Files: `analyst.py`, `architect.py`, `planner.py`, `engineer.py`, `modernization_context.py`

- **Analyst**: add explicit "use `list_directory_tree` first, then `find_symbol` to verify callers before estimating blast radius"; inject JSON schema of `AnalystReportPayload` into system prompt so output matches Pydantic model
- **Architect**: inject `ArchitectStructuredPayload` JSON schema; add "you MUST call `read_file_range` on every file you plan to change before generating steps"; reinforce: if `analyst_go = no_go` → output `{"skip": true, "reason": "..."}`
- **Planner**: use `list_directory_tree` as first required step; add cross-task context block (last N completed task titles from backlog passed as context)
- **Engineer**: add "call `read_file_range` on each target file before emitting `file_changes`"; enforce: `file_changes` paths must be a subset of `architect_payload.files`
- **`modernization_context.py`**: fix the Python/PHP suffix heuristic; expand language-specific best-practice snippets

### 1C. Smarter Pipeline (`worker.py`, `architect.py`, `discovery_agent.py`, `engineer.py`)

| Issue | Fix |
|-------|-----|
| Architect runs even after Analyst veto | Add explicit check in `_architect_node`: if `state["analyst_go"] == False`, return early with skip payload; add graph edge `analyst → finalize_no_pr` shortcut |
| Engineer multi-round merges paths last-wins | Change merge strategy: track per-path "rounds applied"; only accept a later round's version if it passes the linter; accumulate unique paths across rounds |
| Discovery batching: only first batch LLM-ordered | Fix loop in `refine_findings_with_llm` to accumulate all batch results before applying `_apply_cap` |
| Tool call cap fires after the fact | Move cap check before execution; return a structured error message so the LLM can stop gracefully |

---

## Part 2 — Dashboard Redesign

### New Information Architecture

Replace the current single-page tab soup with a **three-panel layout**:

```
┌──────────────┬──────────────────────────────────────┬──────────────┐
│  Repo List   │         Main Content Area            │  Side Panel  │
│  (sidebar)   │  (tab-driven: Overview / Board /     │  (task detail│
│              │   Agent / Patterns / Analysis)       │   or logs)   │
└──────────────┴──────────────────────────────────────┴──────────────┘
```

Key layout files to rewrite:
- [`web/src/app/AppShell.tsx`](web/src/app/AppShell.tsx) — new three-panel shell
- [`web/src/lib/dashboard-url.ts`](web/src/lib/dashboard-url.ts) — add `?panel=` param for right side panel

### Tab-by-tab redesign

**Overview tab** (`features/overview/OverviewTab.tsx`)
- Replace static path list with a **Repo Health Card**: GitHub link, last run timestamp, last outcome badge, quota usage bar, "quick actions" (Run Cycle, Discover, Governance)
- "Journey" steps become a **progress checklist** with ✓ / ○ per step based on actual state

**Board tab** (`components/TaskBoard.tsx`, `features/board/`)
- Make column "+" buttons functional: open `AddTaskSheet` (manual task entry against backlog JSON)
- Replace plain cards with richer cards: priority badge, pattern tag, estimated blast radius, last-updated timestamp
- Right-panel: `TaskDetailSheet` converts polling (every 5s) → SSE subscription using existing `…/agent-jobs/{id}/stream`

**Agent tab** (`features/agent/AgentTab.tsx`)
- Replace coarse job log with a **pipeline progress stepper**: Planner → Analyst → Architect → Engineer → PR, each node shows status (pending / running / done / skipped / vetoed) updated via SSE
- Wire `EventSource` to `…/agent-jobs/{id}/stream` (already exists on backend) — drop polling
- Expose `recover_stale older_than_minutes` as an input (currently hardcoded to 90)
- Show quota bars (discover / worker / governance) as visual progress rings, not raw numbers

**Analysis tab** (`features/analysis/AnalysisTab.tsx`)
- Keep SSE stream log; add collapsible finding cards instead of raw text lines
- Add "Accept findings" button that immediately triggers discover merge (calls `POST /api/dashboard/repos/{id}/analyze-jobs` without dry_run)

**Patterns tab** (`features/patterns/PatternEditor.tsx`)
- Add syntax-highlighted preview pane next to the textarea (markdown render of `analysis_guidance`)
- Add "Test pattern" button that runs a dry-run analysis stream inline

### Shared component updates

- [`web/src/components/ui/`](web/src/components/ui/) — add `Stepper`, `ProgressRing`, `LogStream`, `StatusBadge` components
- Replace `sonner` toast placement with a persistent **Notification Center** drawer (icon in header)
- Dark/light mode toggle in header (CSS variable swap, already using Tailwind v4 vars)

---

## Execution order

```mermaid
flowchart TD
    T1["1A: New agent tools"] --> T3["1C: Pipeline fixes"]
    T2["1B: Prompt upgrades"] --> T3
    T3 --> T4["Backend integration tests"]
    T5["2: UI shell + layout"] --> T6["Tab redesigns"]
    T6 --> T7["SSE wiring (Agent tab)"]
    T7 --> T8["New UI components"]
```

Backend and frontend tracks are independent and can proceed in parallel.

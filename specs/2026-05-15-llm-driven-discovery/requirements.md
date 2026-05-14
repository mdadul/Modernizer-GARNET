# Feature: LLM-Driven Discovery

**Date:** 2026-05-15
**Status:** Draft
**Author:** Habibur Rahman

---

## Problem

The current pipeline is regex-first. Operators must write regex patterns in `profile.yaml` to get any findings. This is a barrier for non-technical users and for goals that are hard to express as regex. The system is rebuilt to be fully LLM-driven: no regex, no `PatternSpec`, no scanner.

---

## Goal

Operators describe modernization goals in plain English via `analysis_guidance`. The LLM autonomously explores the codebase using code-reading tools, produces findings, ranks them, and writes them to the backlog — without any regex.

**Example operator input:**
> "Refactor all React class components to functional components with hooks."

**Expected output:** Backlog tasks, one per file, ready for the Worker pipeline.

---

## Scope

### In scope
- New LLM agent: `IntentDiscoveryAgent` — tool-using ReAct loop that reads the codebase and generates findings from `analysis_guidance`
- Remove `_scan_node` (regex scanner) — replaced by `_intent_discover_node`
- Remove `PatternSpec` class and `patterns` field from `profile.py` and all callers
- Remove `scanner.py` scan logic (keep `_finding_id` and `_snippet_hash` helpers or move them)
- Update `modernization_context.py`, `governance_checklist.py`, `governance_agent.py`, `prioritizer.py`, `repo_analysis.py` to remove all `profile.patterns` references
- New guardrail fields: `intent_discovery_max_tasks`, `intent_discovery_max_tool_calls`
- `analysis_guidance` on `StoredRepo` is the sole operator input — no new UI fields needed

### Out of scope
- Changing the Worker pipeline structure (findings become `BacklogTask` objects identically to today)
- New UI components
- Multi-turn conversation with the operator

---

## Architecture

### Current flow
```
scan (regex patterns) → refine (LLM ranks hits) → merge_write (backlog)
```

### New flow
```
intent_discover (LLM explores codebase from guidance) → refine (LLM re-ranks) → merge_write (backlog)
```

The regex `_scan_node` is **deleted**. `PatternSpec` and `profile.patterns` are **deleted**. Everything is LLM-driven.

`_intent_discover_node` runs when `stored.analysis_guidance` is non-empty. If empty, returns an empty findings list and the graph completes with nothing written to the backlog.

---

## IntentDiscoveryAgent

### Behaviour
A ReAct-style agent loop delegated to `invoke_llm_json_with_tools` (already exists in `llm_utils.py`). The LLM:
1. Receives `analysis_guidance`, repo language, and `modernization.principles` as a system prompt
2. Calls tools to explore the codebase (list directories, search, read files)
3. Emits `{"findings": [...]}` JSON when done

Loop terminates when:
- The LLM emits `{"findings": ...}`, **or**
- `intent_discovery_max_tool_calls` rounds are exhausted

### Tools available
Reuses `ANALYSIS_TOOL_SCHEMAS` from `legacy_modernizer.tools.agent_tools`:
- `read_file` — read an entire file
- `read_file_range` — read a line range
- `search_code` — ripgrep keyword search
- `list_files` — list files in a dir
- `list_directory_tree` — directory structure
- `find_imports` — find all imports of a symbol
- `find_symbol` — locate a function/class

### LLM output schema
```json
{
  "findings": [
    {
      "file_path": "src/components/Counter.js",
      "line": 5,
      "description": "Class component Counter — refactor to functional component with hooks",
      "rationale": "Uses this.state and this.setState; no lifecycle methods complicate migration",
      "severity": "warning"
    }
  ]
}
```

Each finding becomes a `Finding` with `pattern_id = "intent:<slug-of-guidance>"`.
The `description` is stored in `Finding.snippet` and flows into the Worker as task context — it replaces the `PatternSpec.modern_equivalent` / `migration_hints` that no longer exist.

### System prompt (outline)
```
You are the Intent Discovery agent. Find all files in this repository matching
the operator's modernization goal.

Operator goal: {analysis_guidance}
Repository language: {language}
Modernization context: {modernization_principles}

Use tools to explore. When done, respond with {"findings": [...]}.

Rules:
- Only include files you have actually read or searched
- Do not invent file paths; only use paths returned by tools
- Each finding must have: file_path, line, description, rationale, severity
- Limit to the {max_tasks} most important (highest value/risk first)
- Exclude node_modules, dist, vendor, generated files
```

---

## Data Model Changes

### `profile.py` — Remove `PatternSpec`
Delete the entire `PatternSpec` class and the `patterns` field on `RepoProfile`:
```python
# DELETE this class entirely
class PatternSpec(BaseModel):
    ...

# DELETE this field from RepoProfile
patterns: list[PatternSpec] = Field(default_factory=list)
```

### `profile.py` — `GuardrailsConfig`
Add two fields:
```python
intent_discovery_max_tasks: int = 20
intent_discovery_max_tool_calls: int = 30
```

### `profile.py` — `AgentsConfig`
No changes. `discovery_llm_enabled` continues to control the `_refine_findings_node`. No new flag for intent discovery — it activates automatically when `analysis_guidance` is non-empty.

### `backlog/models.py` — `Finding`
No changes. `pattern_id` already accepts arbitrary strings.

---

## Pattern Cleanup — All Callers

### `scanner.py`
Delete `scan_repo()`. The file can be kept only for `_finding_id()` and `_snippet_hash()` helpers which are reused by `IntentDiscoveryAgent`. Rename file to `finding_utils.py` or move helpers inline.

### `modernization_context.py`
- Delete `_pattern_for()` function
- Remove `PatternSpec` import
- Remove the `pattern_id` parameter from `build_modernization_context()` (no longer needed for lookup)
- Delete the `spec = _pattern_for(...)` block and the `spec.modern_equivalent` / `migration_hints` / `avoid_in_fix` injections
- The Worker now gets task-specific context from `Finding.snippet` (the LLM's `description`) rather than from `PatternSpec` fields

### `governance_checklist.py`
- Delete the `for pat in profile.patterns:` loop and the entire "Per-pattern dos and don'ts" section from `render_governance_markdown()`
- Replace with an operator guidance section using `analysis_guidance` if available

### `governance_agent.py`
- Remove `patterns` from the `_profile_block()` JSON payload
- The governance prompt will be grounded in `modernization.principles` and `analysis_guidance` instead

### `prioritizer.py`
- Delete `pmap = {p.id: p.priority for p in profile.patterns}`
- Intent findings have no pattern-derived priority. Use a fixed default (`100`) or sort by finding order (the LLM already ranks by importance)

### `repo_analysis.py`
- Delete `n_yaml = len(prof.patterns)` and the message that references regex pattern counts
- Replace with a message confirming LLM-driven discovery is active when `analysis_guidance` is set

---

## Discovery Graph Changes

### Removed: `_scan_node`
Deleted entirely.

### New: `_intent_discover_node`
```python
def _intent_discover_node(state: dict) -> dict:
    guidance = (state.get("analysis_guidance") or "").strip()
    if not guidance:
        logger.warning("intent_discover: no analysis_guidance — skipping")
        return {**state, "findings": []}
    intent_findings = run_intent_discovery(
        root=Path(state["repo_root"]),
        profile=state["profile"],
        guidance=guidance,
        dry_run=state.get("dry_run", False),
    )
    logger.info("intent_discover: produced %d findings", len(intent_findings))
    return {**state, "findings": intent_findings}
```

### Updated graph wiring
```
# Old: START → scan → refine → merge_write → END
# New: START → intent_discover → refine → merge_write → END
```

### `run_discover` signature change
Add `analysis_guidance: str = ""` parameter; include it in the initial state dict.

---

## Caller Changes

### `agent_jobs.py`
Both `run_discover(...)` calls get `analysis_guidance=stored.analysis_guidance or ""`.

### `repo_analysis.py`
The single `run_discover(...)` call gets `analysis_guidance=stored.analysis_guidance or ""`.

---

## Guardrails & Safety

| Concern | Mitigation |
|---|---|
| LLM invents file paths | Validate with `(root / file_path).resolve().is_file()` |
| Path traversal | Confirm resolved path starts with `str(root.resolve())` |
| Too many tool calls | Cap via `intent_discovery_max_tool_calls` passed as `max_rounds` |
| Too many findings | Slice to `intent_discovery_max_tasks` before validation |
| Sensitive files | `blocked_path_substrings` applied in `ToolExecutor` |
| Hallucinated line numbers | Normalise to `max(1, line)`; Worker re-reads the file anyway |
| Dry run | Check `profile.subagents.run_llm_in_dry_run`; return `[]` if False |

---

## Configuration Reference

```yaml
# profile.yaml — patterns section removed entirely

guardrails:
  intent_discovery_max_tasks: 20
  intent_discovery_max_tool_calls: 30

modernization:
  principles:
    - "Prefer functional components over class components"
  # ... other modernization config unchanged
```

`analysis_guidance` is set via the dashboard Patterns tab (existing field, no UI change needed).

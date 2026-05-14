# Implementation Plan: LLM-Driven Discovery

See feature spec: `requirements.md`

---

## Step 1 — Profile: Remove `PatternSpec`, Add Guardrail Fields

**File:** `src/legacy_modernizer/profile.py`

1. Delete the entire `PatternSpec` class
2. Delete `patterns: list[PatternSpec] = Field(default_factory=list)` from `RepoProfile`
3. Remove `PatternSpec` from any `__all__` or public imports
4. Add to `GuardrailsConfig`:
   ```python
   intent_discovery_max_tasks: int = 20
   intent_discovery_max_tool_calls: int = 30
   ```

No migration needed — existing YAML profiles with a `patterns:` block will have it silently ignored by Pydantic once the field is removed.

---

## Step 2 — Pattern Cleanup Across Callers

### 2a. `src/legacy_modernizer/scanner.py`
- Delete `scan_repo()` entirely
- Keep `_finding_id()` and `_snippet_hash()` — they are reused by the new agent
- Remove `scan_repo` from any `__init__.py` exports

### 2b. `src/legacy_modernizer/graphs/subagents/modernization_context.py`
- Delete `_pattern_for()` function
- Remove `PatternSpec` from the import line
- Remove the `pattern_id: str` parameter from `build_modernization_context()`
- Delete the `spec = _pattern_for(profile, pattern_id)` block and the `spec.modern_equivalent` / `migration_hints` / `avoid_in_fix` injection (lines 85–96)
- Update all callers of `build_modernization_context()` to drop the `pattern_id` argument

### 2c. `src/legacy_modernizer/services/governance_checklist.py`
- Delete the `for pat in profile.patterns:` loop (the "Per-pattern dos and don'ts" section)
- Optionally add an operator guidance section:
  ```python
  # Replace per-pattern block with:
  # (governance_checklist receives no analysis_guidance today — leave section empty or remove)
  ```

### 2d. `src/legacy_modernizer/graphs/agents/governance_agent.py`
- Remove `patterns` from `_profile_block()` JSON payload:
  ```python
  # DELETE:
  patterns = [{"id": p.id, ...} for p in profile.patterns]
  payload = {..., "patterns": patterns}

  # REPLACE with (no patterns key):
  payload = {
      "profile_name": profile.name,
      "language": profile.language,
      "modernization": {...},
  }
  ```

### 2e. `src/legacy_modernizer/graphs/llm_utils.py`
Add `max_rounds` parameter to `invoke_llm_json_with_tools()` and pass it through:
```python
# Before:
def invoke_llm_json_with_tools(
    profile: RepoProfile,
    user_prompt: str,
    repo_root: Path,
    tools: list[dict[str, Any]],
    *,
    system_prompt: str | None = None,
) -> dict[str, Any]:
    text = invoke_llm_with_tools(
        profile, user_prompt, repo_root, tools, system_prompt=system_prompt
    )

# After:
def invoke_llm_json_with_tools(
    profile: RepoProfile,
    user_prompt: str,
    repo_root: Path,
    tools: list[dict[str, Any]],
    *,
    system_prompt: str | None = None,
    max_rounds: int | None = None,
) -> dict[str, Any]:
    text = invoke_llm_with_tools(
        profile, user_prompt, repo_root, tools, system_prompt=system_prompt,
        max_rounds=max_rounds,
    )
```

### 2g. `src/legacy_modernizer/services/prioritizer.py`
- Delete `pmap = {p.id: p.priority for p in profile.patterns}`
- Delete `pattern_priority = pmap.get(f.pattern_id, 100)`
- Use a fixed priority of `100` for all intent findings (LLM already ranks by importance via finding order):
  ```python
  # All tasks get priority=100; sort key is finding order, not pattern config
  tasks.append(BacklogTask(..., priority=100, ...))
  ```

### 2h. `src/legacy_modernizer/services/repo_analysis.py`
- Delete `n_yaml = len(prof.patterns)` and the associated log message that references regex counts
- Replace with:
  ```python
  guidance = (stored.analysis_guidance or "").strip()
  prof_msg = f'Loaded profile "{prof.name}" ({prof.language}).'
  if guidance:
      prof_msg += " LLM-driven discovery active (analysis_guidance is set)."
  else:
      prof_msg += " No analysis_guidance set — backlog will remain empty."
  ```

---

## Step 3 — IntentDiscoveryAgent (New File)

**New file:** `src/legacy_modernizer/graphs/agents/intent_discovery_agent.py`

### 3a. System prompt builder
```python
def _build_system_prompt(guidance: str, profile: RepoProfile) -> str:
    m = profile.modernization
    principles = "\n".join(f"- {p}" for p in m.principles if p.strip())
    max_tasks = profile.guardrails.intent_discovery_max_tasks
    return (
        "You are the Intent Discovery agent. Find all files in this repository "
        "matching the operator's modernization goal.\n\n"
        f"Operator goal:\n{guidance}\n\n"
        f"Repository language: {profile.language}\n\n"
        f"Modernization context:\n{principles}\n\n"
        "Use the available tools to explore the codebase. "
        f'When done, respond with a JSON object: {{"findings": [...]}}\n\n'
        "Rules:\n"
        "- Only include files you have actually read or searched and confirmed match the goal\n"
        "- Do not invent file paths; only use paths returned by tools\n"
        "- Each finding must have: file_path, line (best estimate), description, rationale, severity\n"
        f"- Limit to the {max_tasks} most important findings (highest value / highest risk first)\n"
        "- Exclude node_modules, dist, vendor, build, and generated files\n"
        "- Never read files outside the repository root\n"
    )
```

### 3b. Finding validation
```python
import re
from legacy_modernizer.scanner import _finding_id, _snippet_hash

def _validate_finding(root: Path, guidance: str, raw: dict) -> Finding | None:
    file_path = (raw.get("file_path") or "").strip()
    if not file_path:
        logger.warning("intent_discover: rejected — empty file_path")
        return None
    abs_path = (root / file_path).resolve()
    if not abs_path.is_file():
        logger.warning("intent_discover: rejected — does not exist: %s", file_path)
        return None
    if not str(abs_path).startswith(str(root.resolve())):
        logger.warning("intent_discover: rejected — path traversal: %s", file_path)
        return None

    line = max(1, int(raw.get("line") or 1))
    slug = re.sub(r"\W+", "_", guidance[:40].lower()).strip("_")
    pattern_id = f"intent:{slug}"
    snippet = (raw.get("description") or "")[:240]
    sh = _snippet_hash(snippet)
    return Finding(
        id=_finding_id(file_path, line, pattern_id, sh),
        file_path=file_path,
        line=line,
        pattern_id=pattern_id,
        snippet=snippet,
        snippet_hash=sh,
        severity=raw.get("severity", "warning"),
    )
```

### 3c. Main entry point
```python
from legacy_modernizer.graphs.llm_utils import invoke_llm_json_with_tools
from legacy_modernizer.tools.agent_tools import ANALYSIS_TOOL_SCHEMAS

def run_intent_discovery(
    root: Path,
    profile: RepoProfile,
    guidance: str,
    dry_run: bool,
) -> list[Finding]:
    if dry_run and not profile.subagents.run_llm_in_dry_run:
        logger.info("intent_discover: dry_run=True, run_llm_in_dry_run=False — skipping Bedrock")
        return []

    system_prompt = _build_system_prompt(guidance, profile)
    user_prompt = f"Repository root: {root}\n\nFind all files matching the operator goal."

    result = invoke_llm_json_with_tools(
        profile=profile,
        user_prompt=user_prompt,
        repo_root=root,
        tools=ANALYSIS_TOOL_SCHEMAS,
        system_prompt=system_prompt,
        max_rounds=profile.guardrails.intent_discovery_max_tool_calls,
    )

    raw = result.get("findings", [])[:profile.guardrails.intent_discovery_max_tasks]
    validated = [f for f in (_validate_finding(root, guidance, r) for r in raw) if f]
    logger.info("intent_discover: %d/%d findings validated", len(validated), len(raw))
    return validated
```

Note: `invoke_llm_json_with_tools` already handles the full ReAct loop, Bedrock client creation, retries, and secret redaction. Do not build a custom loop. If `max_rounds` is not yet plumbed through `invoke_llm_json_with_tools`, add it as a pass-through parameter.

---

## Step 4 — Discovery Graph Rewrite

**File:** `src/legacy_modernizer/graphs/discovery.py`

### 4a. Remove `_scan_node`
Delete `_scan_node` and its edge. Remove `scan_repo` import.

### 4b. Add `_intent_discover_node`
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

### 4c. Update graph wiring
```python
# Old: START → scan → refine → merge_write → END
# New: START → intent_discover → refine → merge_write → END
graph.add_node("intent_discover", _intent_discover_node)
graph.add_edge(START, "intent_discover")
graph.add_edge("intent_discover", "refine")
```

### 4d. Update `run_discover` signature
Add `analysis_guidance: str = ""` and include it in the initial state dict.

---

## Step 5 — Caller Updates

**`src/legacy_modernizer/services/agent_jobs.py`** — both `run_discover(...)` call sites:
```python
analysis_guidance=stored.analysis_guidance or "",
```

**`src/legacy_modernizer/services/repo_analysis.py`** — single `run_discover(...)` call:
```python
analysis_guidance=stored.analysis_guidance or "",
```

---

## Step 6 — Tests

**New file:** `tests/test_intent_discovery_agent.py`

All tests mock `invoke_llm_json_with_tools` and the filesystem — no real Bedrock calls.

| Test | What it checks |
|---|---|
| `test_no_guidance_skips` | Empty `analysis_guidance` → empty findings, WARNING logged |
| `test_valid_findings_returned` | 2 valid findings from LLM → 2 `Finding` objects |
| `test_invalid_path_rejected` | Non-existent path dropped; WARNING logged |
| `test_path_traversal_rejected` | `../../etc/passwd` dropped; WARNING logged |
| `test_empty_file_path_rejected` | `file_path: ""` dropped |
| `test_findings_capped` | 25 raw → 20 validated (`intent_discovery_max_tasks=20`) |
| `test_tool_call_cap_passed_through` | `intent_discovery_max_tool_calls=5` forwarded as `max_rounds=5` |
| `test_dry_run_skips_bedrock` | `dry_run=True`, `run_llm_in_dry_run=False` → `invoke_llm_json_with_tools` never called |
| `test_dry_run_with_flag_calls_bedrock` | `dry_run=True`, `run_llm_in_dry_run=True` → called normally |
| `test_line_normalised` | `line: -5` → `1` |
| `test_pattern_id_slug` | `guidance: "Refactor React class components!"` → `pattern_id = "intent:refactor_react_class_components"` |
| `test_snippet_truncated` | Description > 240 chars → truncated |
| `test_profile_defaults` | Minimal YAML → `intent_discovery_max_tasks=20`, `intent_discovery_max_tool_calls=30` |

---

## Implementation Order

1. **Step 1** — remove `PatternSpec`, add guardrail fields (smallest, safest change first)
2. **Step 2** — pattern cleanup across all 6 callers
3. **Step 3 + Step 6** — `IntentDiscoveryAgent` and its tests written together
4. **Step 4** — wire graph node after agent is tested
5. **Step 5** — two-line caller changes

---

## Files Changed Summary

| File | Change |
|---|---|
| `src/legacy_modernizer/profile.py` | Delete `PatternSpec`; delete `patterns` field; add 2 guardrail fields |
| `src/legacy_modernizer/scanner.py` | Delete `scan_repo()`; keep `_finding_id`, `_snippet_hash` |
| `src/legacy_modernizer/graphs/subagents/modernization_context.py` | Delete `_pattern_for()`, remove `pattern_id` param, remove spec lookup block |
| `src/legacy_modernizer/services/governance_checklist.py` | Remove per-pattern loop section |
| `src/legacy_modernizer/graphs/agents/governance_agent.py` | Remove `patterns` from `_profile_block()` payload |
| `src/legacy_modernizer/services/prioritizer.py` | Remove `pmap` lookup; use fixed priority `100` |
| `src/legacy_modernizer/services/repo_analysis.py` | Remove `n_yaml`; update log message; add `analysis_guidance` to `run_discover` call |
| `src/legacy_modernizer/graphs/agents/intent_discovery_agent.py` | New file |
| `src/legacy_modernizer/graphs/discovery.py` | Remove `_scan_node`; add `_intent_discover_node`; update signature |
| `src/legacy_modernizer/graphs/llm_utils.py` | Add `max_rounds: int \| None = None` param to `invoke_llm_json_with_tools`; pass through to `invoke_llm_with_tools` |
| `src/legacy_modernizer/services/agent_jobs.py` | 2 call sites: add `analysis_guidance=` |
| `tests/test_intent_discovery_agent.py` | New file |
| `tests/test_discovery.py` | Delete scan-related tests; update graph tests |
| `tests/test_scanner*.py` | Remove or update — `scan_repo` no longer part of pipeline |

# Validation Plan: LLM-Driven Discovery

See feature spec: `requirements.md`
See implementation plan: `plan.md`

---

## Unit Tests

### IntentDiscoveryAgent (`tests/test_intent_discovery_agent.py`)

All tests mock `invoke_llm_json_with_tools` and the filesystem — no real Bedrock calls.

#### Agent logic

| Test | Setup | Expected |
|---|---|---|
| `test_no_guidance_produces_empty` | `analysis_guidance=""` | Returns `[]`; WARNING logged |
| `test_valid_findings_returned` | LLM returns 2 valid findings | 2 `Finding` objects returned |
| `test_findings_capped` | LLM returns 25 findings; `intent_discovery_max_tasks=20` | Output has exactly 20 |
| `test_tool_call_cap_passed_through` | `intent_discovery_max_tool_calls=5` | `invoke_llm_json_with_tools` called with `max_rounds=5` |
| `test_dry_run_skips_bedrock` | `dry_run=True`, `run_llm_in_dry_run=False` | `invoke_llm_json_with_tools` never called; `[]` returned |
| `test_dry_run_with_flag_calls_bedrock` | `dry_run=True`, `run_llm_in_dry_run=True` | `invoke_llm_json_with_tools` called normally |

#### Finding validation

| Test | Input | Expected |
|---|---|---|
| `test_invalid_path_rejected` | `file_path: "src/nonexistent.js"` | Dropped; WARNING logged |
| `test_path_traversal_rejected` | `file_path: "../../etc/passwd"` | Dropped; WARNING logged |
| `test_empty_file_path_rejected` | `file_path: ""` | Dropped |
| `test_line_normalised` | `line: -5` or `line: 0` | Normalised to `1` |
| `test_pattern_id_slug` | `guidance: "Refactor React class components!"` | `pattern_id = "intent:refactor_react_class_components"` |
| `test_snippet_truncated` | `description` > 240 chars | Snippet truncated to 240 |

#### Profile defaults

| Test | Expected |
|---|---|
| `test_profile_defaults` | Minimal YAML with no `guardrails` block → `intent_discovery_max_tasks=20`, `intent_discovery_max_tool_calls=30` |

---

### Pattern Removal (`tests/test_profile.py` or inline)

| Test | Expected |
|---|---|
| `test_profile_no_patterns_field` | `RepoProfile` loaded from YAML with a `patterns:` block does not raise; field is ignored |
| `test_pattern_spec_removed` | `PatternSpec` is not importable from `legacy_modernizer.profile` |
| `test_prioritizer_no_pmap` | `findings_to_tasks()` called with intent findings → all tasks have `priority=100` |
| `test_modernization_context_no_pattern_id` | `build_modernization_context()` called without `pattern_id` → no error; still returns principles/context |

---

## Integration Tests

Run against fixture repo at `tests/fixtures/` using recorded mock responses (no real Bedrock).

| Test | Steps | Expected |
|---|---|---|
| `test_full_discovery_with_intent` | Set `analysis_guidance`; mock LLM to return 2 findings; call `run_discover()` | Backlog JSON has 2 tasks with `pattern_id` starting `"intent:"` |
| `test_empty_guidance_produces_empty_backlog` | `analysis_guidance=""`; call `run_discover()` | Backlog empty; no error |
| `test_no_scan_node_in_graph` | Inspect `run_discover` graph nodes | No node named `"scan"` exists |

---

## Manual Acceptance Tests

### AT-01: Basic intent discovery
1. Set `analysis_guidance` to `"Refactor all React class components to functional components with hooks"` via the dashboard Patterns tab
2. Run **Start first cycle** from the Agent tab
3. **Pass:** Board shows tasks with `pattern_id` starting `intent:`; each `file_path` is a real `.js`/`.jsx` file containing a class component

### AT-02: Empty guidance → empty backlog
1. Clear `analysis_guidance` in the Patterns tab
2. Run **Start first cycle**
3. **Pass:** Backlog empty; log shows "no analysis_guidance — skipping"

### AT-03: Guidance with no matches → empty backlog
1. Set `analysis_guidance` to a goal that matches nothing (e.g., `"Migrate all Fortran modules"` in a JS repo)
2. Run cycle
3. **Pass:** LLM explores, finds nothing, returns `{"findings": []}`; backlog has 0 tasks; no error

### AT-04: Path traversal safety
1. Inject a mock Bedrock response returning `file_path: "../../outside.txt"`
2. Run cycle
3. **Pass:** Finding dropped; backlog has 0 tasks; WARNING in server logs

### AT-05: Tool call cap respected
1. Set `guardrails.intent_discovery_max_tool_calls: 2` in `profile.yaml`
2. Run cycle with guidance that would require many tool calls
3. **Pass:** Cycle completes without crash; log shows agent completed within cap

### AT-06: Dry run does not write backlog
1. Run cycle with the **Dry run** toggle on
2. **Pass:** Backlog unchanged; log shows "dry_run=True, run_llm_in_dry_run=False — skipping Bedrock"

### AT-07: Findings cap respected
1. Set `guardrails.intent_discovery_max_tasks: 3`
2. Run on a repo with many matching files
3. **Pass:** Backlog has at most 3 `intent:` tasks

### AT-08: No regex patterns needed
1. Remove all entries under `patterns:` in `profile.yaml` (or use a profile with no `patterns` key)
2. Set `analysis_guidance` and run cycle
3. **Pass:** Discovery runs and produces findings without any regex patterns defined

---

## Regression Tests

```bash
python -m pytest tests/ -v
```

Key checks:
- `tests/test_discovery.py` — scan-related tests deleted; graph tests updated to expect `intent_discover` node
- `tests/test_backlog*.py` — merge logic unaffected
- `tests/test_scanner*.py` — `scan_repo` tests deleted; `_finding_id`/`_snippet_hash` tests kept if file retained
- No `PatternSpec` import anywhere outside `profile.py` (grep check: `grep -r "PatternSpec" src/`)

---

## Definition of Done

- [ ] All new unit tests pass (`pytest tests/test_intent_discovery_agent.py`)
- [ ] Full test suite passes (`pytest tests/`)
- [ ] `PatternSpec` is not importable from `legacy_modernizer.profile`
- [ ] `grep -r "scan_repo" src/` returns nothing
- [ ] `grep -r "profile\.patterns" src/` returns nothing
- [ ] AT-01 through AT-08 pass manually
- [ ] Empty `analysis_guidance` produces no findings and no error (existing repos unaffected)
- [ ] No new UI fields required
- [ ] `profile.yaml` schema docs updated to note `patterns:` is removed

---

## Production Readiness Checklist

Run these before merging. Every item must pass.

### Dead code / leakage
```bash
grep -r "PatternSpec" src/          # must return nothing
grep -r "scan_repo" src/            # must return nothing
grep -r "profile\.patterns" src/    # must return nothing
grep -r "_scan_node" src/           # must return nothing
grep -r "_pattern_for" src/         # must return nothing
```

### Type safety
```bash
mypy src/legacy_modernizer/graphs/agents/intent_discovery_agent.py
mypy src/legacy_modernizer/graphs/discovery.py
mypy src/legacy_modernizer/graphs/llm_utils.py
```
All three must pass with no errors.

### Security
- `_validate_finding` must reject any `file_path` that resolves outside `root` — covered by `test_path_traversal_rejected`
- Confirm `blocked_path_substrings` from `GuardrailsConfig` is enforced inside `ToolExecutor` (pre-existing; verify it still fires for the new agent's tool calls)
- Confirm no finding `file_path` or `snippet` is written to logs at INFO level (only WARNING on rejection)

### Resilience
- If `invoke_llm_json_with_tools` raises an exception (Bedrock timeout, throttle), the exception must propagate up cleanly — do NOT silently return `[]`. Let the job-level retry logic in `agent_jobs.py` handle it.
- If the LLM returns malformed JSON (no `"findings"` key), `result.get("findings", [])` returns `[]` safely — verify this path is covered by a test.

### Guardrail values — do not change defaults without discussion
| Field | Default | Why |
|---|---|---|
| `intent_discovery_max_tasks` | `20` | Keeps backlog manageable; LLM ranks by importance so top 20 is sufficient |
| `intent_discovery_max_tool_calls` | `30` | Prevents runaway ReAct loops on large repos |

### Backward compatibility
- Existing `profile.yaml` files with a `patterns:` block must load without error (Pydantic silently ignores unknown fields after removal)
- Existing repos with empty `analysis_guidance` must produce an empty backlog with no error — this is AT-02 and `test_no_guidance_produces_empty`
- `run_discover()` signature is additive (`analysis_guidance` defaults to `""`); no existing callers break

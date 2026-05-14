# Validation Plan: Remove Governance Agent

See feature spec: `requirements.md`
See implementation plan: `plan.md`

---

## Unit Tests

### Governance Removal Verification

| Test | Expected |
|---|---|
| `test_governance_agent_not_importable` | `from legacy_modernizer.graphs.agents.governance_agent import run_governance_markdown` raises `ImportError` |
| `test_governance_checklist_not_importable` | `from legacy_modernizer.services.governance_checklist import write_governance_checklist` raises `ImportError` |
| `test_agents_init_no_governance` | `legacy_modernizer.graphs.agents.__all__` does not contain `"run_governance_markdown"` |

### Profile Schema (`tests/test_profile.py` or inline)

| Test | Expected |
|---|---|
| `test_profile_ignores_old_governance_fields` | YAML with `agents.governance_llm_enabled: true` and `agents.governance_doc_path: "x.md"` loads without error; fields silently ignored |
| `test_guardrails_no_governance_fields` | `GuardrailsConfig` has no `min_governance_llm_chars` or `discovery_governance_excerpt_chars` attribute |
| `test_agents_config_no_governance_fields` | `AgentsConfig` has no `governance_llm_enabled` or `governance_doc_path` attribute |

### Agent Jobs (`tests/test_agents.py` / `tests/test_web_server.py`)

| Test | Expected |
|---|---|
| `test_governance_kind_rejected` | POST `/api/dashboard/repos/{id}/agent-jobs` with `kind="governance"` returns 422 (invalid literal) |
| `test_skip_governance_field_ignored` | POST with `skip_governance=true` does not error (Pydantic extra="ignore") OR returns 422 if strict |
| `test_run_cycle_no_governance_step` | `run_cycle` generator yields no thought messages with `agent="Governance"` |
| `test_first_start_no_governance_step` | `first_start` runs discover then worker directly |

### Discovery Agent Refinement (`tests/test_agents.py`)

| Test | Setup | Expected |
|---|---|---|
| `test_refine_no_governance_path_param` | Call `refine_findings_with_llm(profile, findings, repo_root=...)` | No error; no `governance_path` param accepted |
| `test_refine_includes_principles_in_prompt` | Mock LLM; inspect user prompt | Contains `Modernization principles:` with profile principles listed |
| `test_refine_includes_libraries_in_prompt` | Mock LLM; inspect user prompt | Contains `Preferred libraries:` with profile libraries listed |
| `test_refine_still_orders_findings` | Mock LLM returns reordered IDs | Findings returned in LLM-specified order |

### Discovery Graph (`tests/test_intent_discovery_agent.py`)

| Test | Expected |
|---|---|
| `test_discovery_graph_no_governance_path` | Discovery graph runs end-to-end without governance path resolution |

### Registry

| Test | Expected |
|---|---|
| `test_registry_entry_no_governance_output` | `RegistryRepoEntry` model has no `governance_output` field |
| `test_registry_ignores_old_governance_field` | YAML with `governance_output: "old.md"` loads without error |

---

## Integration Tests

Run against fixture repo at `tests/fixtures/` using recorded mock responses (no real Bedrock).

| Test | Steps | Expected |
|---|---|---|
| `test_full_cycle_no_governance` | Set `analysis_guidance`; mock LLM; call `run_cycle()` generator | No governance thought messages; discover + worker run normally |
| `test_first_start_discover_worker_only` | Call `first_start` via the agent jobs generator | Only discover and worker steps execute |
| `test_refinement_uses_profile_principles` | Run discover graph; mock LLM; inspect prompt | Refinement prompt contains profile principles, not a file excerpt |

---

## Manual Acceptance Tests

### AT-01: Start first cycle without governance
1. Select a repo in the dashboard Agent tab
2. Click **Start first cycle**
3. **Pass:** Cycle runs Discover → Worker directly. No "Governance" thought messages in terminal. Backlog populates normally.

### AT-02: Run cycle without governance
1. Click **Run cycle** (re-run)
2. **Pass:** Discover → Worker. No governance step. No errors.

### AT-03: No "Governance only" button
1. Open Agent tab
2. **Pass:** No "Governance only" button visible. No governance output path input field.

### AT-04: Old governance_output_path in registry is ignored
1. Add `governance_output: "data/governance/old.md"` to a repo entry in `data/registry.yaml`
2. Reload dashboard
3. **Pass:** No error; field silently ignored; repo functions normally.

### AT-05: Discovery refinement still prioritises correctly
1. Set `analysis_guidance` to a meaningful goal
2. Run a cycle
3. **Pass:** Backlog tasks are ordered by relevance; principles from profile are reflected in prioritisation.

### AT-06: Old profile YAML with governance fields loads
1. Use a profile with `agents.governance_llm_enabled: true` and `agents.governance_doc_path: "gov.md"`
2. Start a cycle
3. **Pass:** No validation error; agent runs normally ignoring old fields.

### AT-07: Web UI compiles cleanly
1. Run `cd web && npm run build`
2. **Pass:** No TypeScript errors. No references to governance in compiled output.

---

## Regression Checklist

- [ ] All existing discovery tests still pass (intent discovery, refinement)
- [ ] All existing worker tests still pass
- [ ] All existing orchestration tests still pass
- [ ] `make test` passes with no failures
- [ ] `cd web && npm run build` succeeds
- [ ] `cd web && npm run test` passes

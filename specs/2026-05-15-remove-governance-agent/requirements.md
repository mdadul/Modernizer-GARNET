# Feature: Remove Governance Agent

**Date:** 2026-05-15
**Status:** Draft
**Author:** Azizul Hakim

---

## Problem

The Governance agent is a standalone Bedrock-backed step that generates a Markdown "governance checklist" before discovery runs. Its output is fed into the discovery refinement step as an excerpt for prioritisation context. Now that the Discovery agent (IntentDiscoveryAgent) is fully LLM-driven and receives `analysis_guidance` + profile principles directly, the governance step is redundant overhead:

1. It adds latency and LLM cost (one extra `invoke_llm_text` call per cycle).
2. Its useful content (principles, preferred libraries, operator goals) is already available to the discovery and worker agents via the profile object and `analysis_guidance`.
3. Operators rarely customise the governance output — most rely on the auto-generated template.

---

## Goal

Remove the Governance agent entirely while preserving the existing discovery → worker pipeline flow. The discovery refinement step (`refine_findings_with_llm`) should continue to receive profile-level principles and operator context directly (already does via profile), removing its dependency on a governance `.md` file.

---

## Scope

### In scope

- Delete `src/legacy_modernizer/graphs/agents/governance_agent.py`
- Delete `src/legacy_modernizer/services/governance_checklist.py`
- Remove `governance_llm_enabled`, `governance_doc_path` from `AgentsConfig` in `profile.py`
- Remove `min_governance_llm_chars`, `discovery_governance_excerpt_chars` from `GuardrailsConfig`
- Remove `governance_output` field from `RegistryRepoEntry` in `registry/models.py`
- Remove `governance_output_path()` from `registry/paths.py`
- Remove `"governance"` job kind from `AgentJobStartBody` schema
- Remove `skip_governance` field from `AgentJobStartBody`
- Remove governance job handling from `agent_jobs.py` (`kind="governance"` branch and pre-step in `run_cycle`)
- Remove governance references from `orchestration.py`
- Remove `_governance_excerpt()` from `discovery_agent.py` — inline profile principles directly into the refinement prompt instead
- Remove `governance_path` parameter from `refine_findings_with_llm()`
- Remove governance path resolution from `discovery.py` graph
- Remove `run_governance_markdown` from `graphs/agents/__init__.py`
- Remove governance UI elements from `web/src/features/agent/AgentTab.tsx`
- Remove `'governance'` from `AgentKind` type in `web/src/features/agent/useAgentJobStream.ts`
- Remove governance color/mapping from `web/src/features/terminal/TerminalSheet.tsx`
- Remove governance badge from `web/src/features/overview/OverviewTab.tsx`
- Remove `governance_output_path` from `web/src/api/schemas.ts`
- Update/remove governance-specific tests
- Remove governance preflight check from `agent_preflight.py`

### Out of scope

- Changing the discovery or worker pipeline structure
- Modifying the IntentDiscoveryAgent logic
- Removing profile `modernization.principles` (still used by all agents)
- Changing the `analysis_guidance` mechanism
- Removing the `pattern_doc_max_chars_per_file` guardrail (still used by other agents)

---

## Architecture

### Current flow

```
run_cycle / first_start:
  1. Governance (write_governance_checklist → .md file)  ← REMOVE
  2. Discover (LangGraph: intent_discover → refine → merge_write)
     └─ refine reads governance.md as excerpt  ← MODIFY
  3. Worker (LangGraph: pick → planner → ... → pr → validate → finalize)
```

### New flow

```
run_cycle / first_start:
  1. Discover (LangGraph: intent_discover → refine → merge_write)
     └─ refine uses profile principles + analysis_guidance directly
  2. Worker (LangGraph: pick → planner → ... → pr → validate → finalize)
```

The `refine_findings_with_llm` step already receives the full `profile` object. It will construct its governance-equivalent context from `profile.modernization.principles`, `profile.modernization.libraries_preferred`, and the `analysis_guidance` (already passed via the graph state). No information is lost.

---

## Migration

### Profile YAML

Existing profiles with `agents.governance_llm_enabled` or `agents.governance_doc_path` will have those fields silently ignored by Pydantic once removed (Pydantic v2 `model_config` already uses `extra="ignore"` in this codebase).

### Registry YAML

Existing `governance_output` fields in `data/registry.yaml` will be silently ignored.

### Governance `.md` files on disk

Existing files under `data/governance/` are left on disk (not auto-deleted). They become inert artifacts.

### Dashboard UI

The "Governance only" button and the `governance_output_path` input are removed. The "Start first cycle" button runs Discover → Worker directly.

---

## Risk Assessment

| Risk | Mitigation |
|------|-----------|
| Discovery refinement loses governance context | Profile principles + analysis_guidance are inlined into the refinement prompt — no information loss |
| Operators relying on governance `.md` for audit | Low usage; operators can still write their own docs. Consider logging a deprecation warning for 1 release if needed. |
| Breaking existing `run_cycle` calls with `skip_governance` param | `AgentJobStartBody` drops the field; Pydantic ignores unknown fields from older clients |
| Tests fail | Governance-specific tests are removed; remaining tests updated to drop governance args |

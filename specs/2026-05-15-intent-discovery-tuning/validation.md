# Intent Discovery Tuning — Validation

**Ref:** `requirements.md` (2026-05-15), `plan.md` (2026-05-15)

---

## Unit Tests

| Test name | Setup | Expected |
|---|---|---|
| `test_negatives_block_in_refine_prompt` | Profile with `negative_examples=["vendor stubs", "legacy shims"]`; stub `invoke_llm_json` to capture the `user` arg | Captured user string contains `DO NOT FLAG` and both example strings |
| `test_empty_negatives_renders_none_placeholder` | Profile with `negative_examples=[]`; stub `invoke_llm_json` | Captured user string contains `DO NOT FLAG` with `(none)` (section present, no blank lines) |
| `test_negatives_redacted_before_injection` | `negative_examples=["skip files with SECRET_KEY=abc123"]`; stub `invoke_llm_json` and `redact_secrets_in_text` | `redact_secrets_in_text` called for each entry; `abc123` absent from captured prompt |
| `test_modernization_config_roundtrip_with_negatives` | `ModernizationConfig.model_validate({"negative_examples": ["a", "b"]})` | `.negative_examples == ["a", "b"]` |
| `test_modernization_config_default_negatives` | `ModernizationConfig()` | `.negative_examples == []` |
| `test_intent_discovery_system_prompt_contains_negatives` | Profile with `negative_examples=["legacy-compat.php"]`; call `_build_system_prompt(guidance, profile)` | Return value contains `DO NOT FLAG` and `legacy-compat.php` |
| `test_intent_discovery_system_prompt_empty_negatives` | Profile with `negative_examples=[]` | Return value contains `DO NOT FLAG` section with `(none)` |

**All tests must pass with `pytest tests/ -v` without live AWS credentials (Bedrock calls stubbed).**

---

## Integration Tests

| Test name | Description |
|---|---|
| `test_refine_pipeline_with_negatives_dry_run` | Call `refine_findings_with_llm` with `dry_run=True` and a profile that has `run_llm_in_dry_run=False`; function returns findings unchanged regardless of `negative_examples` |
| `test_profile_load_with_negative_examples` | Write a temp YAML file with `modernization.negative_examples: [...]`; `RepoProfile.load()` deserialises correctly |
| `test_profile_load_without_negative_examples` | Load an existing profile YAML that has no `negative_examples` key; `.modernization.negative_examples` defaults to `[]` |

---

## Manual Acceptance Tests

### AT-01 — Negative examples appear in discovery LLM call

1. Configure a test profile YAML with:
   ```yaml
   modernization:
     negative_examples:
       - "vendor/ directory — auto-generated stubs"
   agents:
     discovery_llm_enabled: true
   ```
2. Enable LangSmith tracing (`LANGSMITH_TRACING=true`).
3. Run a discovery job via `POST /api/repos/{repo_id}/discover`.
4. Open the LangSmith trace for the discovery refinement call.
5. **Expected:** The user message contains a `DO NOT FLAG` section listing the example string.

### AT-02 — Intent discovery respects negative examples

1. Use the same profile with `negative_examples` set.
2. Point the repo at a codebase that contains matching files.
3. Trigger intent discovery.
4. **Expected:** The final backlog does not contain tasks whose `file_path` matches any
   negative example, or if present they appear with low priority.

### AT-03 — Empty list is backward-compatible

1. Load any existing profile YAML (no `negative_examples` key).
2. Run a full discovery cycle.
3. **Expected:** No error; behaviour identical to before this feature.

### AT-04 — Secret strings in negative examples are redacted

1. Set `negative_examples: ["ignore files with token=s3cr3t"]` in profile.
2. Run discovery with LangSmith tracing enabled.
3. **Expected:** `s3cr3t` is absent from the logged LLM payload; a redaction placeholder
   appears instead.

---

## Definition of Done

- [ ] `negative_examples` field added to `ModernizationConfig` with default `[]`
- [ ] `refine_findings_with_llm` injects `DO NOT FLAG` section in user prompt
- [ ] `_build_system_prompt` in `intent_discovery_agent.py` injects `DO NOT FLAG` section
- [ ] Injection skips when list is empty (renders `(none)`, no blank heading)
- [ ] Negative example strings pass through `redact_secrets_in_text` before injection
- [ ] All 7 unit tests pass (`pytest tests/ -v`)
- [ ] All 3 integration tests pass
- [ ] AT-01 through AT-04 signed off manually
- [ ] `example-php.yaml` updated with commented examples
- [ ] `ruff check src tests` passes with no new violations
- [ ] `docs/` unchanged (no doc-only changes required for this feature)

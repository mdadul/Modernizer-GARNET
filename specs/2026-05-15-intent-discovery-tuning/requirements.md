# Intent Discovery Tuning

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

The discovery refinement LLM (`refine_findings_with_llm` in `discovery_agent.py`) currently
has no way to express "things that look like a hit but are not worth fixing." Operators know
their codebases — a pattern may fire on vendor-generated files, test fixtures, or deliberately
kept legacy shims. Without a signal for these cases the LLM ranks them on generic heuristics
alone, cluttering the backlog with low-value noise and forcing manual triage after every run.

The `IntentDiscoveryAgent` (`intent_discovery_agent.py`) faces the same gap: the system
prompt drives what the LLM looks *for* but says nothing about what it should *ignore*.

---

## Goal

Allow profile authors to supply a list of plain-English negative examples ("do not flag X")
inside `ModernizationConfig`. Inject these examples into both LLM refinement prompts so the
models skip or down-rank findings that match the described patterns.

---

## Scope

### In scope

- Add `negative_examples: list[str]` to `ModernizationConfig` in `profile.py`.
- Inject a `## DO NOT FLAG` section into the user prompt built inside
  `refine_findings_with_llm()` in `graphs/agents/discovery_agent.py`.
- Inject the same examples into the system prompt built by `_build_system_prompt()` in
  `graphs/agents/intent_discovery_agent.py`.
- Expose the field in `data/profiles/example-php.yaml` with commented examples.
- Add unit tests covering prompt injection and profile parsing.

### Out of scope

- Regex-level pre-filtering before findings reach the LLM (a separate "blocklist patterns"
  feature).
- Negative examples per `PatternSpec` (per-pattern overrides).
- UI for managing negative examples at runtime (config-file approach only in this spec).
- Automatic learning / feedback loops.

---

## Architecture Overview

### Data model change

`ModernizationConfig` gains one new field:

```python
negative_examples: list[str] = Field(
    default_factory=list,
    description=(
        "Plain-English descriptions of things the discovery LLM should NOT flag. "
        "Example: 'vendor/generated PHP stubs', 'intentional mysql_ shims in legacy-compat.php'."
    ),
)
```

Because `ModernizationConfig` is a Pydantic `BaseModel` with defaults, profiles that omit
the field continue to load and behave identically (no migration required).

### Prompt injection — `refine_findings_with_llm`

After the existing `principles_block` and `libraries_block` are assembled, a new
`negatives_block` is built:

```python
negatives_block = (
    "\n".join(f"- {ex}" for ex in profile.modernization.negative_examples)
    or "(none)"
)
```

This block is inserted into the `user` prompt string under the heading
`## DO NOT FLAG (operator exclusions)`. It must appear *before* the `Findings` JSON array
so the model reads constraints before scoring candidates.

### Prompt injection — `_build_system_prompt` (IntentDiscoveryAgent)

The existing system prompt template gains a new section after
`## Modernization principles`:

```
## DO NOT FLAG (operator exclusions)
{negatives_block}
```

When `negative_examples` is empty the section renders as `(none)` to avoid dead whitespace.

### Guardrail

`negative_examples` strings are passed through `redact_secrets_in_text()` before injection,
consistent with how operator docs are handled in `discovery_agent.py`.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/profile.py` | Add `negative_examples: list[str]` to `ModernizationConfig` |
| `src/legacy_modernizer/graphs/agents/discovery_agent.py` | Build `negatives_block`; inject into user prompt |
| `src/legacy_modernizer/graphs/agents/intent_discovery_agent.py` | Inject negatives block into `_build_system_prompt` |
| `data/profiles/example-php.yaml` | Add commented `negative_examples` field with examples |
| `tests/test_discovery_agent.py` | New / updated unit tests |
| `tests/test_intent_discovery_agent.py` | New / updated unit tests |

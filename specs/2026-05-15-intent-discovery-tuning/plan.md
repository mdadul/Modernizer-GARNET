# Intent Discovery Tuning — Implementation Plan

**Ref:** `requirements.md` (2026-05-15)

---

## Step Groups

### Step 1 — Extend `ModernizationConfig` in `profile.py`

**File:** `src/legacy_modernizer/profile.py`

Add one field to `ModernizationConfig` (after `style_guide_globs`):

```python
negative_examples: list[str] = Field(
    default_factory=list,
    description=(
        "Plain-English descriptions of things the discovery LLM should NOT flag. "
        "Example: 'vendor/generated PHP stubs', "
        "'intentional mysql_ shims in legacy-compat.php'."
    ),
)
```

No default changes; existing profiles deserialise unchanged.

---

### Step 2 — Inject negatives into `refine_findings_with_llm`

**File:** `src/legacy_modernizer/graphs/agents/discovery_agent.py`

In `refine_findings_with_llm`, after the existing `libraries_block` assignment add:

```python
negatives_block = (
    "\n".join(
        f"- {redact_secrets_in_text(ex)}"
        for ex in profile.modernization.negative_examples
    )
    or "(none)"
)
```

Then extend the `user` f-string — insert after the `Preferred libraries:` block and before
`Repo operator / agent markdown`:

```python
user = f"""max_keep: {max_keep if max_keep is not None else len(findings)}
...
Preferred libraries:
{libraries_block}

DO NOT FLAG (operator exclusions):
{negatives_block}

Repo operator / agent markdown (may be empty):
...
"""
```

No changes to `DISCOVERY_SYSTEM` — the constraint is per-repo data, not a universal rule.

---

### Step 3 — Inject negatives into `_build_system_prompt`

**File:** `src/legacy_modernizer/graphs/agents/intent_discovery_agent.py`

In `_build_system_prompt`, after the `principles` block is assembled add:

```python
negatives = profile.modernization.negative_examples
negatives_block = (
    "\n".join(f"- {ex}" for ex in negatives if ex.strip())
    or "(none)"
)
```

Append to the returned prompt string (after `## Modernization principles`):

```python
return f"""...
## Modernization principles
{principles}

## DO NOT FLAG (operator exclusions)
The following are explicitly excluded — do not create findings for them:
{negatives_block}

## Your task
...
"""
```

---

### Step 4 — Update example profile

**File:** `data/profiles/example-php.yaml`

Under the `modernization:` key add a commented-out block:

```yaml
modernization:
  # ... existing fields ...
  # negative_examples:
  #   - "vendor/ directory — auto-generated stubs, never flag these"
  #   - "legacy-compat.php — intentional mysql_ shims kept for BC layer"
  #   - "migrations/ — SQL files with deliberately old-style PHP wrappers"
```

---

### Step 5 — Tests

**Files:** `tests/test_discovery_agent.py`, `tests/test_intent_discovery_agent.py`

Add tests (see `validation.md` for table). Key cases:

- Profile with `negative_examples` produces a prompt containing the `DO NOT FLAG` section.
- Profile without `negative_examples` produces `(none)` placeholder (no empty heading).
- Strings in `negative_examples` are redacted before injection.
- `ModernizationConfig` round-trips through `model_validate` with the new field.

---

## Implementation Order

1. `profile.py` — model change (no behaviour change, safe first)
2. `discovery_agent.py` — prompt injection
3. `intent_discovery_agent.py` — system-prompt injection
4. `example-php.yaml` — documentation
5. Tests

---

## Files Changed

| File | Nature of change |
|---|---|
| `src/legacy_modernizer/profile.py` | Add field to `ModernizationConfig` |
| `src/legacy_modernizer/graphs/agents/discovery_agent.py` | Build + inject `negatives_block` in user prompt |
| `src/legacy_modernizer/graphs/agents/intent_discovery_agent.py` | Inject negatives section in `_build_system_prompt` |
| `data/profiles/example-php.yaml` | Add commented `negative_examples` examples |
| `tests/test_discovery_agent.py` | New test cases for negatives injection |
| `tests/test_intent_discovery_agent.py` | New test cases for system-prompt injection |

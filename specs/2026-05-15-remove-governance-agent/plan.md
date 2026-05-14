# Implementation Plan: Remove Governance Agent

See feature spec: `requirements.md`

---

## Step 1 — Delete Governance Agent Module

**File:** `src/legacy_modernizer/graphs/agents/governance_agent.py`

- Delete the entire file.

**File:** `src/legacy_modernizer/graphs/agents/__init__.py`

- Remove `run_governance_markdown` from imports and `__all__`:
  ```python
  # Before:
  from legacy_modernizer.graphs.agents.discovery_agent import refine_findings_with_llm
  from legacy_modernizer.graphs.agents.governance_agent import run_governance_markdown
  __all__ = ["refine_findings_with_llm", "run_governance_markdown"]

  # After:
  from legacy_modernizer.graphs.agents.discovery_agent import refine_findings_with_llm
  __all__ = ["refine_findings_with_llm"]
  ```

---

## Step 2 — Delete Governance Checklist Service

**File:** `src/legacy_modernizer/services/governance_checklist.py`

- Delete the entire file.

---

## Step 3 — Profile: Remove Governance Config Fields

**File:** `src/legacy_modernizer/profile.py`

### 3a. `AgentsConfig`
- Remove `governance_llm_enabled: bool = True` and its docstring
- Remove `governance_doc_path: str = ""` and its docstring
- Keep `discovery_llm_enabled` — still used

### 3b. `GuardrailsConfig`
- Remove `min_governance_llm_chars: int = 120` and its docstring
- Remove `discovery_governance_excerpt_chars: int = 7000`
- Keep all other guardrail fields

---

## Step 4 — Registry: Remove Governance Output

**File:** `src/legacy_modernizer/registry/models.py`

- Remove `governance_output` field from `RegistryRepoEntry`
- Remove `resolved_governance_path()` method from the paths resolver class

**File:** `src/legacy_modernizer/registry/paths.py`

- Remove `governance_output_path()` function

**File:** `src/legacy_modernizer/registry/__init__.py`

- Remove `governance_output_path` from re-exports (if present)

---

## Step 5 — Agent Jobs: Remove Governance Handling

**File:** `src/legacy_modernizer/services/agent_jobs.py`

### 5a. Remove import
```python
# DELETE:
from legacy_modernizer.services.governance_checklist import write_governance_checklist
```

### 5b. Remove standalone governance job (kind="governance")
Delete the entire `if kind == "governance":` branch (lines ~205–234) that:
- Resolves `stored.governance_output_path`
- Calls `write_governance_checklist()`
- Yields thought/result messages

### 5c. Remove governance pre-step in `run_cycle`/`first_start`
Delete the block (lines ~283–304):
```python
if not body.skip_governance and (stored.governance_output_path or "").strip():
    ...
    write_governance_checklist(...)
    ...
```

### 5d. Remove `governance_llm_enabled` from region-check logic
```python
# Before:
llm = prof.agents.discovery_llm_enabled or prof.agents.governance_llm_enabled

# After:
llm = prof.agents.discovery_llm_enabled
```

---

## Step 6 — Schema: Remove Governance Kind & skip_governance

**File:** `src/legacy_modernizer/schemas/agent.py`

- Remove `"governance"` from the `kind` Literal type
- Remove `skip_governance` field entirely
- Update `kind` description if needed

```python
# After:
class AgentJobStartBody(BaseModel):
    kind: Literal[
        "first_start",
        "run_cycle",
        "discover",
        "worker",
        "pr_review",
    ] = "first_start"
    dry_run: bool = False
    skip_discover: bool = Field(
        default=False,
        description="If true with run_cycle, only run worker.",
    )
    pr_number: int | None = Field(
        default=None,
        ge=1,
        description="For pr_review: explicit PR number; if unset, latest backlog pr_url is used.",
    )
```

---

## Step 7 — Discovery Agent: Replace Governance Excerpt with Inline Principles

**File:** `src/legacy_modernizer/graphs/agents/discovery_agent.py`

### 7a. Remove `_governance_excerpt()` function
Delete the entire function (lines ~48–55).

### 7b. Update `refine_findings_with_llm()` signature
```python
# Before:
def refine_findings_with_llm(
    profile: RepoProfile,
    findings: list[Finding],
    *,
    governance_path: Path | None,
    repo_root: Path | None = None,
    max_new_tasks: Any = None,
    dry_run: bool = False,
) -> list[Finding]:

# After:
def refine_findings_with_llm(
    profile: RepoProfile,
    findings: list[Finding],
    *,
    repo_root: Path | None = None,
    max_new_tasks: Any = None,
    dry_run: bool = False,
) -> list[Finding]:
```

### 7c. Replace governance excerpt in prompt with inline principles
```python
# Before:
gov_excerpt = _governance_excerpt(
    governance_path, limit=profile.guardrails.discovery_governance_excerpt_chars
)
...
user = f"""...
Governance excerpt:
{gov_excerpt}
...
"""

# After:
principles_block = "\n".join(f"- {p}" for p in profile.modernization.principles)
libraries_block = "\n".join(f"- {lib}" for lib in profile.modernization.libraries_preferred) or "(none)"
...
user = f"""...
Modernization principles:
{principles_block}

Preferred libraries:
{libraries_block}
...
"""
```

This preserves the same guidance that the governance document provided (principles come from the profile, which is what the governance agent used to generate its doc).

---

## Step 8 — Discovery Graph: Remove Governance Path Plumbing

**File:** `src/legacy_modernizer/graphs/discovery.py`

- Remove the `gov_raw = profile.agents.governance_doc_path.strip()` block
- Remove `governance_path=gov_file` argument from `refine_findings_with_llm()` call

```python
# Before:
gov_raw = profile.agents.governance_doc_path.strip()
gov_file = Path(gov_raw) if gov_raw else None
...
refine_findings_with_llm(..., governance_path=gov_file, ...)

# After:
refine_findings_with_llm(..., ...)
```

---

## Step 9 — Orchestration: Remove Governance References

**File:** `src/legacy_modernizer/services/orchestration.py`

- Remove `"governance"` from the exemption tuple in the worker quota check:
  ```python
  # Before:
  if uses_worker and body.kind not in ("discover", "governance", "pr_review"):
  # After:
  if uses_worker and body.kind not in ("discover", "pr_review"):
  ```
- Remove `skip_governance=False` from all autonomous job bodies (3 occurrences)

---

## Step 10 — Agent Preflight: Remove Governance Check

**File:** `src/legacy_modernizer/services/agent_preflight.py`

- Remove any check that references `governance_llm_enabled` needing Bedrock

---

## Step 11 — Web UI: Remove Governance Elements

### 11a. `web/src/features/agent/AgentTab.tsx`
- Remove `governance_output_path` input field and its state (`governanceOut`, `setGovernanceOut`)
- Remove "Governance only" button (`onClick={() => void runKind('governance', false)}`)
- Update "Start first cycle" description: remove "Governance →" from the text
- Remove `governance_output_path` from the settings save payload

### 11b. `web/src/features/agent/useAgentJobStream.ts`
- Remove `'governance'` from `AgentKind` type
- Remove `skip_governance: false` from the request body

### 11c. `web/src/features/terminal/TerminalSheet.tsx`
- Remove `Governance: 'text-pink-400'` from color map
- Remove `governance: 'governance'` from agent mapping

### 11d. `web/src/features/overview/OverviewTab.tsx`
- Remove the `{selected.governance_output_path && (...)}` badge block

### 11e. `web/src/api/schemas.ts`
- Remove `governance_output_path` from the Zod schema

---

## Step 12 — Tests: Update/Remove

### 12a. Delete governance-specific tests
- `tests/test_agents.py`: Remove `test_governance_uses_template_when_forced`, `test_governance_llm_path`, `test_governance_short_llm_falls_back_to_template`

### 12b. Update tests referencing governance
- `tests/test_agents.py`: Update file docstring; remove governance import; keep discovery tests
- `tests/test_repo_agent_context.py`: Remove `test_governance_prompt_receives_operator_block`; update `refine_findings_with_llm` test call to drop `governance_path=None`

### 12c. Other test files
- `tests/test_web_server.py`: Remove any governance API route tests if present
- `tests/test_orchestration.py`: Update if governance references exist

---

## Step 13 — Documentation

**File:** `README.md`
- Update pipeline description from `Governance → Discover → Worker → Pull Request` to `Discover → Worker → Pull Request`

**File:** `docs/platform-overview.md`
- Remove governance agent API/behavior section

---

## Execution Order

Steps 1–2 can be done in parallel (delete modules).
Step 3–4 remove config/schema fields.
Steps 5–9 update service/graph logic (depend on 3–4).
Step 10 is independent.
Step 11 is independent (frontend).
Step 12 depends on all backend changes.
Step 13 is last.

---

## Safety Checklist

- [ ] `refine_findings_with_llm` still receives equivalent context (principles + libraries from profile)
- [ ] `run_cycle` / `first_start` still runs discover → worker without error
- [ ] No remaining import of `governance_agent` or `governance_checklist` anywhere
- [ ] Pydantic silently ignores old `governance_*` fields in YAML
- [ ] All tests pass after changes
- [ ] Web UI compiles without TypeScript errors

# Validation Plan: Pattern Doc Templates

**Ref:** `requirements.md` and `plan.md` (same directory)

---

## Unit Tests

Pattern doc templates are Markdown documentation files with no runtime behaviour. The unit tests focus on structural and schema correctness of any YAML snippets embedded in the templates.

| Test ID | File | Description | Pass Condition |
|---|---|---|---|
| `test_template_yaml_snippets_are_valid` | `tests/test_pattern_templates.py` (new) | Parse each embedded YAML code block (fenced with ` ```yaml `) from all four template files; validate each block that contains `patterns:` or `validation_steps:` entries against `PatternSpec` / `ValidationStep` via Pydantic | No `ValidationError`; all YAML parses without error |
| `test_all_templates_exist` | `tests/test_pattern_templates.py` (new) | Assert that all four template files and the README exist under `docs/pattern-templates/` | `Path.exists()` returns True for each file |
| `test_templates_have_required_sections` | `tests/test_pattern_templates.py` (new) | Read each `.md` file; assert it contains the headings: `## Suggested`, `## When to Use`, `## Caveats` | All required headings found via string search |
| `test_readme_lists_all_templates` | `tests/test_pattern_templates.py` (new) | Read `docs/pattern-templates/README`; assert all four template filenames appear in the file | All four filenames present |

---

## Integration Tests

Pattern doc templates have no runtime integration. Integration validation is performed by applying the template text in a real discovery run.

### Dependency upgrade template produces useful findings

1. Set up a Python test repo with a `pyproject.toml` pinning `requests==2.20.0` (old version)
2. Use the Python dependency upgrade `analysis_guidance` from `dependency-upgrade.md` verbatim
3. Run discovery via `POST /api/dashboard/repos/{id}/discover`
4. Poll until complete
5. Assert: at least one finding mentioning `requests` and version upgrade appears in the backlog

### SQL safety template produces useful findings

1. Set up a Python test repo with a file containing `cursor.execute(f"SELECT * FROM users WHERE id={user_id}")`
2. Use the Python SQL safety `analysis_guidance` from `sql-safety.md` verbatim
3. Run discovery
4. Assert: at least one finding referencing the flagged file path appears

---

## Manual Acceptance Tests

1. **Template coherence review:** Read each template end-to-end. Confirm:
   - The "Suggested `analysis_guidance`" block is copy-pasteable without editing (no `<placeholder>` syntax)
   - The "Example Profile YAML Snippet" is a valid partial profile (YAML parses; pattern ids are valid)
   - Language-specific notes in "Caveats" match the template's target language

2. **Developer guide link works:** Read `docs/DEVELOPER_GUIDE.md`, locate the "Analysis Guidance Templates" reference, and confirm it points to `docs/pattern-templates/` and the directory exists.

3. **README is self-contained:** Open `docs/pattern-templates/README` in isolation. Confirm a new operator can understand what each template is for and how to use it without reading any other documentation.

4. **YAML snippet round-trip:** Copy the `patterns:` YAML block from `sql-safety.md`. Wrap it in a minimal profile:
   ```yaml
   name: test
   language: python
   patterns:
     # paste here
   ```
   Run `python -c "from legacy_modernizer.profile import RepoProfile; RepoProfile.load('test.yaml')"`. Must exit 0.

---

## Regression Checks

- `make test-python` must exit 0 (new `tests/test_pattern_templates.py` must pass)
- `make lint-python` must exit 0 (no Python changes; test file itself must pass ruff)
- `docs/DEVELOPER_GUIDE.md` must parse as valid Markdown (no broken fenced code blocks introduced by the edit)

---

## Definition of Done Checklist

- [ ] All four template files committed under `docs/pattern-templates/`
- [ ] `docs/pattern-templates/README` committed
- [ ] Each template contains: Purpose, When to Use, Suggested `analysis_guidance` (at least one language variant), Scope Guidance, Example Profile YAML Snippet, Definition of Done for the Agent, Caveats
- [ ] All YAML snippets in templates validate against Pydantic schemas
- [ ] `docs/DEVELOPER_GUIDE.md` updated with reference to templates directory
- [ ] `tests/test_pattern_templates.py` written and passing
- [ ] `make verify` exits 0

---

## Production Readiness Checklist

- [ ] Templates reviewed by at least one operator who has run GARNET discovery against a real repo — confirm `analysis_guidance` text produces focused, actionable findings
- [ ] Template language is tool-agnostic enough to work with both the regex scanner (`patterns:`) path and the IntentDiscoveryAgent (`analysis_guidance`) path
- [ ] No template references internal file paths, internal hostnames, or credentials
- [ ] Templates explicitly warn operators about high-blast-radius scenarios (e.g., dependency upgrades touching many files) and recommend `draft_pr` mode

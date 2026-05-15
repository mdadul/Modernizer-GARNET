# Validation Plan: Language-Agnostic Scanner

**Ref:** `requirements.md` and `plan.md` (same directory)

---

## Unit Tests

| Test ID | File | Description | Pass Condition |
|---|---|---|---|
| `test_default_patterns_returns_empty` | `tests/test_scanner.py` | Call `default_patterns("php")`, `default_patterns("python")`, `default_patterns("java")`, `default_patterns("")` | All return `[]` |
| `test_scan_node_no_patterns_returns_empty` | `tests/test_discovery_graph.py` | Build a minimal state dict with `profile.patterns = []`; invoke `_scan_node` directly | Returns `{..., "findings": []}` without calling `scan_repo` |
| `test_scan_repo_uses_profile_patterns` | `tests/test_scanner.py` | Call `scan_repo(tmp_path, [PatternSpec(...)])` with one custom pattern against a temp file | Returns the expected `Finding`; no implicit extra patterns added |
| `test_preset_yaml_parses_as_repo_profile_patterns` | `tests/test_presets.py` (new) | Load each of `presets/python.yaml`, `presets/javascript.yaml`, `presets/java.yaml` with `yaml.safe_load`; validate each entry against `PatternSpec.model_validate` | No validation errors; `id`, `regex`, `severity` fields present |
| `test_example_php_yaml_includes_all_patterns` | `tests/test_presets.py` (new) | Load `data/profiles/example-php.yaml` as a `RepoProfile`; assert `len(profile.patterns) >= 5` | Profile valid; all five PHP patterns present |
| `test_no_builtin_patterns_symbol` | `tests/test_scanner.py` | `import legacy_modernizer.scanner as s; assert not hasattr(s, "_BUILTIN_PATTERNS")` | Attribute removed |

---

## Integration Tests

### Scan with empty profile patterns

1. Start the backend with `make dev`
2. Add a test repo via `POST /api/dashboard/repos` with a profile that has no `patterns:` key
3. Trigger discovery via `POST /api/dashboard/repos/{id}/discover`
4. Poll job until complete
5. Assert: response `findings_count == 0`; no PHP-pattern findings appear in backlog

### Scan with explicit preset patterns

1. Copy `data/profiles/presets/python.yaml` patterns into a test profile
2. Add a Python repo whose source contains a bare `except:` clause
3. Run discovery
4. Assert: at least one finding with `pattern_id == "bare_except"` appears in the backlog

### PHP repo still works

1. Use `data/profiles/example-php.yaml` verbatim as the profile
2. Add a PHP repo containing `mysql_connect(` and `global $conn`
3. Run discovery
4. Assert: findings include both `legacy_mysql_api` and `global_variable`

---

## Manual Acceptance Tests

1. **No-patterns profile produces informational log:** In server logs, confirm `_scan_node: no patterns defined in profile — skipping deterministic scan` appears when a profile has `patterns: []`.

2. **Preset YAML is self-contained:** Open `data/profiles/presets/javascript.yaml` in a text editor. Confirm it contains only a `patterns:` key and no other top-level profile keys; it is clearly a partial snippet, not a full profile.

3. **Documentation coherence:** Read `docs/DEVELOPER_GUIDE.md`; confirm the "Language Presets" section references the correct file paths and explains copy-paste workflow.

4. **Old PHP profile still loads:** `python -c "from legacy_modernizer.profile import RepoProfile; RepoProfile.load('data/profiles/example-php.yaml')"` exits with code 0.

---

## Regression Checks

- All existing `tests/test_scanner.py` tests that do NOT rely on `_BUILTIN_PATTERNS` must continue to pass.
- `make test-python` must exit 0.
- `make lint-python` must exit 0 (ruff rules E/F/I/UP, line length 100, target py311).
- The discovery graph integration test in `tests/test_discovery_graph.py` must pass with an empty `patterns` list (no `KeyError` or `AttributeError`).

---

## Definition of Done Checklist

- [ ] `_BUILTIN_PATTERNS` removed from `scanner.py`; `default_patterns()` returns `[]`
- [ ] `discovery.py` `_scan_node` does not call `default_patterns()`
- [ ] `data/profiles/presets/python.yaml`, `javascript.yaml`, `java.yaml` committed
- [ ] `data/profiles/example-php.yaml` has at least 5 PHP patterns
- [ ] All unit tests in table above pass
- [ ] Integration scan with empty profile returns `findings_count == 0`
- [ ] `make verify` exits 0

---

## Production Readiness Checklist

- [ ] No existing production profiles silently lose patterns (audit: grep all deployed `profile.yaml` files for `patterns:` key; if missing, operators are warned via release notes)
- [ ] Release notes document the breaking change: "Built-in PHP/Python patterns removed from `scanner.py`. Copy patterns from `data/profiles/presets/` into your profile YAML."
- [ ] `default_patterns()` deprecation comment present in `scanner.py` to guide removal in a future version

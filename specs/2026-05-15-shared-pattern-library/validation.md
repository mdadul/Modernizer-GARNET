# Shared Pattern Library — Validation

**Reference:** `specs/2026-05-15-shared-pattern-library/requirements.md`
**Plan:** `specs/2026-05-15-shared-pattern-library/plan.md`

---

## Unit Tests

| ID | Test | File | Assertion |
|---|---|---|---|
| UT-01 | `test_load_patterns_from_dir` | `tests/test_shared_pattern_library.py` | Temp dir with two YAML files; `PatternLibrary.load_patterns()` returns all specs from both files |
| UT-02 | `test_local_pattern_overrides_library` | `tests/test_shared_pattern_library.py` | Library defines `id="p1"` with `regex="A"`; local defines `id="p1"` with `regex="B"`; `effective_patterns()` returns the local version (`regex="B"`) |
| UT-03 | `test_additive_merge_no_collision` | `tests/test_shared_pattern_library.py` | Library has `["p1", "p2"]`; local has `["p3"]`; `effective_patterns()` returns all three |
| UT-04 | `test_effective_patterns_no_library_path` | `tests/test_shared_pattern_library.py` | `pattern_library_path=""` → `effective_patterns()` returns same list as `profile.patterns` without loading any files |
| UT-05 | `test_effective_patterns_missing_directory` | `tests/test_shared_pattern_library.py` | Non-existent `pattern_library_path` logs a warning and returns local patterns; no exception raised |
| UT-06 | `test_malformed_yaml_file_skipped` | `tests/test_shared_pattern_library.py` | YAML file that contains a mapping (not a list) is skipped; remaining files still loaded |
| UT-07 | `test_invalid_pattern_spec_item_skipped` | `tests/test_shared_pattern_library.py` | Item in YAML list missing required `id` and `regex` fields is skipped with a warning log; valid items in same file are still loaded |
| UT-08 | `test_registry_entry_library_path_field` | `tests/test_shared_pattern_library.py` | `RegistryRepoEntry` serialises/deserialises `pattern_library_path` field correctly |
| UT-09 | `test_registry_override_propagates_to_profile` | `tests/test_shared_pattern_library.py` | When `entry.pattern_library_path` is set and `prof.pattern_library_path` is empty, `model_copy` propagates the override; `prof.effective_patterns()` loads from library |
| UT-10 | `test_multiple_yaml_files_sorted_order` | `tests/test_shared_pattern_library.py` | Files loaded in sorted filename order (e.g., `01-base.yaml` before `02-extra.yaml`) to ensure deterministic merge precedence |

---

## Integration Tests

| ID | Test | Description |
|---|---|---|
| IT-01 | `test_discovery_uses_effective_patterns` | Create temp library dir + profile with `pattern_library_path`; run `run_discover` with mocked Bedrock and stub rg; verify patterns from library dir are used in the scan |
| IT-02 | `test_discovery_local_overrides_library_end_to_end` | Library has pattern `p1` with regex `X`; profile local has `p1` with regex `Y`; after discovery run, scan invocations used regex `Y` |
| IT-03 | `test_profile_load_round_trip_with_library_path` | Write profile YAML with `pattern_library_path` set; `RepoProfile.load()` deserialises it correctly; `effective_patterns()` merges without error |

---

## Manual Acceptance Tests

### AT-01 — Library patterns appear in discovery scan

1. Create a directory `/tmp/pattern-lib/` with a `php-legacy.yaml` containing two
   `PatternSpec` definitions (unique IDs not in any profile).
2. Set `pattern_library_path: /tmp/pattern-lib` in a test profile YAML.
3. Run `POST /api/dashboard/agent` with `kind: "discover"` (dry run).
4. Verify the SSE stream logs show the library-sourced patterns being processed.

### AT-02 — Local pattern overrides library

1. Add a `PatternSpec` with `id: "mysql_query"` to the library YAML.
2. Add a different `PatternSpec` with `id: "mysql_query"` (different regex) to the
   profile YAML's `patterns` list.
3. Run discovery.
4. Verify DEBUG logs confirm `1 override` and that the local regex was used in the scan.

### AT-03 — Missing library directory handled gracefully

1. Set `pattern_library_path: /nonexistent/path` in the profile.
2. Run discovery.
3. Verify the run does not crash; verify a WARNING log is emitted; verify local
   patterns are still used.

### AT-04 — Registry-level library path propagates

1. Add `pattern_library_path: /tmp/pattern-lib` to a `RegistryRepoEntry` in the
   registry YAML (not in the profile YAML).
2. Start a batch cycle (`POST /api/registry/run-cycle`) that includes this entry.
3. Verify discovery for that repo loads patterns from `/tmp/pattern-lib`.

### AT-05 — Malformed YAML file in library directory

1. Place an invalid YAML file (`bad.yaml`: `{not: a list}`) in the library directory
   alongside valid pattern files.
2. Run discovery.
3. Verify the run completes successfully; verify `bad.yaml` is skipped with a WARNING;
   verify patterns from valid files are still loaded.

---

## Definition of Done

- [ ] All 10 unit tests pass (`make test-python`)
- [ ] All 3 integration tests pass
- [ ] `ruff check` reports zero violations (`make lint-python`)
- [ ] `pattern_library_path` field present in `RepoProfile` and serialises correctly
- [ ] `effective_patterns()` returns local-override-wins merged list
- [ ] Missing or malformed library files log warnings but do not abort discovery
- [ ] `RegistryRepoEntry.pattern_library_path` propagates to profile at run time
- [ ] `data/profiles/example-php.yaml` documents the field with a commented example

---

## Production Readiness Checklist

- [ ] `resolve_allowed_path` guards `pattern_library_path` before any file I/O
- [ ] `PatternLibrary.load_patterns()` is called once per discovery run, not per pattern
- [ ] No circular imports between `library/pattern_library.py` and `profile.py`
      (import inside `effective_patterns()` method to break potential cycle)
- [ ] Library patterns validated through `PatternSpec.model_validate` — Pydantic
      validation errors on individual items are caught and logged, not raised
- [ ] `effective_patterns()` is deterministic: same inputs always produce same ordered output
- [ ] File glob order is deterministic (`sorted()`) to avoid OS-dependent merge results
- [ ] No mutation of `profile.patterns` in place — `effective_patterns()` returns a new list

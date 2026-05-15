# Shared Pattern Library

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

Each `RepoProfile` YAML currently embeds its own list of `PatternSpec` objects.
When a fleet of 10+ repos all target the same legacy PHP or Python patterns, the
same `PatternSpec` definitions are duplicated across every profile YAML. Any change
to a pattern (updated regex, new `migration_hints`) must be applied manually to
every file, introducing drift and maintenance burden.

There is no mechanism to define a canonical library of patterns once and import
them into any profile that needs them.

---

## Goal

Allow profile YAMLs to declare `pattern_library_path: "/path/to/library/"`, causing
the discovery pipeline to merge pattern documents from the shared library path with
any repo-local pattern definitions. Library patterns are resolved before discovery
runs; repo-local patterns with the same `id` take precedence (override).

---

## Scope

### In scope

- New `pattern_library_path: str = ""` field on `RepoProfile` (or optionally on
  `RegistryFile`) pointing to a directory of YAML files, each containing a list
  of `PatternSpec`-compatible objects
- Resolution logic in `discovery.py` (`_pattern_scan_node`): load library patterns
  first, then overlay repo-local patterns by `id` (last-write-wins for duplicates)
- A `PatternLibrary` helper class in a new `src/legacy_modernizer/library/` module
  that loads and validates all `.yaml` / `.yml` files in the library directory
- `RepoProfile.effective_patterns()` convenience method that returns the merged list
- Profile-level `pattern_library_path` takes precedence over a registry-level default
  (if registry-level support is added; it is in scope as an optional field on
  `RegistryFile`)
- Guardrail: `pattern_library_path` is validated with `resolve_allowed_path`
- Log output at DEBUG level listing how many library patterns were loaded and how
  many were overridden by local definitions

### Out of scope

- A web UI for managing the shared library
- Remote (HTTP/S3) pattern library sources
- Hot-reload of library changes without server restart
- Versioning or locking of library pattern files

---

## Architecture Overview

### `PatternLibrary` helper

```python
# src/legacy_modernizer/library/pattern_library.py

class PatternLibrary:
    def __init__(self, library_dir: Path) -> None:
        self._dir = library_dir

    def load_patterns(self) -> list[PatternSpec]:
        """Load all *.yaml / *.yml files in library_dir as PatternSpec lists."""
        specs: list[PatternSpec] = []
        for f in sorted(self._dir.glob("*.yaml")) + sorted(self._dir.glob("*.yml")):
            raw = yaml.safe_load(f.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    specs.append(PatternSpec.model_validate(item))
        return specs
```

### `RepoProfile.effective_patterns()`

```python
def effective_patterns(self) -> list[PatternSpec]:
    """Return merged pattern list: library base + local overrides (local wins on id collision)."""
    if not self.pattern_library_path:
        return list(self.patterns)
    lib_dir = Path(self.pattern_library_path)
    if not lib_dir.is_dir():
        logger.warning("pattern_library_path %s is not a directory; skipping library load", lib_dir)
        return list(self.patterns)
    from legacy_modernizer.library.pattern_library import PatternLibrary
    lib_patterns = PatternLibrary(lib_dir).load_patterns()
    merged: dict[str, PatternSpec] = {p.id: p for p in lib_patterns}
    for local in self.patterns:
        merged[local.id] = local   # local overrides library
    logger.debug(
        "effective_patterns: %d library + %d local → %d merged (%d overrides)",
        len(lib_patterns),
        len(self.patterns),
        len(merged),
        sum(1 for p in self.patterns if p.id in {lp.id for lp in lib_patterns}),
    )
    return list(merged.values())
```

### Profile YAML changes

Add `pattern_library_path` to `RepoProfile`:

```python
class RepoProfile(BaseModel):
    ...
    pattern_library_path: str = ""
    """Path to a directory of shared pattern YAML files. Merged before repo-local patterns."""
```

### Registry-level default (optional)

Add `pattern_library_path: str = ""` to `RegistryRepoEntry`:

```python
class RegistryRepoEntry(BaseModel):
    ...
    pattern_library_path: str = ""
    """Override: absolute path to shared pattern library for this entry."""
```

When loading a repo for a batch cycle, if `RegistryRepoEntry.pattern_library_path`
is set and `RepoProfile.pattern_library_path` is empty, the runner copies the
registry-level value into the profile before calling `effective_patterns()`.

### Discovery pipeline wiring

In `graphs/discovery.py`, replace every direct reference to `profile.patterns`
with `profile.effective_patterns()`. The pattern list is computed once at the
start of `run_discover` and passed through the graph state key `"patterns"`.

### Guardrails

```python
# In run_discover or the _pattern_scan_node:
if profile.pattern_library_path:
    resolve_allowed_path(profile.pattern_library_path, must_exist=True, is_dir=True)
```

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/profile.py` | Add `pattern_library_path: str = ""` to `RepoProfile`; add `effective_patterns()` method |
| `src/legacy_modernizer/library/__init__.py` | New package init |
| `src/legacy_modernizer/library/pattern_library.py` | New `PatternLibrary` class |
| `src/legacy_modernizer/graphs/discovery.py` | Replace `profile.patterns` with `profile.effective_patterns()` |
| `src/legacy_modernizer/registry/models.py` | Add `pattern_library_path: str = ""` to `RegistryRepoEntry` (optional registry-level default) |
| `data/profiles/example-php.yaml` | Document `pattern_library_path` field with commented-out example |
| `tests/test_shared_pattern_library.py` | New test file |

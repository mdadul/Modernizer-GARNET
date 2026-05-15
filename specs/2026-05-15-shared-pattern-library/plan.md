# Shared Pattern Library — Implementation Plan

**Reference:** `specs/2026-05-15-shared-pattern-library/requirements.md`

---

## Step 1 — Create library package (`src/legacy_modernizer/library/`)

### 1a. `library/__init__.py`
```python
"""Shared pattern library resolution."""
```

### 1b. `library/pattern_library.py`

```python
"""Load PatternSpec definitions from a shared directory of YAML files."""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

from legacy_modernizer.profile import PatternSpec

logger = logging.getLogger(__name__)


class PatternLibrary:
    """Loads all *.yaml / *.yml files in a directory as PatternSpec lists."""

    def __init__(self, library_dir: Path) -> None:
        self._dir = library_dir

    def load_patterns(self) -> list[PatternSpec]:
        specs: list[PatternSpec] = []
        candidates = sorted(self._dir.glob("*.yaml")) + sorted(self._dir.glob("*.yml"))
        for f in candidates:
            try:
                raw = yaml.safe_load(f.read_text(encoding="utf-8"))
            except Exception:
                logger.warning("pattern_library: skipping unreadable file %s", f)
                continue
            if not isinstance(raw, list):
                logger.warning("pattern_library: %s is not a list; skipping", f)
                continue
            for item in raw:
                try:
                    specs.append(PatternSpec.model_validate(item))
                except Exception:
                    logger.warning("pattern_library: invalid PatternSpec in %s: %s", f, item)
        logger.debug("pattern_library: loaded %d patterns from %s", len(specs), self._dir)
        return specs
```

---

## Step 2 — Extend `RepoProfile` (`profile.py`)

### 2a. Add field

In the `RepoProfile` class body, after the existing `patterns` field:

```python
pattern_library_path: str = ""
"""Absolute or workspace-relative path to a directory of shared PatternSpec YAML files.
Library patterns are loaded first; repo-local patterns with the same id override them."""
```

### 2b. Add `effective_patterns()` method

```python
def effective_patterns(self) -> list[PatternSpec]:
    """Return merged pattern list: library base merged with local overrides."""
    if not self.pattern_library_path:
        return list(self.patterns)
    lib_dir = Path(self.pattern_library_path)
    if not lib_dir.is_dir():
        logger.warning(
            "RepoProfile.effective_patterns: pattern_library_path %r is not a directory",
            self.pattern_library_path,
        )
        return list(self.patterns)
    from legacy_modernizer.library.pattern_library import PatternLibrary
    lib_patterns = PatternLibrary(lib_dir).load_patterns()
    merged: dict[str, PatternSpec] = {p.id: p for p in lib_patterns}
    override_count = 0
    for local in self.patterns:
        if local.id in merged:
            override_count += 1
        merged[local.id] = local
    logger.debug(
        "effective_patterns: %d library + %d local → %d total (%d overrides)",
        len(lib_patterns),
        len(self.patterns),
        len(merged),
        override_count,
    )
    return list(merged.values())
```

Add `import logging` at the top of `profile.py` if not already present.

---

## Step 3 — Update `RegistryRepoEntry` (`registry/models.py`)

```python
class RegistryRepoEntry(BaseModel):
    id: str = Field(..., description="Stable id for logs and UI keys.")
    enabled: bool = True
    repo_root: str = Field(..., description="Absolute or workspace-relative git checkout root.")
    profile: str = Field(..., description="Path to RepoProfile YAML for this repo.")
    notes: str = ""
    pattern_library_path: str = ""
    """Optional: override profile-level pattern_library_path for this registry entry."""
```

---

## Step 4 — Wire into discovery pipeline (`graphs/discovery.py`)

### 4a. Resolve and validate library path at run start

In `run_discover` (or the top of the first node), before pattern scan:

```python
if profile.pattern_library_path:
    from legacy_modernizer.core.paths import resolve_allowed_path
    resolve_allowed_path(profile.pattern_library_path, must_exist=True, is_dir=True)
```

### 4b. Replace `profile.patterns` with `profile.effective_patterns()`

Find all occurrences of `profile.patterns` in `discovery.py` (typically in the
`_pattern_scan_node` that builds ripgrep invocations) and replace with:

```python
patterns = profile.effective_patterns()
```

Pass `patterns` as a local variable rather than re-calling `effective_patterns()`
on every iteration.

### 4c. Log the merge at INFO level for operator visibility

```python
logger.info(
    "discovery: using %d effective patterns (library=%r)",
    len(patterns),
    profile.pattern_library_path or "none",
)
```

---

## Step 5 — Registry-level library path propagation

When `start_batch_cycle_job` (or any caller that loads a profile from a registry
entry) finds `entry.pattern_library_path` is set and the loaded profile has an
empty `pattern_library_path`, apply the override before running:

```python
if entry.pattern_library_path and not prof.pattern_library_path:
    prof = prof.model_copy(update={"pattern_library_path": entry.pattern_library_path})
```

This keeps the override concern in the batch runner, not in `RepoProfile.load`.

---

## Step 6 — Example profile documentation (`data/profiles/example-php.yaml`)

Add a commented block near the top:

```yaml
# Shared pattern library (optional)
# pattern_library_path: "/srv/modernizer/pattern-library"
# All *.yaml files in that directory are loaded as PatternSpec lists and merged
# with the patterns below. Local definitions with the same id take precedence.
```

---

## Step 7 — Tests (`tests/test_shared_pattern_library.py`)

Key test cases:
1. `test_load_patterns_from_dir` — create temp dir with two YAML files; assert `PatternLibrary.load_patterns()` returns all specs
2. `test_local_overrides_library` — library defines pattern id `"p1"` with regex `A`; local defines `"p1"` with regex `B`; `effective_patterns()` returns `B`
3. `test_effective_patterns_no_library` — `pattern_library_path=""` returns same list as `profile.patterns`
4. `test_effective_patterns_missing_dir` — non-existent `pattern_library_path` logs warning and returns local patterns
5. `test_malformed_yaml_skipped` — YAML file that is not a list is skipped; no exception raised
6. `test_invalid_pattern_spec_skipped` — item missing required `id` field is skipped with warning

---

## Implementation Order Summary

1. `library/__init__.py` + `library/pattern_library.py` — new package
2. `profile.py` — add field and `effective_patterns()` method
3. `registry/models.py` — add `pattern_library_path` field
4. `graphs/discovery.py` — use `profile.effective_patterns()`
5. `services/agent_jobs.py` — registry-level override propagation
6. `data/profiles/example-php.yaml` — documentation comment
7. `tests/test_shared_pattern_library.py` — test suite

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/library/__init__.py` | New |
| `src/legacy_modernizer/library/pattern_library.py` | New |
| `src/legacy_modernizer/profile.py` | Modify |
| `src/legacy_modernizer/registry/models.py` | Modify |
| `src/legacy_modernizer/graphs/discovery.py` | Modify |
| `src/legacy_modernizer/services/agent_jobs.py` | Modify |
| `data/profiles/example-php.yaml` | Modify |
| `tests/test_shared_pattern_library.py` | New |

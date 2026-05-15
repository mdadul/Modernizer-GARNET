# Feature: Language-Agnostic Scanner

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

`scanner.py` hard-codes PHP and Python pattern presets inside `_BUILTIN_PATTERNS`. When an operator sets `language: php` on a profile that defines no `patterns:`, the scanner silently injects PHP-specific patterns (`mysql_deprecated`, `error_suppression`, `global_variable`, `var_dump_debug`, `todo_comment`). This means:

1. A Java or Go repo will receive PHP patterns on every scan — producing zero matches yet consuming scan time.
2. Operators who want a clean slate (all patterns defined in profile YAML) cannot opt out of the built-ins without knowing they exist.
3. The built-in PHP patterns in `scanner.py` duplicate what should live in `data/profiles/example-php.yaml`, causing documentation drift.
4. Adding a new language requires a code change to `scanner.py` rather than dropping a YAML file.

---

## Goal

Make `default_patterns()` return an empty list unless the profile explicitly declares a `language_preset`. Move all PHP default patterns to `data/profiles/example-php.yaml`. Provide minimal language preset definitions (Python, JavaScript, Java) as profile YAML fragments or a new `data/profiles/presets/` directory so operators can `!include` or copy them.

---

## Scope

### In Scope

- Remove the `_BUILTIN_PATTERNS` dict from `scanner.py`; `default_patterns(language)` returns `[]` unconditionally (function signature kept for backward compatibility during transition)
- Move PHP patterns currently in `_BUILTIN_PATTERNS["php"]` into `data/profiles/example-php.yaml` under the `patterns:` key
- Move Python patterns currently in `_BUILTIN_PATTERNS["python"]` into a new `data/profiles/presets/python.yaml` that operators can copy
- Add minimal starter preset YAMLs for `javascript.yaml` and `java.yaml` under `data/profiles/presets/`
- Update `graphs/discovery.py` (`_scan_node`) call site: currently resolves patterns as `profile.patterns or default_patterns(language)`. After this change, `profile.patterns` is used directly; if empty, scan produces zero findings (operators must define patterns or use `analysis_guidance`)
- Update `docs/DEVELOPER_GUIDE.md` to explain the preset system
- Update `docs/platform-overview.md` language reference

### Out of Scope

- Auto-loading preset YAMLs from disk at runtime (that is the `profile-generator` feature)
- Removing `PatternSpec` from `profile.py` (that is the `llm-driven-discovery` feature's concern)
- UI changes
- New API endpoints

---

## Architecture Overview

### Before

```
discovery.py _scan_node:
  language = resolve_language(...)
  patterns = profile.patterns or default_patterns(language)
  # default_patterns("php") returns 5 hard-coded PatternSpec objects
```

### After

```
discovery.py _scan_node:
  patterns = profile.patterns
  # Empty means nothing to scan; _scan_node returns findings=[] immediately
  # Operators populate patterns: via YAML or via profile-generator preset injection
```

`scanner.py` keeps `default_patterns()` as a no-op shim returning `[]` so any external callers do not break before they are updated.

### Preset Layout

```
data/profiles/
  example-php.yaml          # extended with full PHP patterns section
  presets/
    python.yaml             # starter Python patterns (moved from _BUILTIN_PATTERNS)
    javascript.yaml         # starter JS/TS patterns (new)
    java.yaml               # starter Java patterns (new)
```

Each preset file is a standalone partial YAML containing only the `patterns:` key so operators can merge it manually or tooling can load it programmatically.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/scanner.py` | Remove `_BUILTIN_PATTERNS`; `default_patterns()` returns `[]` |
| `src/legacy_modernizer/graphs/discovery.py` | Remove fallback to `default_patterns()` in `_scan_node` |
| `data/profiles/example-php.yaml` | Add full PHP patterns block (moved from `_BUILTIN_PATTERNS["php"]`) |
| `data/profiles/presets/python.yaml` | New — Python patterns moved from `_BUILTIN_PATTERNS["python"]` |
| `data/profiles/presets/javascript.yaml` | New — starter JS/TS patterns |
| `data/profiles/presets/java.yaml` | New — starter Java patterns |
| `docs/DEVELOPER_GUIDE.md` | Add "Language Presets" section |
| `docs/platform-overview.md` | Update language detection / scanning description |
| `tests/test_scanner.py` | Remove tests that assert built-in PHP/Python pattern injection |

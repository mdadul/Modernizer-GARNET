# Implementation Plan: Language-Agnostic Scanner

**Ref:** `requirements.md` (same directory)

---

## Step 1 — Create preset YAML directory and files

Create `data/profiles/presets/` with three starter preset files.

**`data/profiles/presets/python.yaml`** — move Python entries from `_BUILTIN_PATTERNS["python"]`:

```yaml
# Python language preset — copy or merge into your profile.yaml under patterns:
patterns:
  - id: bare_except
    description: "Bare `except:` swallows all errors including KeyboardInterrupt."
    regex: "except\\s*:"
    include_globs: ["**/*.py"]
    exclude_globs: ["**/.venv/**", "**/venv/**", "**/.tox/**"]
    severity: error
    priority: 20
    modern_equivalent: "except Exception as exc: (or a narrower type)"
    migration_hints:
      - "Replace bare `except:` with `except Exception as exc:` and log the error."
      - "Catch the narrowest exception type that applies."

  - id: broad_except
    description: "`except Exception:` catches everything; prefer specific exception types."
    regex: "except Exception:"
    include_globs: ["**/*.py"]
    exclude_globs: ["**/.venv/**", "**/venv/**", "**/.tox/**", "**/tests/**"]
    severity: warning
    priority: 40
    modern_equivalent: "Catch the narrowest exception type; log with exc_info=True."
    migration_hints:
      - "Identify the actual exception type raised and catch only that."
      - "Always log exc_info=True when catching broad exceptions."

  - id: noqa_suppression
    description: "`# noqa` suppresses a lint rule without explanation."
    regex: "# noqa"
    include_globs: ["**/*.py"]
    exclude_globs: ["**/.venv/**", "**/venv/**"]
    severity: info
    priority: 80
    modern_equivalent: "Fix the underlying lint violation rather than suppressing it."
    migration_hints:
      - "Review the flagged rule and fix the code to comply."
      - "If suppression is truly necessary, add an inline comment explaining why."

  - id: untyped_any
    description: "`Any` annotation defeats static type checking."
    regex: ":\\s*Any\\b|-> Any\\b|, Any\\]|\\[Any\\b"
    include_globs: ["**/*.py"]
    exclude_globs: ["**/.venv/**", "**/venv/**", "**/tests/**"]
    severity: info
    priority: 70
    modern_equivalent: "Replace `Any` with a concrete type, TypeVar, or Protocol."
    migration_hints:
      - "Inspect all callers to infer the actual type."
      - "Introduce a TypeVar for generic containers."

  - id: type_ignore
    description: "`# type: ignore` suppresses mypy without explanation."
    regex: "# type:\\s*ignore"
    include_globs: ["**/*.py"]
    exclude_globs: ["**/.venv/**", "**/venv/**"]
    severity: info
    priority: 75
    modern_equivalent: "Fix the underlying type error or use cast() with a comment."
    migration_hints:
      - "Run mypy locally to see the full error message."
      - "Use `cast()` with a comment if the suppression is intentional."
```

**`data/profiles/presets/javascript.yaml`** — starter JS/TS patterns:

```yaml
# JavaScript / TypeScript language preset
patterns:
  - id: console_log_debug
    description: "`console.log` left in production code."
    regex: "console\\.log\\s*\\("
    include_globs: ["**/*.js", "**/*.ts", "**/*.jsx", "**/*.tsx"]
    exclude_globs: ["**/node_modules/**", "**/dist/**", "**/*.test.*", "**/*.spec.*"]
    severity: warning
    priority: 60
    modern_equivalent: "Use a structured logger (pino, winston) or remove debug output."
    migration_hints:
      - "Replace with a logger instance from your chosen library."
      - "Wrap in a debug helper that respects LOG_LEVEL env var."

  - id: var_declaration
    description: "`var` hoisting causes unexpected scoping bugs."
    regex: "\\bvar\\s+\\w"
    include_globs: ["**/*.js", "**/*.jsx"]
    exclude_globs: ["**/node_modules/**", "**/dist/**", "**/vendor/**"]
    severity: warning
    priority: 50
    modern_equivalent: "Use `const` (preferred) or `let` for block-scoped declarations."
    migration_hints:
      - "Replace `var` with `const` unless the variable is reassigned."
      - "Replace reassigned `var` with `let`."

  - id: callback_hell
    description: "Nested callbacks (pyramid of doom) make control flow hard to follow."
    regex: "function\\s*\\([^)]*\\)\\s*\\{[^}]*function\\s*\\([^)]*\\)\\s*\\{"
    include_globs: ["**/*.js", "**/*.jsx"]
    exclude_globs: ["**/node_modules/**", "**/dist/**"]
    severity: info
    priority: 70
    modern_equivalent: "Refactor to async/await or Promise chains."
    migration_hints:
      - "Wrap callback-based APIs with util.promisify() or a custom Promise wrapper."
      - "Use async/await for sequential async logic."
```

**`data/profiles/presets/java.yaml`** — starter Java patterns:

```yaml
# Java language preset
patterns:
  - id: raw_type_usage
    description: "Raw generic type (e.g. `List` without type parameter) bypasses type safety."
    regex: "\\b(List|Map|Set|Collection|Iterator|Comparable)\\s+\\w+\\s*="
    include_globs: ["**/*.java"]
    exclude_globs: ["**/target/**", "**/build/**"]
    severity: warning
    priority: 40
    modern_equivalent: "Parameterise generics: `List<String>`, `Map<String, Integer>`."
    migration_hints:
      - "Add the correct type parameter based on how the collection is used."
      - "Enable -Xlint:unchecked to surface all raw-type warnings."

  - id: system_out_debug
    description: "`System.out.println` left in production code."
    regex: "System\\.out\\.print(ln|f)?\\s*\\("
    include_globs: ["**/*.java"]
    exclude_globs: ["**/target/**", "**/build/**", "**/test/**", "**/*Test.java"]
    severity: warning
    priority: 60
    modern_equivalent: "Use SLF4J with a concrete implementation (Logback, Log4j2)."
    migration_hints:
      - "Replace with `log.debug(...)` or `log.info(...)` using SLF4J."
      - "Add a private static final Logger field via `LoggerFactory.getLogger()`."

  - id: string_concat_in_loop
    description: "String concatenation inside a loop creates excessive garbage objects."
    regex: "\\+\\s*=\\s*\"|\"\\s*\\+"
    include_globs: ["**/*.java"]
    exclude_globs: ["**/target/**", "**/build/**"]
    severity: info
    priority: 80
    modern_equivalent: "Use `StringBuilder` or `String.join()` / `StringJoiner`."
    migration_hints:
      - "Replace the loop body with a StringBuilder.append() chain."
      - "For simple joins, use String.join(delimiter, elements)."
```

---

## Step 2 — Extend `data/profiles/example-php.yaml`

Add the full PHP patterns block (currently only `legacy_mysql_api` is present). Append the patterns that were previously only in `_BUILTIN_PATTERNS["php"]`:

```yaml
# Append to patterns: section in example-php.yaml
  - id: error_suppression
    description: "Error-suppression operator `@` hides failures silently."
    regex: "@\\s*\\w+\\s*\\("
    include_globs: ["**/*.php"]
    exclude_globs: ["**/vendor/**"]
    severity: warning
    priority: 30
    modern_equivalent: "Use try/catch blocks and proper error handling."
    migration_hints:
      - "Remove the `@` operator and wrap the call in try/catch."
      - "Log errors explicitly rather than suppressing them."

  - id: global_variable
    description: "`global` keyword couples functions to global state."
    regex: "\\bglobal\\s+\\$\\w+"
    include_globs: ["**/*.php"]
    exclude_globs: ["**/vendor/**"]
    severity: warning
    priority: 50
    modern_equivalent: "Pass dependencies via constructor or function parameter."
    migration_hints:
      - "Extract the global into a service class and inject it."
      - "Use dependency injection containers if available."

  - id: var_dump_debug
    description: "`var_dump` / `print_r` left in production code."
    regex: "\\b(?:var_dump|print_r|var_export)\\s*\\("
    include_globs: ["**/*.php"]
    exclude_globs: ["**/vendor/**", "**/tests/**"]
    severity: warning
    priority: 60
    modern_equivalent: "Use a PSR-3 logger (Monolog) for debug output."
    migration_hints:
      - "Replace with $logger->debug() calls."
      - "Remove entirely if debug-only."

  - id: todo_comment
    description: "TODO/FIXME/HACK comment marks unfinished work."
    regex: "#\\s*(?:TODO|FIXME|HACK|XXX)\\b|//\\s*(?:TODO|FIXME|HACK|XXX)\\b"
    include_globs: ["**/*.php"]
    exclude_globs: ["**/vendor/**"]
    severity: info
    priority: 90
    modern_equivalent: "Track in the issue tracker; remove comment once addressed."
    migration_hints:
      - "Create a ticket for each TODO and link it in a comment."
      - "Remove stale TODOs that are no longer actionable."
```

---

## Step 3 — Remove `_BUILTIN_PATTERNS` from `scanner.py`

In `src/legacy_modernizer/scanner.py`, delete the entire `_BUILTIN_PATTERNS` dict (lines 22–161 approximately) and replace `default_patterns` with a no-op shim:

```python
def default_patterns(language: str) -> list[PatternSpec]:  # noqa: ARG001
    """No built-in patterns — define patterns in your profile YAML.

    Kept for backward-compatibility; always returns an empty list.
    Callers in discovery.py should switch to using profile.patterns directly.
    """
    return []
```

---

## Step 4 — Update `graphs/discovery.py`

Locate the `_scan_node` function. Remove the fallback to `default_patterns`:

```python
# Before
language = resolve_language(...)
patterns = profile.patterns or default_patterns(language)

# After
patterns = profile.patterns
if not patterns:
    logger.info("_scan_node: no patterns defined in profile — skipping deterministic scan")
    return {**state, "findings": []}
```

---

## Step 5 — Update documentation

In `docs/DEVELOPER_GUIDE.md`, add a new "Language Presets" section after the existing "Adding Patterns" section:

> **Language Presets**
>
> Ready-made starter patterns for Python, JavaScript, and Java live in
> `data/profiles/presets/`. Copy the relevant `patterns:` block into your
> `profile.yaml` as a starting point. PHP patterns are included in
> `data/profiles/example-php.yaml`. You can combine patterns from multiple
> presets or add entirely custom ones.

---

## Implementation Order

1. Step 1 — create preset YAMLs (no code changes, safe to merge first)
2. Step 2 — extend `example-php.yaml`
3. Step 3 — remove `_BUILTIN_PATTERNS` from `scanner.py`
4. Step 4 — update `discovery.py` to remove fallback call
5. Step 5 — update docs
6. Update tests (remove assertions that rely on default PHP/Python injection)

---

## Files Changed Table

| File | Type of Change |
|---|---|
| `src/legacy_modernizer/scanner.py` | Delete `_BUILTIN_PATTERNS`; replace `default_patterns` with shim |
| `src/legacy_modernizer/graphs/discovery.py` | Remove `default_patterns()` fallback in `_scan_node` |
| `data/profiles/example-php.yaml` | Add `error_suppression`, `global_variable`, `var_dump_debug`, `todo_comment` patterns |
| `data/profiles/presets/python.yaml` | New file |
| `data/profiles/presets/javascript.yaml` | New file |
| `data/profiles/presets/java.yaml` | New file |
| `docs/DEVELOPER_GUIDE.md` | Add "Language Presets" section |
| `docs/platform-overview.md` | Update scanning description |
| `tests/test_scanner.py` | Remove built-in pattern injection tests |

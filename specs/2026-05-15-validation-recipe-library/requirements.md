# Feature: Validation Recipe Library

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

`ValidationStep` in `profile.py` is a free-form shell command. The only example in the codebase is the PHP syntax check in `data/profiles/example-php.yaml`:

```yaml
validation_steps:
  - id: php_syntax
    command: "find . -name '*.php' -not -path './vendor/*' -print0 | xargs -0 -n1 php -l"
    timeout_sec: 120
```

Operators targeting Python, JavaScript, or Java must compose these commands from scratch with no guidance. Common mistakes include: wrong working directory assumptions, missing `--ci` flags that prevent interactive prompts, forgetting to exclude build artefacts, and setting timeouts that are too short for Maven or too long for ESLint. This slows onboarding for non-PHP projects and produces brittle validation steps that fail the Worker pipeline unexpectedly.

---

## Goal

Provide a library of ready-made, copy-pasteable `ValidationStep` YAML recipes for the most common test and lint tools across Python, JavaScript, and Java, alongside the existing PHP example. Operators can paste one or more recipes into their `profile.yaml` `validation_steps:` block without further configuration.

---

## Scope

### In Scope

- New directory `data/profiles/recipes/` containing one YAML file per language/tool
- Recipes for Python: `pytest`, `mypy`
- Recipes for JavaScript/TypeScript: `eslint`, `vitest`
- Recipes for Java: `mvn test` (Maven)
- Recipes for PHP: `phpunit` (to sit alongside the existing `php_syntax` example)
- Each recipe file documents: `id`, `command`, `timeout_sec`, and a `# Usage` comment block explaining prerequisites, environment assumptions, and common customisation points
- A combined `data/profiles/recipes/README` (plain text, no `.md` extension required by project conventions) that lists all recipes and points to the full files
- Update `data/profiles/example-php.yaml` to reference the PHPUnit recipe as a comment
- Update `docs/DEVELOPER_GUIDE.md` with a "Validation Recipes" section

### Out of Scope

- Dynamic recipe injection at runtime (no code changes to `validation_runner.py`)
- UI for browsing or selecting recipes
- Auto-running recipes during profile generation (that is the `profile-generator` feature)
- Windows-specific command variants

---

## Architecture Overview

`validation_runner.py` already executes `ValidationStep.command` via `subprocess.run(cmd, shell=True, cwd=repo_root)`. No code changes are needed. The feature is entirely documentation and example YAML.

Recipe files use the same `ValidationStep` schema already defined in `profile.py`:

```python
class ValidationStep(BaseModel):
    id: str
    command: str
    timeout_sec: int = 300
```

Recipe YAML fragments contain only the `validation_steps:` key so they are partial profile snippets, consistent with the preset pattern established by the `language-agnostic-scanner` feature.

---

## Key Files Affected

| File | Change |
|---|---|
| `data/profiles/recipes/python-pytest.yaml` | New |
| `data/profiles/recipes/python-mypy.yaml` | New |
| `data/profiles/recipes/javascript-eslint.yaml` | New |
| `data/profiles/recipes/javascript-vitest.yaml` | New |
| `data/profiles/recipes/java-maven.yaml` | New |
| `data/profiles/recipes/php-phpunit.yaml` | New |
| `data/profiles/example-php.yaml` | Add comment referencing `php-phpunit.yaml` |
| `docs/DEVELOPER_GUIDE.md` | Add "Validation Recipes" section |

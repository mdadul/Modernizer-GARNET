# Implementation Plan: Validation Recipe Library

**Ref:** `requirements.md` (same directory)

---

## Step 1 — Create `data/profiles/recipes/` directory and Python recipes

**`data/profiles/recipes/python-pytest.yaml`:**

```yaml
# Validation recipe: pytest
# Prerequisites:
#   - pytest installed in the repo's virtual environment
#   - Environment variable VIRTUAL_ENV or .venv/ at repo root
# Customisation:
#   - Replace "tests/" with your test directory if different
#   - Add -k "not slow" to skip integration tests during agent runs
#   - Set timeout_sec to at least 2x your longest test suite runtime
#
# Copy the validation_steps entry below into your profile.yaml.

validation_steps:
  - id: pytest
    command: >-
      python -m pytest tests/ -x --tb=short -q
      --no-header
    timeout_sec: 300
```

**`data/profiles/recipes/python-mypy.yaml`:**

```yaml
# Validation recipe: mypy (static type checking)
# Prerequisites:
#   - mypy installed (pip install mypy or listed in dev dependencies)
#   - mypy.ini or [tool.mypy] in pyproject.toml present at repo root
# Customisation:
#   - Replace "src/" with your source directory
#   - Add --ignore-missing-imports if stub packages are absent
#   - Combine with pytest recipe for a two-step validation block
#
# Copy the validation_steps entry below into your profile.yaml.

validation_steps:
  - id: mypy
    command: >-
      python -m mypy src/ --no-error-summary
    timeout_sec: 120
```

---

## Step 2 — Create JavaScript/TypeScript recipes

**`data/profiles/recipes/javascript-eslint.yaml`:**

```yaml
# Validation recipe: ESLint
# Prerequisites:
#   - eslint installed (npm install --save-dev eslint)
#   - .eslintrc.* or eslint.config.* at repo root
#   - Node.js >= 18 on PATH
# Customisation:
#   - Replace "src/" with your source directory
#   - Add --max-warnings 0 to treat warnings as errors
#   - Add --ext .ts,.tsx for TypeScript-only projects
#
# Copy the validation_steps entry below into your profile.yaml.

validation_steps:
  - id: eslint
    command: >-
      npx eslint src/ --no-eslintrc-lookup-from-cwd
      --max-warnings 0
    timeout_sec: 120
```

**`data/profiles/recipes/javascript-vitest.yaml`:**

```yaml
# Validation recipe: Vitest
# Prerequisites:
#   - vitest installed (npm install --save-dev vitest)
#   - vite.config.ts or vitest.config.ts at repo root
#   - Node.js >= 18 on PATH
# Customisation:
#   - Add --reporter=verbose for detailed output in CI logs
#   - Add --coverage if you want coverage enforcement
#   - Increase timeout_sec for projects with heavy component tests
#
# Copy the validation_steps entry below into your profile.yaml.

validation_steps:
  - id: vitest
    command: >-
      npx vitest run --reporter=verbose
    timeout_sec: 180
```

---

## Step 3 — Create Java recipe

**`data/profiles/recipes/java-maven.yaml`:**

```yaml
# Validation recipe: Maven test (mvn test)
# Prerequisites:
#   - Maven 3.6+ on PATH or MAVEN_HOME set
#   - pom.xml at repo root
#   - Java 11+ on PATH (JAVA_HOME set)
# Customisation:
#   - Add -Dsurefire.failIfNoSpecifiedTests=false to avoid failure on empty test dirs
#   - Add -pl module-name -am for multi-module builds targeting a specific module
#   - Increase timeout_sec for integration test suites
#   - Add -Dtest=ClassName to run a single test class
#
# Copy the validation_steps entry below into your profile.yaml.

validation_steps:
  - id: mvn_test
    command: >-
      mvn test -B -Dsurefire.useFile=false
      --no-transfer-progress
    timeout_sec: 600
```

---

## Step 4 — Create PHP PHPUnit recipe

**`data/profiles/recipes/php-phpunit.yaml`:**

```yaml
# Validation recipe: PHPUnit
# Prerequisites:
#   - PHPUnit available via Composer (vendor/bin/phpunit)
#   - phpunit.xml or phpunit.xml.dist at repo root
#   - PHP 8.0+ on PATH
# Customisation:
#   - Add --testsuite unit to run only fast unit tests
#   - Add --stop-on-failure to match agent pipeline behaviour (fail fast)
#   - Combine with php_syntax check for belt-and-suspenders validation
#
# Copy the validation_steps entry below into your profile.yaml.

validation_steps:
  - id: phpunit
    command: >-
      vendor/bin/phpunit --no-interaction --colors=never
    timeout_sec: 300
```

---

## Step 5 — Update `data/profiles/example-php.yaml`

Add a comment after the existing `validation_steps` block pointing to the recipe library:

```yaml
# See data/profiles/recipes/php-phpunit.yaml for a ready-made PHPUnit recipe.
# Combine with the php_syntax step above for belt-and-suspenders validation.
```

---

## Step 6 — Update `docs/DEVELOPER_GUIDE.md`

Add a new section "Validation Recipes" after the existing `validation_steps` explanation:

> ## Validation Recipes
>
> Ready-made `validation_steps` snippets live in `data/profiles/recipes/`:
>
> | File | Tool | Language |
> |---|---|---|
> | `python-pytest.yaml` | pytest | Python |
> | `python-mypy.yaml` | mypy | Python |
> | `javascript-eslint.yaml` | ESLint | JavaScript/TypeScript |
> | `javascript-vitest.yaml` | Vitest | JavaScript/TypeScript |
> | `java-maven.yaml` | Maven (`mvn test`) | Java |
> | `php-phpunit.yaml` | PHPUnit | PHP |
>
> Copy the `validation_steps:` block from the relevant file into your `profile.yaml`.
> You can combine multiple recipes in a single `validation_steps` list.

---

## Implementation Order

1. Step 1 — Python recipes (no dependencies)
2. Step 2 — JavaScript recipes
3. Step 3 — Java recipe
4. Step 4 — PHP PHPUnit recipe
5. Step 5 — Update `example-php.yaml`
6. Step 6 — Update developer guide

---

## Files Changed Table

| File | Type of Change |
|---|---|
| `data/profiles/recipes/python-pytest.yaml` | New |
| `data/profiles/recipes/python-mypy.yaml` | New |
| `data/profiles/recipes/javascript-eslint.yaml` | New |
| `data/profiles/recipes/javascript-vitest.yaml` | New |
| `data/profiles/recipes/java-maven.yaml` | New |
| `data/profiles/recipes/php-phpunit.yaml` | New |
| `data/profiles/example-php.yaml` | Add comment referencing php-phpunit recipe |
| `docs/DEVELOPER_GUIDE.md` | Add "Validation Recipes" section |

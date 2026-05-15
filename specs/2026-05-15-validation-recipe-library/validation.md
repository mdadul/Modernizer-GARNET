# Validation Plan: Validation Recipe Library

**Ref:** `requirements.md` and `plan.md` (same directory)

---

## Unit Tests

| Test ID | File | Description | Pass Condition |
|---|---|---|---|
| `test_recipe_yaml_parses_as_validation_steps` | `tests/test_recipes.py` (new) | Load each recipe YAML with `yaml.safe_load`; validate each entry against `ValidationStep.model_validate` | No Pydantic `ValidationError`; `id` and `command` present and non-empty |
| `test_recipe_yaml_timeout_reasonable` | `tests/test_recipes.py` (new) | For each recipe, assert `10 <= step.timeout_sec <= 900` | All recipes within sane bounds |
| `test_recipe_commands_have_no_interactive_flags` | `tests/test_recipes.py` (new) | Parse `command` field of each recipe; assert no known interactive flags (`--interactive`, `-i` standalone, `--tty`) are present | No interactive flags found |
| `test_combined_validation_steps` | `tests/test_recipes.py` (new) | Manually assemble a profile dict with `validation_steps` from two different recipe YAMLs (pytest + mypy); validate as `RepoProfile` | Profile valid; `len(profile.validation_steps) == 2` |

---

## Integration Tests

### pytest recipe runs in a Python repo

1. Create a temporary Python repo directory with a minimal `conftest.py` and a passing test file
2. Build a `RepoProfile` with the pytest recipe's `validation_steps` entry
3. Invoke `validation_runner.run_validation_steps(repo_root=tmp_path, steps=profile.validation_steps)`
4. Assert: exit code 0; no `ValidationError` raised

### mypy recipe runs with no errors

1. Create a temporary Python repo with `src/hello.py` containing fully typed code
2. Build a profile with the mypy recipe, replacing `src/` with the temp directory name
3. Invoke `validation_runner.run_validation_steps(...)`
4. Assert: exit code 0

### mvn test recipe command is well-formed

1. The `mvn test -B ...` command should be parseable by `shlex.split` without error
2. Assert: `shlex.split(recipe_command)` returns a list starting with `"mvn"`

---

## Manual Acceptance Tests

1. **Copy-paste pytest recipe into a real profile:** Take `data/profiles/recipes/python-pytest.yaml`, copy the `validation_steps:` block into a local profile, point a repo at a Python project, run worker with `dry_run: false`. Confirm the pytest step runs and its output appears in the Worker log.

2. **ESLint recipe fails on lint error:** Point the ESLint recipe at a JS file containing `var x = 1;` and an ESLint config that disallows `var`. Confirm the Worker pipeline transitions to `on_validation_failure` behaviour (default: `comment_pr`).

3. **Comment in example-php.yaml is visible:** Open `data/profiles/example-php.yaml`, confirm the comment referencing `php-phpunit.yaml` appears after `validation_steps`.

4. **Developer guide section is accurate:** Read the "Validation Recipes" section in `docs/DEVELOPER_GUIDE.md`; confirm the table lists all 6 recipe files; confirm file names match actual files in `data/profiles/recipes/`.

---

## Regression Checks

- `make test-python` must exit 0 (new test file `tests/test_recipes.py` must pass)
- `make lint-python` must exit 0
- Existing `tests/test_validation_runner.py` (if present) must pass unchanged
- `data/profiles/example-php.yaml` must still load as a valid `RepoProfile` after the comment addition

---

## Definition of Done Checklist

- [ ] All 6 recipe YAML files committed under `data/profiles/recipes/`
- [ ] Each recipe YAML includes a `# Usage` comment block
- [ ] All recipe YAML entries parse as `ValidationStep` without error
- [ ] `example-php.yaml` updated with comment reference
- [ ] `docs/DEVELOPER_GUIDE.md` updated with "Validation Recipes" table
- [ ] `tests/test_recipes.py` written and all assertions pass
- [ ] `make verify` exits 0

---

## Production Readiness Checklist

- [ ] Recipe `timeout_sec` values reviewed against realistic CI environments (slow Maven builds may need 600+)
- [ ] Each recipe command uses `--no-interaction` / `-B` / `--no-header` / `--no-transfer-progress` flags to prevent prompts blocking the agent subprocess
- [ ] Recipe comments note any required environment setup (PATH, JAVA_HOME, etc.)
- [ ] No recipe introduces a shell injection risk (no user-controlled interpolation in commands)

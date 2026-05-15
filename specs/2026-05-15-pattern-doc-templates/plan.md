# Implementation Plan: Pattern Doc Templates

**Ref:** `requirements.md` (same directory)

---

## Step 1 — Create `docs/pattern-templates/dependency-upgrade.md`

Content outline:

```markdown
# Template: Dependency Upgrade

**Purpose:** Find all outdated, pinned, or known-vulnerable dependency declarations
and produce tasks to upgrade them to current stable versions.

## When to Use

- You have received a Dependabot alert or security advisory.
- Your lock file is > 6 months old and no automated upgrades run.
- You are migrating a project to a new language runtime version and need to
  update dependencies that only support the old version.

## Suggested `analysis_guidance`

Paste one of the variants below into the `analysis_guidance` field:

**Python (pip / poetry / uv):**
```
Scan pyproject.toml, requirements*.txt, and Pipfile for pinned or constrained
dependency versions. For each dependency, check whether the pinned version is
more than one major release behind the current stable version. Create one
backlog task per outdated package. Each task should include: the current pinned
version, the recommended target version, and any known breaking changes between
the two versions. Exclude dev-only dependencies unless they affect CI or type
checking.
```

**JavaScript / TypeScript (npm / pnpm / yarn):**
```
Scan package.json for dependencies and devDependencies that are pinned to exact
versions or constrained behind a minor/major version. Flag any package with a
known security advisory (check the package name against common CVE patterns).
Create one task per outdated or vulnerable package. Include the semver bump
type (patch / minor / major) and any peer dependency implications.
```

**Java (Maven):**
```
Scan pom.xml for dependency version declarations. Identify any dependency more
than one major version behind the current stable release. Note Spring Boot and
Spring Framework versions explicitly; they often require coordinated upgrades.
Create one task per outdated group:artifactId, with the current version, target
version, and migration guide URL if available.
```

## Scope Guidance

- Narrow to a single `requirements/*.txt` file: append "Focus only on
  `requirements/prod.txt`; skip test and dev requirement files."
- Exclude a specific package: append "Do not create tasks for the `numpy`
  package; it is version-pinned intentionally."

## Example Profile YAML Snippet

```yaml
# StoredRepo analysis_guidance field (set in dashboard or via API PATCH)
# analysis_guidance: |
#   Scan pyproject.toml for dependency versions more than one major release
#   behind current stable. One task per outdated package.

validation_steps:
  - id: pytest
    command: python -m pytest tests/ -x --tb=short -q --no-header
    timeout_sec: 300
```

## Definition of Done for the Agent

A successful worker PR should:
- Change only the version specifier in the manifest file (pyproject.toml,
  package.json, pom.xml)
- Not touch application source code unless the library's upgrade guide requires it
- Include a one-line PR description referencing the old and new versions

## Caveats

- Do not ask the agent to upgrade packages that require coordinated changes across
  many files in one task. Break those into separate tasks.
- Lock file regeneration (`poetry lock`, `npm install`) must be a separate manual
  step; the agent edits the manifest, not the lock file.
- For security-critical upgrades (auth libraries, crypto), set
  `human_loop.publish_mode: draft_pr` so a human reviews before merge.
```

---

## Step 2 — Create `docs/pattern-templates/test-framework-migration.md`

Content outline:

```markdown
# Template: Test Framework Migration

**Purpose:** Find all test files using a legacy testing framework and produce
tasks to migrate them to the project's target framework.

## When to Use

- You are migrating from unittest to pytest, from Mocha/Jasmine to Vitest,
  or from JUnit 4 to JUnit 5.
- You have mixed test frameworks in the same repo and want to standardise.
- Your legacy tests use a removed or deprecated assertion API.

## Suggested `analysis_guidance`

**Python — unittest → pytest:**
```
Find all test files that use `unittest.TestCase` subclasses. For each file,
create a backlog task to migrate the test class to plain pytest functions:
remove the class, replace `self.assertEqual` with `assert ==`, replace
`self.assertRaises` with `pytest.raises`, and remove `if __name__ == "__main__":
unittest.main()` blocks. Keep fixture setup in `conftest.py`. One task per
test file.
```

**JavaScript — Mocha/Jest → Vitest:**
```
Find all test files that import from `mocha`, `chai`, or use Jest globals
(`describe`, `it`, `expect` from `@jest/globals`). Create one task per file
to migrate to Vitest: replace `require('chai').expect` with `import { expect }
from 'vitest'`, replace `require('mocha')` imports, and update
`jest.fn()` → `vi.fn()`, `jest.spyOn` → `vi.spyOn`. Remove jest.config.js
references in the same task.
```

**Java — JUnit 4 → JUnit 5:**
```
Find all test files importing `org.junit.Test` (JUnit 4) rather than
`org.junit.jupiter.api.Test` (JUnit 5). Create one task per test file to
migrate: replace `@RunWith` with `@ExtendWith`, replace `@Before`/`@After`
with `@BeforeEach`/`@AfterEach`, replace `@Ignore` with `@Disabled`, and
update `Assert.assertEquals` to `Assertions.assertEquals`. Update pom.xml
dependency in a separate task.
```

## Scope Guidance

- Limit to one test directory: "Focus only on `tests/unit/`; skip `tests/integration/`."
- Skip generated test files: "Exclude files matching `*_generated_test.py`."

## Example Profile YAML Snippet

```yaml
validation_steps:
  - id: pytest
    command: python -m pytest tests/ -x --tb=short -q --no-header
    timeout_sec: 300
  - id: mypy
    command: python -m mypy src/ --no-error-summary
    timeout_sec: 120
```

## Definition of Done for the Agent

A successful worker PR should:
- Produce a test file that passes with the new framework with zero changes to
  the application source code
- Import only from the new framework; no legacy framework imports remain
- Not change test logic — only the framework wrapper

## Caveats

- Custom test helpers or base classes may need manual migration first.
- Framework migration for files with complex setup/teardown chains is higher
  risk; set `gate_thresholds.max_blast_radius` lower for those tasks.
```

---

## Step 3 — Create `docs/pattern-templates/sql-safety.md`

Content outline:

```markdown
# Template: SQL Safety

**Purpose:** Find raw SQL string concatenation or interpolation that is
vulnerable to SQL injection, and replace it with parameterised queries or ORM calls.

## When to Use

- A security audit has flagged SQL injection risk.
- The codebase uses raw `cursor.execute(f"SELECT ... {var}")` or
  `"SELECT ... " + user_input` patterns.
- You are migrating from a legacy DB library (mysql_* in PHP, psycopg2 string
  format) to a safer interface (PDO, SQLAlchemy, JDBI).

## Suggested `analysis_guidance`

**Python:**
```
Find all SQL query strings that use f-strings, `.format()`, or `%`
string interpolation to embed variables directly into the query. Only include
cases where the interpolated value originates from a function parameter,
request input, or external data source (not from a hardcoded constant).
Create one task per occurrence. Each task should replace the interpolated
query with a parameterised form using the `?` or `%s` placeholder supported
by the project's DB driver, and pass the values as a separate tuple to
`cursor.execute()`. Do not change surrounding transaction logic.
```

**PHP:**
```
Find all mysql_query(), mysqli_query(), or PDO->query() calls that build the
SQL string using string concatenation (`$sql . $var` or `"... $var ..."`).
Create one task per call site. Each task should convert to a prepared
statement using PDO->prepare() and PDO->execute([$var]) or
mysqli->prepare() with bind_param(). Do not change the surrounding business
logic.
```

## Scope Guidance

- Focus on API-layer files: "Only scan files under `src/api/` and
  `src/repositories/`; skip migration scripts in `db/migrations/`."
- Exclude test fixtures: append "Skip files under `tests/fixtures/`."

## Example Profile YAML Snippet

```yaml
patterns:
  - id: sql_fstring
    description: "f-string or format() used to build SQL query."
    regex: "(execute|query)\\s*\\(\\s*f['\"]|\\+\\s*[a-zA-Z_]\\w*\\s*\\+.*SELECT"
    include_globs: ["**/*.py"]
    exclude_globs: ["**/.venv/**", "**/migrations/**"]
    severity: error
    priority: 5
    modern_equivalent: "Use parameterised queries: cursor.execute(sql, (value,))"
```

## Definition of Done for the Agent

A successful worker PR should:
- Replace every flagged query call with a parameterised equivalent
- Not change business logic or surrounding transaction management
- Not introduce new DB connection code
- Pass the existing test suite without modification

## Caveats

- Schema migration files (`alembic`, Flyway, Liquibase) often contain raw SQL
  by necessity. Always exclude them from scope.
- ORM query builders (SQLAlchemy `select()`, Django ORM `filter()`) are safe
  by construction; do not flag them.
```

---

## Step 4 — Create `docs/pattern-templates/api-modernization.md`

Content outline:

```markdown
# Template: API Modernization

**Purpose:** Replace deprecated or low-level HTTP client usage with the
project's preferred modern HTTP client and error-handling conventions.

## When to Use

- The codebase uses `urllib2`, `httplib`, Python 2-era `requests` without
  session reuse, or the deprecated `http.client` module for external calls.
- JavaScript code uses `XMLHttpRequest` or `node-fetch` v2 instead of
  native `fetch` / `axios` with interceptors.
- Java code uses `HttpURLConnection` instead of Apache HttpClient or
  Spring's `RestTemplate` / `WebClient`.
- PHP code calls `curl_*` functions ad-hoc instead of a Guzzle client.

## Suggested `analysis_guidance`

**Python — requests → httpx:**
```
Find all uses of `import requests` and `requests.get/post/put/delete` that
make HTTP calls without a reusable session object. Create one task per call
site to replace with an `httpx.Client` (sync) or `httpx.AsyncClient` (async)
instance. The client should be constructed once (via dependency injection or
a module-level singleton) and reused. Add timeout parameters
(`timeout=httpx.Timeout(10.0)`) to every call that currently has no timeout.
Do not change the business logic; only change the HTTP call and imports.
```

**JavaScript — XMLHttpRequest / node-fetch → fetch:**
```
Find all `XMLHttpRequest` usages and `require('node-fetch')` calls. Create one
task per file to replace with the native `fetch` API (Node.js 18+ / browser).
Wrap each call in a try/catch that checks `response.ok` before calling
`response.json()`. Replace callback-style error handling with async/await.
```

**PHP — raw curl → Guzzle:**
```
Find all `curl_init()` / `curl_setopt()` / `curl_exec()` call sequences.
Create one task per call site to replace with a Guzzle `Client` instance.
Use `$client->request('GET', $url, ['timeout' => 10])`. Handle
`GuzzleHttp\Exception\RequestException` in a try/catch. Remove the raw
curl calls and the `curl_close()` cleanup.
```

## Scope Guidance

- Focus on service/integration layers: "Only scan files under
  `src/integrations/` and `src/services/`."
- Skip SDK wrappers: "Exclude files under `src/vendor/` and `src/third_party/`."

## Example Profile YAML Snippet

```yaml
patterns:
  - id: raw_requests_no_session
    description: "requests.get/post used without a Session object — no connection reuse."
    regex: "requests\\.(get|post|put|delete|patch)\\s*\\("
    include_globs: ["**/*.py"]
    exclude_globs: ["**/.venv/**", "**/venv/**", "**/tests/**"]
    severity: warning
    priority: 55
    modern_equivalent: "Use httpx.Client with a shared instance and explicit timeouts."

validation_steps:
  - id: pytest
    command: python -m pytest tests/ -x --tb=short -q --no-header
    timeout_sec: 300
```

## Definition of Done for the Agent

A successful worker PR should:
- Replace the deprecated HTTP call with the project's preferred client
- Add explicit timeouts on all HTTP calls where absent
- Not change business logic, retry strategies, or auth token handling
- Pass existing tests; if a test mocks the old client, update the mock import

## Caveats

- HTTP client migrations often require updating mocks in tests. Instruct the
  agent in `modernization.principles` to update test mocks in the same PR.
- Async vs sync client choice must be consistent with the surrounding code.
  Add a note to `analysis_guidance` if the codebase is mixed async/sync.
- Auth header injection, retry policies, and proxy settings must be preserved.
  Review these manually in the PR.
```

---

## Step 5 — Create `docs/pattern-templates/README` (plain text index)

```
Pattern Doc Templates
=====================

Ready-made analysis_guidance templates for common modernization goals.
Paste the "Suggested analysis_guidance" text from the relevant template into
the analysis_guidance field in the dashboard (Patterns tab) or via API PATCH.

Templates
---------
dependency-upgrade.md         Upgrade outdated or vulnerable dependencies
test-framework-migration.md   Migrate to a modern test framework
sql-safety.md                 Replace raw SQL with parameterised queries
api-modernization.md          Replace deprecated HTTP client usage

Usage
-----
1. Open the template that matches your goal.
2. Copy the "Suggested analysis_guidance" block for your language.
3. Paste into the analysis_guidance field for your repo in the dashboard.
4. Trigger discovery. Review findings before running the Worker.
5. Optionally copy the example profile YAML snippet into your profile.
```

---

## Step 6 — Update `docs/DEVELOPER_GUIDE.md`

In the "Running Discovery" section, add:

> **Analysis Guidance Templates**
>
> Pre-written `analysis_guidance` templates for common modernization goals
> (dependency upgrades, test migrations, SQL safety, API modernization) are
> available in `docs/pattern-templates/`. Copy the relevant block into the
> `analysis_guidance` field before running discovery.

---

## Implementation Order

1. Steps 1–4 — Create all four template files (independent of each other)
2. Step 5 — Create the README index
3. Step 6 — Update developer guide

---

## Files Changed Table

| File | Type of Change |
|---|---|
| `docs/pattern-templates/dependency-upgrade.md` | New |
| `docs/pattern-templates/test-framework-migration.md` | New |
| `docs/pattern-templates/sql-safety.md` | New |
| `docs/pattern-templates/api-modernization.md` | New |
| `docs/pattern-templates/README` | New index (plain text) |
| `docs/DEVELOPER_GUIDE.md` | Add reference to templates in "Running Discovery" section |

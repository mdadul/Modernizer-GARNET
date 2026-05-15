# Implementation Plan: Profile Generator

**Ref:** `requirements.md` (same directory)

**Prerequisite features:** `language-agnostic-scanner` (presets dir must exist), `validation-recipe-library` (recipes dir must exist)

---

## Step 1 — Create `services/profile_generator.py`

```python
"""Generate a pre-populated profile YAML for a newly added repository.

Uses language detection heuristics from language_detector.py and loads
starter patterns/recipes from data/profiles/presets/ and data/profiles/recipes/.
"""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from legacy_modernizer.services.language_detector import LanguageInfo, detect_language

logger = logging.getLogger(__name__)

# Locate the data directory relative to this file's package root.
# src/legacy_modernizer/services/ → up 3 levels → project root → data/profiles/
_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data" / "profiles"


_LANG_PRINCIPLES: dict[str, list[str]] = {
    "python": [
        "Prefer explicit types and narrow exception handling over silent failures.",
        "Use dataclasses or Pydantic models instead of plain dicts for structured data.",
        "Follow PEP 8 and enforce with ruff; add type annotations on new/changed code.",
    ],
    "php": [
        "Match existing project patterns (namespaces, autoloading) when visible in context.",
        "Prefer small, reviewable diffs: change only what is needed for the finding.",
        "Use attributes only if the repo already uses PHP 8 attributes.",
    ],
    "javascript": [
        "Prefer const over let; avoid var entirely.",
        "Use async/await over callback patterns for new async code.",
        "Enforce ESLint rules before opening a PR.",
    ],
    "typescript": [
        "Prefer strict TypeScript (noImplicitAny, strictNullChecks).",
        "Avoid `any`; use `unknown` when the type is genuinely unknown.",
        "Enforce ESLint + tsc --noEmit in CI.",
    ],
    "java": [
        "Use SLF4J + Logback for logging; remove System.out.println.",
        "Parameterise all generics; enable -Xlint:unchecked in Maven.",
        "Prefer constructor injection over field injection for testability.",
    ],
}

_DEFAULT_PRINCIPLES = [
    "Prefer explicit types and clear error handling over silent failures.",
    "Prefer dependency injection over global state when touching new code.",
]


def _load_preset_patterns(language: str) -> list[dict[str, Any]]:
    """Load PatternSpec dicts from data/profiles/presets/{language}.yaml."""
    preset_path = _DATA_ROOT / "presets" / f"{language}.yaml"
    if not preset_path.exists():
        return []
    try:
        data = yaml.safe_load(preset_path.read_text(encoding="utf-8")) or {}
        return data.get("patterns") or []
    except Exception as exc:
        logger.warning("profile_generator: failed to load preset %s: %s", preset_path, exc)
        return []


def _load_default_recipe(language: str) -> list[dict[str, Any]]:
    """Load the first validation recipe for the given language."""
    recipes_dir = _DATA_ROOT / "recipes"
    if not recipes_dir.is_dir():
        return []
    # Pick files matching {language}-*.yaml, sorted for determinism.
    candidates = sorted(recipes_dir.glob(f"{language}-*.yaml"))
    if not candidates:
        return []
    try:
        data = yaml.safe_load(candidates[0].read_text(encoding="utf-8")) or {}
        return data.get("validation_steps") or []
    except Exception as exc:
        logger.warning("profile_generator: failed to load recipe %s: %s", candidates[0], exc)
        return []


def _modernization_block(info: LanguageInfo) -> dict[str, Any]:
    """Build a language-appropriate modernization config block."""
    block: dict[str, Any] = {
        "framework": info.framework_hint or "",
        "principles": _LANG_PRINCIPLES.get(info.name, _DEFAULT_PRINCIPLES),
    }
    if info.name == "php":
        block["target_php"] = info.version_hint or "8.2"
        block["infer_runtime_from_composer"] = True
        block["enforce_strict_types"] = False
    return block


def generate_profile(repo_root: Path, display_name: str) -> str:
    """Return a YAML string for a pre-populated RepoProfile.

    Args:
        repo_root: Absolute path to the repository on disk.
        display_name: Human-readable name for the profile's `name:` field.

    Returns:
        YAML string. Always returns a valid (possibly minimal) profile.
    """
    info: LanguageInfo
    try:
        info = detect_language(repo_root)
    except Exception as exc:
        logger.warning("profile_generator: language detection failed: %s", exc)
        info = LanguageInfo(name="unknown", confidence="low")

    patterns = _load_preset_patterns(info.name)
    validation_steps = _load_default_recipe(info.name)
    modernization = _modernization_block(info)

    profile: dict[str, Any] = {
        "name": display_name,
        "language": info.name,
    }
    if info.name != "auto":
        profile["language_detection"] = {"auto_detect": True, "override_language": info.name}

    if patterns:
        profile["patterns"] = patterns

    if validation_steps:
        profile["validation_steps"] = validation_steps

    profile["modernization"] = modernization

    profile["github"] = {"base_branch": "main", "pr_labels": ["automated", "legacy-modernizer"]}
    profile["policies"] = {"tasks_per_invocation": 1, "dry_run": False}

    # Trailing comment with generation metadata (appended as YAML comment manually)
    header = (
        f"# Generated by profile_generator on {date.today().isoformat()}\n"
        f"# Language detected: {info.name} "
        f"(confidence: {info.confidence}"
        + (f", framework: {info.framework_hint}" if info.framework_hint else "")
        + ")\n"
        "# Review patterns and validation_steps before running discovery.\n\n"
    )

    body = yaml.dump(profile, sort_keys=False, allow_unicode=True, default_flow_style=False)
    return header + body
```

---

## Step 2 — Update `api/routes/repos.py`

After the `create_manual_repo` call, attempt profile generation:

```python
from legacy_modernizer.services.profile_generator import generate_profile

@router.post("/repos")
def create_repo(body: StoredRepoCreate) -> dict[str, Any]:
    result = repo_service.create_manual_repo(body)
    repo_root = Path(body.local_path).resolve() if getattr(body, "local_path", None) else None
    if repo_root and repo_root.is_dir():
        try:
            result["suggested_profile_yaml"] = generate_profile(repo_root, body.display_name)
        except Exception:
            logger.warning("profile_generator: skipping for %s", body.display_name, exc_info=True)
    return result
```

Confirm `StoredRepoCreate` in `schemas/repo.py` exposes a `local_path` field (it should already; if not, add `local_path: str = ""` with a note it is optional).

---

## Step 3 — Update `services/clone_jobs.py`

After a clone job succeeds, run `generate_profile`:

```python
from legacy_modernizer.services.profile_generator import generate_profile

# Inside the clone job completion handler (after git clone succeeds):
try:
    job.suggested_profile_yaml = generate_profile(
        Path(job.local_path), job.display_name or job.github_url.split("/")[-1]
    )
except Exception:
    logger.warning("profile_generator: failed for clone job %s", job.id, exc_info=True)
    job.suggested_profile_yaml = ""
```

Add `suggested_profile_yaml: str = ""` to the `CloneJob` dataclass/model.

Update `GET /api/dashboard/clone-jobs/{job_id}` response to include `suggested_profile_yaml` from `job.suggested_profile_yaml`.

---

## Step 4 — Update `schemas/repo.py` (if needed)

Verify `StoredRepoCreate` has `local_path: str`. If absent, add:

```python
class StoredRepoCreate(BaseModel):
    display_name: str
    local_path: str = ""
    # ... existing fields
```

---

## Step 5 — Write tests in `tests/test_profile_generator.py`

Structure: use `tmp_path` pytest fixture; create minimal config files (e.g., `pyproject.toml`) to trigger language detection; assert generated YAML parses as a valid `RepoProfile`.

---

## Implementation Order

1. Step 1 — `profile_generator.py` (no API changes yet; safe to write and test in isolation)
2. Step 4 — Verify `StoredRepoCreate.local_path` exists
3. Step 2 — Update `repos.py` endpoint
4. Step 3 — Update `clone_jobs.py`
5. Step 5 — Tests

---

## Files Changed Table

| File | Type of Change |
|---|---|
| `src/legacy_modernizer/services/profile_generator.py` | New module |
| `src/legacy_modernizer/api/routes/repos.py` | Add `suggested_profile_yaml` to `create_repo` response |
| `src/legacy_modernizer/services/clone_jobs.py` | Call `generate_profile` on success; add field to `CloneJob` |
| `src/legacy_modernizer/schemas/repo.py` | Verify/add `local_path: str = ""` to `StoredRepoCreate` |
| `tests/test_profile_generator.py` | New test file |

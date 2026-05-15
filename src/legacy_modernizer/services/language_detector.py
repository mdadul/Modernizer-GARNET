"""Auto-detect repository primary language from config files and file extensions."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_SKIP_DIRS = frozenset([
    ".git", "node_modules", "__pycache__", "dist", "build", ".venv",
    "venv", "vendor", ".next", "out", "coverage", ".mypy_cache", ".pytest_cache",
])

_EXT_TO_LANG: dict[str, str] = {
    ".php": "php",
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".java": "java",
    ".kt": "java",
    ".scala": "java",
    ".rb": "ruby",
    ".go": "go",
    ".rs": "rust",
    ".cs": "csharp",
    ".cpp": "cpp",
    ".c": "c",
}


@dataclass
class LanguageInfo:
    name: str = "unknown"
    version_hint: str = ""
    framework_hint: str = ""
    confidence: str = "low"  # "high", "medium", "low"


def _detect_from_config_files(repo_root: Path) -> LanguageInfo | None:
    """Check well-known config files to detect language with high confidence."""

    # PHP: composer.json
    composer = repo_root / "composer.json"
    if composer.exists():
        info = LanguageInfo(name="php", confidence="high")
        try:
            data = json.loads(composer.read_text(encoding="utf-8"))
            php_req = (data.get("require") or {}).get("php", "")
            if php_req:
                info.version_hint = php_req.lstrip("^~>=< ").split(" ")[0][:8]
            fw = data.get("require") or {}
            if "symfony/framework-bundle" in fw:
                info.framework_hint = "symfony"
            elif "laravel/framework" in fw:
                info.framework_hint = "laravel"
            elif "laminas/laminas-mvc" in fw:
                info.framework_hint = "laminas"
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            logger.debug("language_detector: failed to parse composer.json at %s", composer, exc_info=True)
        return info

    # JavaScript / TypeScript: package.json
    pkg = repo_root / "package.json"
    if pkg.exists():
        lang = "javascript"
        info = LanguageInfo(name=lang, confidence="high")
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
            if "typescript" in deps:
                info.name = "typescript"
            if "react" in deps or "react-dom" in deps:
                info.framework_hint = "react"
            elif "next" in deps:
                info.framework_hint = "next"
            elif "vue" in deps:
                info.framework_hint = "vue"
            elif "angular" in deps or "@angular/core" in deps:
                info.framework_hint = "angular"
            engines = data.get("engines") or {}
            info.version_hint = str(engines.get("node", ""))[:16]
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            logger.debug("language_detector: failed to parse package.json at %s", pkg, exc_info=True)
        return info

    # Python: pyproject.toml, requirements.txt, setup.py, setup.cfg, Pipfile
    for py_marker in ["pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "Pipfile"]:
        if (repo_root / py_marker).exists():
            info = LanguageInfo(name="python", confidence="high")
            pv = repo_root / ".python-version"
            if pv.exists():
                try:
                    info.version_hint = pv.read_text(encoding="utf-8").strip()[:8]
                except (OSError, UnicodeDecodeError):
                    logger.debug("language_detector: failed to read .python-version at %s", pv, exc_info=True)
            try:
                reqs_text = ""
                for rf in ["requirements.txt", "requirements/base.txt", "requirements/common.txt"]:
                    rp = repo_root / rf
                    if rp.exists():
                        reqs_text = rp.read_text(encoding="utf-8").lower()
                        break
                if not reqs_text and (repo_root / "pyproject.toml").exists():
                    reqs_text = (repo_root / "pyproject.toml").read_text(encoding="utf-8").lower()
                if "django" in reqs_text:
                    info.framework_hint = "django"
                elif "flask" in reqs_text:
                    info.framework_hint = "flask"
                elif "fastapi" in reqs_text:
                    info.framework_hint = "fastapi"
                elif "aiohttp" in reqs_text:
                    info.framework_hint = "aiohttp"
            except (OSError, UnicodeDecodeError):
                logger.debug("language_detector: failed to read requirements/pyproject files under %s", repo_root, exc_info=True)
            return info

    # Java / Kotlin / Scala: pom.xml, build.gradle
    for java_marker in ["pom.xml", "build.gradle", "build.gradle.kts"]:
        if (repo_root / java_marker).exists():
            return LanguageInfo(name="java", confidence="high")

    # Rust
    if (repo_root / "Cargo.toml").exists():
        return LanguageInfo(name="rust", confidence="high")

    # Go
    if (repo_root / "go.mod").exists():
        return LanguageInfo(name="go", confidence="high")

    # Ruby
    if (repo_root / "Gemfile").exists():
        return LanguageInfo(name="ruby", confidence="high")

    return None


def _detect_from_extensions(repo_root: Path, max_files: int = 600) -> LanguageInfo:
    """Fall back to counting file extensions across the repo tree."""
    counts: dict[str, int] = {}
    seen = 0
    try:
        for p in repo_root.rglob("*"):
            if seen >= max_files:
                break
            if any(part in _SKIP_DIRS for part in p.parts):
                continue
            if p.is_file():
                lang = _EXT_TO_LANG.get(p.suffix.lower())
                if lang:
                    counts[lang] = counts.get(lang, 0) + 1
                    seen += 1
    except OSError:
        logger.debug("language_detector: failed to walk repo tree at %s", repo_root, exc_info=True)
    if not counts:
        return LanguageInfo(name="unknown", confidence="low")
    top_lang = max(counts, key=lambda k: counts[k])
    return LanguageInfo(name=top_lang, confidence="medium")


def detect_language(repo_root: Path) -> LanguageInfo:
    """Detect the primary language of the repository."""
    root = Path(repo_root).resolve()
    info = _detect_from_config_files(root)
    if info is not None:
        logger.debug(
            "language_detector: %s (config-based, confidence=%s, framework=%s)",
            info.name, info.confidence, info.framework_hint or "none",
        )
        return info
    info = _detect_from_extensions(root)
    logger.debug(
        "language_detector: %s (extension-based, confidence=%s)", info.name, info.confidence
    )
    return info


def resolve_language(profile_language: str, auto_detect: bool, repo_root: Path) -> str:
    """Resolve effective language: profile override > auto-detect > 'unknown'.

    Args:
        profile_language: Value of profile.language (e.g. "php", "auto", "").
        auto_detect: Value of profile.language_detection.auto_detect.
        repo_root: Repository root path for detection.
    """
    lang = (profile_language or "").strip().lower()
    if lang and lang != "auto":
        return lang
    if auto_detect:
        detected = detect_language(repo_root)
        return detected.name
    return "unknown"

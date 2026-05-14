"""Best-effort runtime / platform hints from repo files (e.g. composer.json)."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)


def composer_php_hint(repo_root: Path, relative_path: str = "composer.json") -> str:
    """Return a short human string if composer.json declares PHP platform or require.php."""
    path = (repo_root / relative_path).resolve()
    if repo_root not in path.parents and path != repo_root:
        return ""
    if not path.is_file():
        return ""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")[:120_000]
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError) as e:
        logger.debug("composer parse skip: %s", e)
        return ""

    req = data.get("require") or {}
    php_ver = req.get("php")
    if isinstance(php_ver, str) and php_ver.strip():
        return f"composer require.php: {php_ver.strip()}"

    config = data.get("config") or {}
    platform = config.get("platform") or {}
    plat_php = platform.get("php")
    if isinstance(plat_php, str) and plat_php.strip():
        return f"composer config.platform.php: {plat_php.strip()}"

    return ""


def extract_declared_php_version(hint: str) -> str | None:
    """Pull a coarse version token like 8.2 from a composer hint string."""
    if not hint:
        return None
    m = re.search(r"(\d+\.\d+)", hint)
    return m.group(1) if m else None

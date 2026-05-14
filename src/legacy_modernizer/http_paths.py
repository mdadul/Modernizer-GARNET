"""Shared path resolution for HTTP surfaces (CLI server + dashboard API)."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import HTTPException


def workspace_root() -> Path | None:
    raw = (os.environ.get("MODERNIZER_WEB_ROOT") or "").strip()
    if not raw:
        return None
    return Path(raw).expanduser().resolve()


def resolve_allowed_path(raw: str, *, must_exist: bool, is_dir: bool | None = None) -> Path:
    """Resolve a path; optionally require it under MODERNIZER_WEB_ROOT."""
    p = Path(raw).expanduser().resolve()
    base = workspace_root()
    if base is not None:
        try:
            p.relative_to(base)
        except ValueError as e:
            raise HTTPException(
                status_code=403,
                detail=f"Path must be under MODERNIZER_WEB_ROOT ({base}): {raw!r}",
            ) from e
    if must_exist and not p.exists():
        raise HTTPException(status_code=400, detail=f"Path does not exist: {p}")
    if is_dir is True and not p.is_dir():
        raise HTTPException(status_code=400, detail=f"Not a directory: {p}")
    if is_dir is False and p.exists() and not p.is_file():
        raise HTTPException(status_code=400, detail=f"Not a file: {p}")
    return p


def optional_allowed_path(raw: str | None) -> Path | None:
    if raw is None or not str(raw).strip():
        return None
    return resolve_allowed_path(raw.strip(), must_exist=False)

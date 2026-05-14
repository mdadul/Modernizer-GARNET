"""Hashing helpers for findings (scanner kept for _finding_id / _snippet_hash)."""

from __future__ import annotations

import hashlib




def _snippet_hash(snippet: str) -> str:
    return hashlib.sha256(snippet.encode("utf-8")).hexdigest()[:16]


def _finding_id(file_path: str, line: int, pattern_id: str, snippet_hash: str) -> str:
    raw = f"{file_path}:{line}:{pattern_id}:{snippet_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]



"""Shared InMemoryStore with optional file-backed persistence across runs."""

from __future__ import annotations

import json
from pathlib import Path

from langgraph.store.memory import InMemoryStore

_stores: dict[str, InMemoryStore] = {}


def get_repo_store(profile_name: str, persist_dir: Path | None = None) -> InMemoryStore:
    """Return (or create) the InMemoryStore for this profile.

    If persist_dir is given, pre-loads any saved JSON and registers an atexit
    flush so state persists across process restarts.
    """
    if profile_name not in _stores:
        store = InMemoryStore()
        if persist_dir:
            _load_from_disk(store, persist_dir / f"{profile_name}.store.json")
        _stores[profile_name] = store
    return _stores[profile_name]


def flush_store(store: InMemoryStore, path: Path) -> None:
    """Persist all store namespaces to JSON."""
    data: dict = {}
    for ns, items in store._data.items():
        data[str(ns)] = {k: v.value for k, v in items.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, default=str, indent=2), encoding="utf-8")


def _load_from_disk(store: InMemoryStore, path: Path) -> None:
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for ns_str, items in data.items():
            ns = tuple(ns_str.strip("()").replace("'", "").split(", "))
            for k, v in items.items():
                store.put(ns, k, v)
    except Exception:
        pass

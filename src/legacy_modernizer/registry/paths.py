"""Resolve registry paths relative to the registry file location."""

from __future__ import annotations

from pathlib import Path

from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.registry.models import RegistryRepoEntry


def resolve_repo_entry(registry_path: Path, entry: RegistryRepoEntry) -> tuple[Path, RepoProfile]:
    base = registry_path.expanduser().resolve().parent
    prof_path = Path(entry.profile)
    profile_path = prof_path if prof_path.is_absolute() else (base / prof_path).resolve()
    root_path = Path(entry.repo_root)
    repo_root = root_path if root_path.is_absolute() else (base / root_path).resolve()
    return repo_root, RepoProfile.load(profile_path)


def governance_output_path(registry_path: Path, entry: RegistryRepoEntry) -> Path:
    if entry.governance_output.strip():
        out = Path(entry.governance_output)
    else:
        out = Path("data") / "governance" / f"{entry.id}.md"
    if out.is_absolute():
        return out
    return (registry_path.parent / out).resolve()

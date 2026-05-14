"""Registry path resolution."""

from __future__ import annotations

from pathlib import Path

import yaml

from legacy_modernizer.registry import RegistryFile, resolve_repo_entry


def test_resolve_repo_entry_relative_paths(tmp_path: Path) -> None:
    reg = tmp_path / "sub" / "registry.yaml"
    reg.parent.mkdir(parents=True)
    prof = tmp_path / "sub" / "profiles" / "p.yaml"
    prof.parent.mkdir(parents=True)
    prof.write_text(
        yaml.dump(
            {
                "name": "t",
                "language": "php",
                "patterns": [{"id": "p", "regex": "x", "priority": 1}],
            }
        ),
        encoding="utf-8",
    )
    root = tmp_path / "sub" / "checkout"
    root.mkdir(parents=True)
    reg.write_text(
        yaml.dump(
            {
                "version": 1,
                "repos": [
                    {
                        "id": "r1",
                        "enabled": True,
                        "repo_root": "checkout",
                        "profile": "profiles/p.yaml",
                        "pattern_docs": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = RegistryFile.load(reg)
    rr, p = resolve_repo_entry(reg, loaded.repos[0])
    assert rr == root.resolve()
    assert p.name == "t"



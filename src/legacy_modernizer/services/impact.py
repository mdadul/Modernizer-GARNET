"""Ripgrep-based impact / caller discovery."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

from legacy_modernizer.backlog.models import BacklogTask, Finding
from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)


class ImpactResult:
    def __init__(
        self,
        callers: list[str],
        blast_radius: int,
        critical_path: bool,
        raw_output: str,
    ) -> None:
        self.callers = callers
        self.blast_radius = blast_radius
        self.critical_path = critical_path
        self.raw_output = raw_output


def _keyword_critical(finding: Finding, keywords: list[str]) -> bool:
    blob = (finding.file_path + " " + finding.snippet).lower()
    return any(k.lower() in blob for k in keywords)


def run_impact(repo_root: Path, profile: RepoProfile, finding: Finding) -> ImpactResult:
    """Run profile impact recipes; fall back to keyword-only if rg missing."""
    rg = shutil.which("rg")
    callers: list[str] = []
    raw_parts: list[str] = []

    if rg and profile.impact_recipes:
        for recipe in profile.impact_recipes:
            cmd = [rg, "--no-heading", "--line-number", *recipe.rg_args, str(repo_root)]
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                )
                raw_parts.append(proc.stdout + proc.stderr)
                for line in proc.stdout.splitlines()[:200]:
                    callers.append(line.strip())
            except (subprocess.TimeoutExpired, OSError) as e:
                logger.warning("impact recipe %s failed: %s", recipe.id, e)

    blast = len(callers) if callers else min(1 + len(finding.snippet) // 40, 50)
    critical = _keyword_critical(finding, profile.gate_thresholds.critical_path_keywords)
    return ImpactResult(
        callers=callers[:500],
        blast_radius=blast,
        critical_path=critical,
        raw_output="\n".join(raw_parts)[:8000],
    )


def impact_for_task(repo_root: Path, profile: RepoProfile, task: BacklogTask) -> ImpactResult:
    if not task.findings:
        return ImpactResult([], 0, False, "")
    return run_impact(repo_root, profile, task.findings[0])

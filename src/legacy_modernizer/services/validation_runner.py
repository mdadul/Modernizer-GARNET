"""Profile validation shell steps."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)


class ValidationOutcome:
    def __init__(self, step_id: str, ok: bool, stdout: str, stderr: str, returncode: int) -> None:
        self.step_id = step_id
        self.ok = ok
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def run_validations(repo_root: Path, profile: RepoProfile) -> list[ValidationOutcome]:
    results: list[ValidationOutcome] = []
    for step in profile.validation_steps:
        try:
            proc = subprocess.run(
                step.command,
                shell=True,
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=step.timeout_sec,
                check=False,
            )
            ok = proc.returncode == 0
            results.append(
                ValidationOutcome(
                    step.id,
                    ok,
                    proc.stdout[-8000:],
                    proc.stderr[-8000:],
                    proc.returncode,
                )
            )
            if not ok:
                logger.warning("validation step %s failed rc=%s", step.id, proc.returncode)
        except subprocess.TimeoutExpired:
            results.append(
                ValidationOutcome(step.id, False, "", "timeout", -1),
            )
    return results

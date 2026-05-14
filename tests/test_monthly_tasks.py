"""Monthly metadata and caps on discover → backlog tasks."""

from __future__ import annotations

from legacy_modernizer.backlog.models import Finding
from legacy_modernizer.profile import RepoProfile
from legacy_modernizer.services.prioritizer import findings_to_tasks


def test_findings_to_tasks_caps_and_month_meta() -> None:
    prof = RepoProfile.model_validate(
        {
            "name": "stub",
            "language": "php",
            "patterns": [
                {"id": "high", "regex": "a", "priority": 1},
                {"id": "low", "regex": "b", "priority": 99},
            ],
        }
    )
    findings = [
        Finding(
            id="1",
            file_path="a.php",
            line=1,
            pattern_id="high",
            snippet="s",
            snippet_hash="h1",
        ),
        Finding(
            id="2",
            file_path="a.php",
            line=2,
            pattern_id="high",
            snippet="t",
            snippet_hash="h2",
        ),
        Finding(
            id="3",
            file_path="a.php",
            line=3,
            pattern_id="low",
            snippet="u",
            snippet_hash="h3",
        ),
    ]
    tasks = findings_to_tasks(findings, prof, collection_month="2026-04", max_new_tasks=2)
    assert len(tasks) == 2
    assert all(t.meta.get("collection_month") == "2026-04" for t in tasks)
    assert {t.task_id for t in tasks} == {"1", "2"}


def test_findings_to_tasks_week_and_month_meta() -> None:
    prof = RepoProfile.model_validate(
        {
            "name": "stub",
            "language": "php",
            "patterns": [{"id": "high", "regex": "a", "priority": 1}],
        }
    )
    findings = [
        Finding(
            id="1",
            file_path="a.php",
            line=1,
            pattern_id="high",
            snippet="s",
            snippet_hash="h1",
        ),
    ]
    tasks = findings_to_tasks(
        findings,
        prof,
        collection_month="2026-05",
        collection_week="2026-W20",
    )
    assert tasks[0].meta.get("collection_month") == "2026-05"
    assert tasks[0].meta.get("target_week") == "2026-W20"

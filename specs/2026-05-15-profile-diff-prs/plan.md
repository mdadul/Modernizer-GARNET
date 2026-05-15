# Profile Diff PRs — Implementation Plan

**Reference:** `specs/2026-05-15-profile-diff-prs/requirements.md`

---

## Step 1 — Add `DiscoveryRunRecord` and extend `SubagentConfig`

### 1a. `backlog/models.py`

Append below `WorkerRunRecord`:

```python
class DiscoveryRunRecord(BaseModel):
    type: Literal["discovery_run"] = "discovery_run"
    run_id: str
    started_at: str                    # ISO-8601 UTC
    finding_counts: dict[str, int]     # pattern_id -> count (empty if no patterns scanned)
    total_findings: int = 0
```

### 1b. `profile.py` — `SubagentConfig`

```python
class SubagentConfig(BaseModel):
    ...
    profile_diff_prs_enabled: bool = False
    """When True, open a PR on the profile repo for patterns with near-zero findings."""
    profile_diff_prs_threshold: int = 0
    """Finding count at or below which a single discovery run is treated as 'near zero'."""
    profile_diff_prs_consecutive_runs: int = 3
    """Number of consecutive near-zero discovery runs before a profile-diff PR is opened."""
    profile_diff_prs_profile_repo: str = ""
    """owner/repo of the profile config repository where the PR will be opened."""
    profile_diff_prs_base_branch: str = "main"
    """Base branch in the profile repo for the diff PR."""
```

---

## Step 2 — Extend `JsonBacklogStore.append_run` in `backlog/json_store.py`

```python
from legacy_modernizer.backlog.models import (
    BacklogEnvelope,
    BacklogTask,
    DiscoveryRunRecord,
    WorkerRunRecord,
)

RunRecord = WorkerRunRecord | DiscoveryRunRecord

def append_run(self, record: RunRecord) -> None:
    if self.runs_path is None:
        return
    self.runs_path.parent.mkdir(parents=True, exist_ok=True)
    line = record.model_dump_json() + "\n"
    with self.runs_path.open("a", encoding="utf-8") as f:
        f.write(line)
```

If the `NodeRunLog` type from the structured-run-logging feature is also present, use
`WorkerRunRecord | NodeRunLog | DiscoveryRunRecord` as the union.

---

## Step 3 — Thread `DiscoveryRunRecord` appending into `graphs/discovery.py`

Locate `run_discover` (or the `_merge_write` node). After writing the backlog envelope,
construct and append a `DiscoveryRunRecord`:

```python
import uuid
from datetime import UTC, datetime
from legacy_modernizer.backlog.models import DiscoveryRunRecord

def _merge_write_node(state: dict) -> dict:
    # ... existing merge logic ...

    # Build per-pattern finding counts from the findings produced by _pattern_scan_node
    finding_counts: dict[str, int] = {}
    for finding in state.get("findings", []):
        pid = finding.pattern_id or ""
        if pid:
            finding_counts[pid] = finding_counts.get(pid, 0) + 1

    rec = DiscoveryRunRecord(
        run_id=state.get("run_id") or uuid.uuid4().hex,
        started_at=state.get("started_at") or datetime.now(UTC).isoformat(),
        finding_counts=finding_counts,
        total_findings=len(state.get("findings", [])),
    )
    store.append_run(rec)   # store is the JsonBacklogStore passed into run_discover

    return {**state, "discovery_run_record": rec}
```

Ensure `run_discover` initialises `state["run_id"]` and `state["started_at"]` at entry
(already present on the worker side; add symmetric logic to the discovery graph).

---

## Step 4 — Create `services/stale_pattern_detector.py`

```python
"""Detect patterns with near-zero findings across consecutive discovery runs."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from legacy_modernizer.backlog.models import DiscoveryRunRecord

logger = logging.getLogger(__name__)


def detect_stale_patterns(
    runs_path: Path,
    threshold_count: int = 0,
    consecutive_runs: int = 3,
) -> list[str]:
    """Return pattern IDs stale for the last `consecutive_runs` discovery cycles."""
    if not runs_path.exists() or consecutive_runs < 1:
        return []

    records: list[DiscoveryRunRecord] = []
    for line in runs_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if obj.get("type") == "discovery_run":
                records.append(DiscoveryRunRecord.model_validate(obj))
        except Exception:  # noqa: BLE001
            continue

    if len(records) < consecutive_runs:
        return []

    records.sort(key=lambda r: r.started_at)
    recent = records[-consecutive_runs:]

    # Collect all pattern IDs that appeared in ANY of the recent records
    all_ids: set[str] = set()
    for rec in recent:
        all_ids.update(rec.finding_counts.keys())

    stale: list[str] = []
    for pid in sorted(all_ids):
        counts = [rec.finding_counts.get(pid, 0) for rec in recent]
        if all(c <= threshold_count for c in counts):
            logger.info(
                "stale_pattern_detector: pattern %r has counts %s over last %d runs",
                pid, counts, consecutive_runs,
            )
            stale.append(pid)

    return stale
```

---

## Step 5 — Create `services/profile_diff_pr.py`

```python
"""Open a GitHub PR on the profile repo proposing updates for stale patterns."""

from __future__ import annotations

import logging
import subprocess
from datetime import UTC, datetime

from legacy_modernizer.graphs.llm_utils import invoke_llm_text
from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)

_SYSTEM = (
    "You are an assistant that writes clear, concise GitHub PR descriptions for "
    "AI platform configuration changes. Be factual, not alarming."
)

_BODY_TEMPLATE = """\
## Stale Pattern Alert — Auto-generated by Legacy Modernizer (GARNET)

**Date:** {date}
**Repository monitored:** {monitored_repo}

### Patterns with near-zero findings

The following patterns produced ≤ {threshold} findings for {consecutive} consecutive
discovery runs. They may be fully migrated, or the regex may no longer match the current
codebase.

{pattern_table}

### Suggested actions

{llm_prose}

### Evidence

Counts from the last {consecutive} discovery runs (0 = no findings in that run):

{evidence_table}

---
*Opened automatically by the `profile-diff-prs` feature. Close without merge if the
pattern is intentionally kept. Merge to acknowledge and update the profile.*
"""


def _pattern_table(stale_ids: list[str]) -> str:
    lines = ["| Pattern ID | Action |", "|---|---|"]
    for pid in stale_ids:
        lines.append(f"| `{pid}` | Review: retire, update regex, or remove from guidance |")
    return "\n".join(lines)


def _evidence_table(stale_ids: list[str], counts_per_pattern: dict[str, list[int]]) -> str:
    header = "| Pattern ID | " + " | ".join(f"Run -{i}" for i in range(len(next(iter(counts_per_pattern.values()), [])), 0, -1)) + " |"
    sep = "|---|" + "---|" * len(next(iter(counts_per_pattern.values()), []))
    rows = [header, sep]
    for pid in stale_ids:
        counts = counts_per_pattern.get(pid, [])
        rows.append("| `" + pid + "` | " + " | ".join(str(c) for c in counts) + " |")
    return "\n".join(rows)


def open_profile_diff_pr(
    profile: RepoProfile,
    stale_ids: list[str],
    analysis_guidance: str = "",
    counts_per_pattern: dict[str, list[int]] | None = None,
    *,
    dry_run: bool = False,
) -> str | None:
    cfg = profile.subagents
    profile_repo = cfg.profile_diff_prs_profile_repo.strip()
    if not profile_repo:
        raise ValueError(
            "profile_diff_prs_profile_repo must be set (owner/repo) to open diff PRs."
        )

    prose_prompt = (
        f"The following legacy-code patterns have had near-zero matches for "
        f"{cfg.profile_diff_prs_consecutive_runs} consecutive discovery runs: "
        f"{', '.join(stale_ids)}. "
        f"Analysis guidance context: {analysis_guidance[:500]}. "
        "Write 2-3 short bullet actions the operator should take to update the profile."
    )
    if dry_run:
        llm_prose = "(dry run — no LLM call)"
    else:
        llm_prose = invoke_llm_text(profile, prose_prompt, system_prompt=_SYSTEM)

    pat_table = _pattern_table(stale_ids)
    ev_table = _evidence_table(stale_ids, counts_per_pattern or {})
    body = _BODY_TEMPLATE.format(
        date=datetime.now(UTC).date().isoformat(),
        monitored_repo=profile.name,
        threshold=cfg.profile_diff_prs_threshold,
        consecutive=cfg.profile_diff_prs_consecutive_runs,
        pattern_table=pat_table,
        llm_prose=llm_prose,
        evidence_table=ev_table,
    )
    title = f"chore(profile): review stale patterns in {profile.name} [{datetime.now(UTC).date()}]"

    if dry_run:
        logger.info("profile_diff_pr DRY RUN — would open PR:\n%s\n\n%s", title, body)
        return None

    cmd = [
        "gh", "pr", "create",
        "--repo", profile_repo,
        "--base", cfg.profile_diff_prs_base_branch,
        "--title", title,
        "--body", body,
        "--label", "automated,stale-pattern",
    ]
    logger.info("profile_diff_pr: running gh pr create on %s", profile_repo)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(
            f"gh pr create failed (exit {proc.returncode}): {proc.stderr[:1000]}"
        )
    pr_url = proc.stdout.strip()
    logger.info("profile_diff_pr opened: %s", pr_url)
    return pr_url
```

---

## Step 6 — Integration in `graphs/discovery.py`

After the `merge_write` step in `run_discover`:

```python
from legacy_modernizer.services.stale_pattern_detector import detect_stale_patterns
from legacy_modernizer.services.profile_diff_pr import open_profile_diff_pr

# After store.append_run(discovery_rec):
if profile.subagents.profile_diff_prs_enabled and not dry_run:
    stale = detect_stale_patterns(
        runs_path,
        threshold_count=profile.subagents.profile_diff_prs_threshold,
        consecutive_runs=profile.subagents.profile_diff_prs_consecutive_runs,
    )
    if stale:
        # Build counts_per_pattern for the PR body evidence table
        counts_per_pattern = _build_counts_per_pattern(
            runs_path,
            stale,
            n=profile.subagents.profile_diff_prs_consecutive_runs,
        )
        pr_url = open_profile_diff_pr(
            profile,
            stale,
            analysis_guidance=analysis_guidance,
            counts_per_pattern=counts_per_pattern,
            dry_run=dry_run,
        )
        state["profile_diff_pr_url"] = pr_url
```

`_build_counts_per_pattern` is a small helper (private, in `discovery.py`) that reads the
last `n` `DiscoveryRunRecord` entries and returns `dict[pattern_id, list[int]]`.

The PR URL is added to the final `summary` event yielded by `iter_agent_job_events` so it
appears in the discovery job's SSE stream and in the dashboard job detail view.

---

## Implementation Order Summary

1. `backlog/models.py` — add `DiscoveryRunRecord`
2. `profile.py` — add `SubagentConfig` fields
3. `backlog/json_store.py` — extend `append_run` to accept `DiscoveryRunRecord`
4. `graphs/discovery.py` — append record, call stale detector + PR opener
5. `services/stale_pattern_detector.py` — new module
6. `services/profile_diff_pr.py` — new module
7. `tests/test_stale_pattern_detector.py` — new
8. `tests/test_profile_diff_pr.py` — new

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Modify |
| `src/legacy_modernizer/profile.py` | Modify |
| `src/legacy_modernizer/backlog/json_store.py` | Modify |
| `src/legacy_modernizer/graphs/discovery.py` | Modify |
| `src/legacy_modernizer/services/stale_pattern_detector.py` | New |
| `src/legacy_modernizer/services/profile_diff_pr.py` | New |
| `tests/test_stale_pattern_detector.py` | New |
| `tests/test_profile_diff_pr.py` | New |

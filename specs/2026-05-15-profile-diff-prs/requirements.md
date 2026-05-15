# Profile Diff PRs

**Date:** 2026-05-15
**Status:** Draft

---

## Problem Statement

Pattern definitions in `RepoProfile.patterns` (each a `PatternSpec` with `regex`,
`description`, and `migration_hints`) and the freeform `StoredRepo.analysis_guidance` text
can go stale: the codebase evolves, the legacy construct is migrated away, and the agent
keeps scanning and queueing tasks for a pattern that no longer has any matches. The symptom
is finding counts that drop to near zero (or exactly zero) for multiple consecutive
discovery runs.

Today the operator has no automated signal when this happens. They must manually review
discovery summaries, notice the drop, edit the profile YAML or analysis guidance, and
commit the change. For teams running GARNET autonomously across many repos, stale patterns
silently waste Bedrock budget and backlog capacity.

---

## Goal

After each discovery cycle, compare the finding counts for each `pattern_id` against a
rolling historical average. When a pattern's finding count has been at or below a
configurable threshold for a configurable number of consecutive runs, use the `gh` CLI to
open a PR against the configured **profile repository** proposing an updated
`analysis_guidance` or an annotation to the stale pattern in the profile YAML.

The feature is disabled by default and gated on a boolean flag
`subagents.profile_diff_prs_enabled: bool = false` in the profile.

---

## Scope

### In scope

- `DiscoveryRunRecord` Pydantic model: `run_id`, `started_at`, `finding_counts`
  (`dict[str, int]` — `pattern_id → count`), `total_findings`; appended to
  `worker_runs.jsonl` with a `"type": "discovery_run"` discriminator
- `services/stale_pattern_detector.py` — `detect_stale_patterns(runs_path,
  threshold_count, consecutive_runs)` returning `list[str]` of stale `pattern_id` values
- `services/profile_diff_pr.py` — `open_profile_diff_pr(profile, repo_root, stale_ids,
  analysis_guidance, *, dry_run)` that uses `gh pr create` (via `subprocess`) to open a
  PR on the profile repository
- New `SubagentConfig` fields:
  - `profile_diff_prs_enabled: bool = False`
  - `profile_diff_prs_threshold: int = 0` — finding count at-or-below which a run is
    "near zero" (0 = exactly zero)
  - `profile_diff_prs_consecutive_runs: int = 3` — number of consecutive near-zero runs
    required before opening a PR
  - `profile_diff_prs_profile_repo: str = ""` — `owner/repo` of the profile config
    repository where the PR will be opened (e.g. `"myorg/modernizer-profiles"`)
  - `profile_diff_prs_base_branch: str = "main"` — base branch in the profile repo
- Discovery pipeline integration: after `run_discover` completes and writes to backlog,
  call `detect_stale_patterns` and `open_profile_diff_pr` when the gate conditions are met
- Gate on `profile_diff_prs_enabled` before any `gh` call; skip entirely in `dry_run`
  mode

### Out of scope

- Automatic modification of the profile YAML in the production repo (operator applies the
  PR manually)
- Parsing and directly editing the profile YAML in the PR body (the PR body is a prose
  suggestion, not a machine-applied patch)
- PR deduplication across multiple discovery runs (opening a second PR if the first is
  still open; a future feature could check for open PRs via `gh pr list`)
- Support for non-`gh`-CLI GitHub access (REST API fallback left for a later iteration)
- Running on non-GitHub remotes (GitLab, Bitbucket)

---

## Architecture Overview

### Discovery run record

`run_discover` in `graphs/discovery.py` already returns a dict with the backlog envelope.
After the `merge_write` node, we extend the returned state to include `finding_counts`:
a dict mapping each `pattern_id` to the number of findings produced by the
`pattern_scan` node in that run.

```python
# backlog/models.py
class DiscoveryRunRecord(BaseModel):
    type: Literal["discovery_run"] = "discovery_run"
    run_id: str
    started_at: str            # ISO-8601 UTC
    finding_counts: dict[str, int]  # pattern_id -> count; empty dict if no patterns scanned
    total_findings: int
```

The record is appended to `worker_runs.jsonl` alongside `WorkerRunRecord` via the existing
`JsonBacklogStore.append_run` (generalised in the structured-run-logging feature; if that
feature lands first, this model slots in; otherwise `append_run` is extended here).

### Stale pattern detection

```python
# services/stale_pattern_detector.py
def detect_stale_patterns(
    runs_path: Path,
    threshold_count: int = 0,
    consecutive_runs: int = 3,
) -> list[str]:
    """Return pattern IDs that have had <= threshold_count findings for the last
    `consecutive_runs` consecutive discovery runs (oldest first in JSONL)."""
```

Logic:
1. Read all `DiscoveryRunRecord` lines from `worker_runs.jsonl` (skip other types).
2. For each `pattern_id` seen across any run, build a sorted-by-`started_at` run history.
3. Check the last `consecutive_runs` entries. If every entry has `finding_counts.get(pid, 0) <= threshold_count`, mark as stale.
4. A pattern that was never scanned (absent from all `finding_counts` dicts) is treated as
   having `count=0` for those runs.

### PR generation

```python
# services/profile_diff_pr.py
def open_profile_diff_pr(
    profile: RepoProfile,
    stale_ids: list[str],
    analysis_guidance: str,
    *,
    dry_run: bool = False,
) -> str | None:
    """Open a PR on the profile repo and return the PR URL, or None if dry_run."""
```

Steps:
1. Validate `profile.subagents.profile_diff_prs_profile_repo` is non-empty; raise
   `ValueError` otherwise.
2. Build a PR body with:
   - A human-readable summary of stale patterns (IDs, last finding count, run count).
   - A diff-style suggested edit: comment out the stale pattern in the YAML and add a
     note with the date and finding-count evidence.
   - A reminder to update `analysis_guidance` if the pattern was intent-based.
3. Use `subprocess.run(["gh", "pr", "create", "--repo", profile_repo, "--title", ...,
   "--body", ..., "--base", base_branch])` to open the PR.
4. Parse the PR URL from stdout and return it.
5. In `dry_run` mode: log the PR body and return `None` without calling `gh`.

The PR body is generated by a brief LLM call via `invoke_llm_text` (the `discovery` model
tier) to produce natural-language prose; the structured evidence (pattern IDs, counts) is
injected verbatim by Python so it is always accurate regardless of LLM output.

### Integration in `graphs/discovery.py`

In `run_discover`, after the `merge_write` node succeeds:

```python
if profile.subagents.profile_diff_prs_enabled and not dry_run:
    stale = detect_stale_patterns(
        runs_path,
        threshold_count=profile.subagents.profile_diff_prs_threshold,
        consecutive_runs=profile.subagents.profile_diff_prs_consecutive_runs,
    )
    if stale:
        pr_url = open_profile_diff_pr(profile, stale, analysis_guidance, dry_run=dry_run)
        if pr_url:
            logger.info("profile_diff_pr opened: %s", pr_url)
```

The PR URL is surfaced in the discovery job's SSE `summary` event for the operator to
review.

---

## Key Files Affected

| File | Change |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Add `DiscoveryRunRecord` model |
| `src/legacy_modernizer/graphs/discovery.py` | Append `DiscoveryRunRecord` after `merge_write`; call stale detector |
| `src/legacy_modernizer/services/stale_pattern_detector.py` | New module |
| `src/legacy_modernizer/services/profile_diff_pr.py` | New module |
| `src/legacy_modernizer/graphs/llm_utils.py` | Consumed (`invoke_llm_text`); no change |
| `src/legacy_modernizer/profile.py` | Add `SubagentConfig` fields for the feature |
| `src/legacy_modernizer/backlog/json_store.py` | Extend `append_run` to accept `DiscoveryRunRecord` |
| `tests/test_stale_pattern_detector.py` | New |
| `tests/test_profile_diff_pr.py` | New |

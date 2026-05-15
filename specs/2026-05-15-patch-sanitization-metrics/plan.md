# patch-sanitization-metrics — Implementation Plan

**Reference:** [requirements.md](./requirements.md)

---

## Step Group 1 — Add `SanitizeMetrics` dataclass

**File:** `src/legacy_modernizer/graphs/subagents/engineer.py`

Add after the existing imports, before `sanitize_engineer_file_changes`:

```python
from dataclasses import dataclass, field as dc_field

@dataclass
class SanitizeMetrics:
    """Counters from one call to sanitize_engineer_file_changes."""
    lines_in: int = 0
    lines_out: int = 0
    lines_stripped: int = 0
    strip_ratio: float = 0.0
    warn_reasons: list[str] = dc_field(default_factory=list)

    @classmethod
    def compute(
        cls, lines_in: int, lines_out: int, warnings: list[str]
    ) -> "SanitizeMetrics":
        stripped = lines_in - lines_out
        ratio = round(stripped / lines_in, 4) if lines_in > 0 else 0.0
        return cls(
            lines_in=lines_in,
            lines_out=lines_out,
            lines_stripped=stripped,
            strip_ratio=ratio,
            warn_reasons=list(warnings[:12]),
        )
```

---

## Step Group 2 — Extend `sanitize_engineer_file_changes` return type

**File:** `src/legacy_modernizer/graphs/subagents/engineer.py`

### 2a — Update signature

```python
def sanitize_engineer_file_changes(
    changes: list[Any],
    profile: RepoProfile,
    repo_root: Path,
    *,
    architect_files: list[Any],
    finding_rel: str | None,
    enforce_architect_paths: bool = False,
) -> tuple[list[dict[str, str]], list[str], SanitizeMetrics]:
    """Normalize paths, guardrails, optional Architect scope; dedupe paths (last wins).

    Returns (changes, warnings, metrics).
    """
```

### 2b — Compute and return metrics at the end of the function

Replace the current final two lines:
```python
    return (out, warnings)
```
With:
```python
    metrics = SanitizeMetrics.compute(len(changes or []), len(out), warnings)
    if metrics.strip_ratio > 0.3:
        logger.warning(
            "sanitize: high strip ratio %.0f%% (%d/%d dropped) — possible prompt drift. "
            "reasons=%s",
            metrics.strip_ratio * 100,
            metrics.lines_stripped,
            metrics.lines_in,
            metrics.warn_reasons[:6],
        )
    return (out, warnings, metrics)
```

---

## Step Group 3 — Update the three call sites in `engineer.py`

### 3a — Primary call site (main sanitize, ~line 951)

```python
changes, warns, sanitize_metrics = sanitize_engineer_file_changes(
    merged_changes,
    profile,
    repo_root,
    architect_files=ft_list,
    finding_rel=finding_rel,
    enforce_architect_paths=bool(ft_list),
)
```

Store `sanitize_metrics` in a local variable to include in the return dict.

### 3b — Scope-relaxed fallback call site (~line 971)

```python
changes, warns2, _ = sanitize_engineer_file_changes(
    merged_changes,
    profile,
    repo_root,
    architect_files=[],
    finding_rel=finding_rel,
    enforce_architect_paths=False,
)
```

Metrics from the relaxed call are discarded (underscore) — we report primary metrics only.

### 3c — Self-review call site (~line 604)

```python
revised, review_warns, review_metrics = sanitize_engineer_file_changes(
    revised,
    profile,
    repo_root,
    architect_files=ft_list,
    finding_rel=finding_rel,
    enforce_architect_paths=False,
)
if review_metrics.strip_ratio > 0.3:
    logger.debug(
        "engineer self-review: high strip ratio %.0f%% in review pass",
        review_metrics.strip_ratio * 100,
    )
```

### 3d — Test-generation call site (~line 1026)

```python
safe_test, test_warns, _ = sanitize_engineer_file_changes(
    test_changes,
    profile,
    repo_root,
    architect_files=[],
    finding_rel=finding_rel,
    enforce_architect_paths=False,
)
```

Metrics discarded (test-gen is additive; the primary metrics from call 3a are what matters).

---

## Step Group 4 — Add `sanitize_metrics` to `run_engineer` return dict

**File:** `src/legacy_modernizer/graphs/subagents/engineer.py`

In the final `return` dict of `run_engineer`, add:

```python
"sanitize_metrics": sanitize_metrics.__dict__,
```

This makes the dict JSON-serialisable (plain Python dict with int/float/list values).

---

## Step Group 5 — Emit SSE event in `agent_jobs.py`

**File:** `src/legacy_modernizer/services/agent_jobs.py`

After `run_worker(...)` returns `results`, in both `worker` and `run_cycle` branches:

```python
for r in results:
    sm = r.get("sanitize_metrics")
    if sm and isinstance(sm, dict):
        task_id = None
        t = r.get("task")
        if hasattr(t, "task_id"):
            task_id = t.task_id
        yield {
            "type": "sanitize_metrics",
            "task_id": task_id,
            "lines_in": sm.get("lines_in", 0),
            "lines_out": sm.get("lines_out", 0),
            "lines_stripped": sm.get("lines_stripped", 0),
            "strip_ratio": sm.get("strip_ratio", 0.0),
        }
```

---

## Step Group 6 — Tests

**File:** `tests/test_sanitize_metrics.py` (new file)

```python
def test_no_strips_zero_ratio(): ...
    # All changes pass → strip_ratio == 0.0

def test_all_strips_full_ratio(): ...
    # All changes blocked → strip_ratio == 1.0; WARNING logged

def test_partial_strips_ratio(): ...
    # 3 in, 2 out → strip_ratio == 0.333...

def test_high_ratio_triggers_warning(caplog): ...
    # 2 in, 1 out (0.5 ratio) → "sanitize: high strip ratio" in WARNING logs

def test_low_ratio_no_warning(caplog): ...
    # 4 in, 3 out (0.25 ratio) → no WARNING

def test_warn_reasons_capped_at_12(): ...
    # 20 warnings → warn_reasons has len <= 12

def test_empty_input_zero_ratio(): ...
    # changes=[] → lines_in=0, strip_ratio=0.0 (no ZeroDivisionError)

def test_return_tuple_has_three_elements(): ...
    # sanitize_engineer_file_changes returns tuple of length 3
```

---

## Implementation Order Summary

1. `engineer.py` — add `SanitizeMetrics` dataclass
2. `engineer.py` — extend return type + compute metrics + WARNING
3. `engineer.py` — update 3 call sites (unpack 3-tuple)
4. `engineer.py` — add `sanitize_metrics` to `run_engineer` return dict
5. `agent_jobs.py` — emit `sanitize_metrics` SSE event
6. `tests/test_sanitize_metrics.py` — unit tests

---

## Files Changed

| File | Type |
|---|---|
| `src/legacy_modernizer/graphs/subagents/engineer.py` | Edit |
| `src/legacy_modernizer/services/agent_jobs.py` | Edit |
| `tests/test_sanitize_metrics.py` | New |

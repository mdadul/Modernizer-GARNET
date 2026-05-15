# prefetch-budget-control — Implementation Plan

**Reference:** [requirements.md](./requirements.md)

---

## Step Group 1 — Profile schema

**File:** `src/legacy_modernizer/profile.py`

Add two fields to `GuardrailsConfig` after the existing `engineer_prefetch_max_chars` field:

```python
prefetch_max_files: int = 50
"""Max distinct files read (including test files) during one Engineer prefetch call."""
prefetch_max_bytes: int = 500_000
"""Max aggregate UTF-8 bytes read from disk during one Engineer prefetch call."""
```

No migration needed — pydantic-settings fills defaults for YAML profiles that omit the keys.

---

## Step Group 2 — Enforce limits in `repo_prefetch.py`

**File:** `src/legacy_modernizer/graphs/repo_prefetch.py`

### 2a — Change the return type of `build_engineer_prefetch_block`

Current signature:
```python
def build_engineer_prefetch_block(...) -> str:
```

New signature:
```python
def build_engineer_prefetch_block(...) -> tuple[str, dict[str, int]]:
    """Returns (markdown_block, stats) where stats has keys files_read, bytes_read, files_skipped."""
```

### 2b — Add byte and file accumulators

Inside `build_engineer_prefetch_block`, after existing `used = 0` / `calls = 0` init:

```python
max_pf_files = max(1, profile.guardrails.prefetch_max_files)
max_pf_bytes = max(4096, profile.guardrails.prefetch_max_bytes)
bytes_read = 0
files_read = 0
files_skipped = 0
```

### 2c — Enforce in the architect-paths file loop

Replace `for rel in architect_paths[:16]:` with:

```python
for rel in architect_paths[:max_pf_files]:
    if calls >= budget or files_read >= max_pf_files:
        files_skipped += len(architect_paths) - files_read  # rough remainder
        break
    ...
    body_bytes = len(body.encode("utf-8"))
    if bytes_read + body_bytes > max_pf_bytes:
        logger.debug("prefetch byte cap reached at file %s (%d bytes)", rel, bytes_read)
        files_skipped += 1
        continue
    bytes_read += body_bytes
    files_read += 1
    add_block(f"File `{rel}`", body[: min(80_000, profile.guardrails.max_repo_read_bytes)])
```

### 2d — Pass remaining byte budget to `run_bounded_rg`

```python
rg_byte_budget = max(0, max_pf_bytes - bytes_read - 200)
rg_out = run_bounded_rg(
    repo_root, profile, re.escape(tok),
    max_lines=min(40, budget * 5),
    max_bytes=min(max_chars - used - 200, rg_byte_budget),
)
```

### 2e — Return stats

```python
stats = {"files_read": files_read, "bytes_read": bytes_read, "files_skipped": files_skipped}
if not parts:
    return ("", stats)
return ("## Gathered context (deterministic prefetch)\n\n" + "\n".join(parts), stats)
```

---

## Step Group 3 — Update callers of `build_engineer_prefetch_block`

**File:** `src/legacy_modernizer/graphs/subagents/engineer.py`

All call sites that currently do:
```python
prefetch_block = build_engineer_prefetch_block(...)
```

Change to:
```python
prefetch_block, prefetch_stats = build_engineer_prefetch_block(...)
```

In the `run_engineer` return dict (the final `return {...}` at the end of the function), add:
```python
"prefetch_stats": prefetch_stats,
```

---

## Step Group 4 — Thread stats through worker state

**File:** `src/legacy_modernizer/graphs/worker.py`

In `_engineer_node`, the return merge `{**state, **out}` already propagates all keys from
`run_engineer`'s return dict, so `prefetch_stats` enters state automatically.

In `_supervisor_node`, after `engineer_output = _get("engineer_output") or {}`, add:
```python
prefetch_stats = engineer_output.get("prefetch_stats") or {}
```
Then include it in `merged`:
```python
"prefetch_stats": prefetch_stats,
```

---

## Step Group 5 — Emit SSE event in `agent_jobs.py`

**File:** `src/legacy_modernizer/services/agent_jobs.py`

After `run_worker(...)` returns `results`, iterate and emit:

```python
for r in results:
    pf = r.get("prefetch_stats")
    if pf and isinstance(pf, dict):
        yield {
            "type": "prefetch_usage",
            "task_id": (r.get("task") and r["task"].task_id) or None,
            "files_read": pf.get("files_read", 0),
            "bytes_read": pf.get("bytes_read", 0),
            "files_skipped": pf.get("files_skipped", 0),
        }
```

This applies to both the `worker` branch and the `run_cycle` branch in
`iter_agent_job_events`.

---

## Step Group 6 — Example profile

**File:** `data/profiles/example-php.yaml`

Under the `guardrails:` section, add commented-out defaults:

```yaml
guardrails:
  # prefetch_max_files: 50      # max distinct files read during Engineer prefetch
  # prefetch_max_bytes: 500000  # max aggregate bytes read (500 KB default)
```

---

## Step Group 7 — Tests

**File:** `tests/test_repo_prefetch.py` (new file)

Scenarios:
- Returns `("", {...})` when `architect_paths` is empty.
- Stops reading files when `files_read >= prefetch_max_files`.
- Stops reading files when `bytes_read + file_size > prefetch_max_bytes`.
- Stats dict has correct `files_read`, `bytes_read`, `files_skipped` counts.
- `run_bounded_rg` byte budget is clamped when byte cap is almost exhausted.

---

## Implementation Order Summary

1. `profile.py` — add fields (no side effects)
2. `repo_prefetch.py` — new return type + accumulators
3. `engineer.py` — unpack tuple at all call sites; thread stats through return value
4. `worker.py` — merge `prefetch_stats` into state (already implicit via `{**state, **out}`)
5. `agent_jobs.py` — emit SSE event after `run_worker`
6. `example-php.yaml` — document fields
7. `tests/test_repo_prefetch.py` — unit tests

---

## Files Changed

| File | Type |
|---|---|
| `src/legacy_modernizer/profile.py` | Edit |
| `src/legacy_modernizer/graphs/repo_prefetch.py` | Edit |
| `src/legacy_modernizer/graphs/subagents/engineer.py` | Edit |
| `src/legacy_modernizer/graphs/worker.py` | Edit |
| `src/legacy_modernizer/services/agent_jobs.py` | Edit |
| `data/profiles/example-php.yaml` | Edit |
| `tests/test_repo_prefetch.py` | New |

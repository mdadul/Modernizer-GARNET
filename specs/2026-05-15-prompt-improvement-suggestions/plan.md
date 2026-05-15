# Prompt Improvement Suggestions — Implementation Plan

**Reference:** `specs/2026-05-15-prompt-improvement-suggestions/requirements.md`

---

## Step 1 — Add `PromptSuggestion` model and `prompt_suggestion_min_each` config

### 1a. `backlog/models.py`

Append below `WorkerRunRecord`:

```python
class PromptSuggestion(BaseModel):
    pattern_id: str
    generated_at: str           # ISO-8601 UTC
    go_run_ids: list[str]       # sampled GO run IDs used
    no_go_run_ids: list[str]    # sampled NO-GO run IDs used
    suggestions: list[str]      # 1–3 bullet strings from LLM
    model_id: str               # e.g. "us.anthropic.claude-haiku-4-5-20251001-v1:0"
```

### 1b. `profile.py` — `SubagentConfig`

```python
class SubagentConfig(BaseModel):
    ...
    prompt_suggestion_min_each: int = 3
    """Minimum GO and NO-GO run count per pattern before suggestion generation is attempted."""
```

---

## Step 2 — Create `services/prompt_improvement.py`

```python
"""Generate LLM-based prompt improvement suggestions from run history."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from legacy_modernizer.backlog.models import BacklogTask, PromptSuggestion, WorkerRunRecord
from legacy_modernizer.graphs.llm_utils import get_role_model_id, invoke_llm_json
from legacy_modernizer.profile import RepoProfile

logger = logging.getLogger(__name__)

SYSTEM = """You are a prompt engineering assistant for an AI code-modernization platform.
You will be given examples of successful (PR merged) and failed (PR closed without merge or \
analyst NO-GO) agent runs for the same code pattern. Identify 1-3 concise, actionable \
improvements to the task description or migration hints that would raise the success rate.
Respond ONLY as JSON: {"suggestions": ["...", "..."]}"""

_GO_OUTCOMES = frozenset({"done"})
_NO_GO_OUTCOMES = frozenset({"no_go", "error", "blocked"})


def _load_runs(runs_path: Path, pattern_id: str) -> tuple[list[WorkerRunRecord], list[WorkerRunRecord]]:
    """Return (go_runs, no_go_runs) for the given pattern_id."""
    go, no_go = [], []
    if not runs_path.exists():
        return go, no_go
    for line in runs_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            rec = WorkerRunRecord.model_validate(obj)
        except Exception:  # noqa: BLE001
            continue
        if rec.pattern_id != pattern_id:
            continue
        if rec.outcome in _GO_OUTCOMES:
            go.append(rec)
        elif rec.outcome in _NO_GO_OUTCOMES:
            no_go.append(rec)
    return go, no_go


def _task_context_text(task: BacklogTask) -> str:
    parts = [f"Description: {task.description}"]
    if task.implementation_notes:
        parts.append("Migration hints:\n" + "\n".join(f"- {h}" for h in task.implementation_notes))
    if task.technical_notes:
        parts.append("Technical notes:\n" + "\n".join(f"- {n}" for n in task.technical_notes))
    return "\n".join(parts)


def generate_suggestions(
    pattern_id: str,
    runs_path: Path,
    backlog_path: Path,
    profile: RepoProfile,
    analysis_guidance: str = "",
    *,
    max_sample: int = 5,
    dry_run: bool = False,
) -> PromptSuggestion | None:
    """Return a PromptSuggestion or None if prerequisites are not met."""
    if dry_run:
        logger.info("prompt_improvement: dry_run=True — skipping Bedrock call")
        return None

    min_each = profile.subagents.prompt_suggestion_min_each
    go_runs, no_go_runs = _load_runs(runs_path, pattern_id)

    if len(go_runs) < min_each or len(no_go_runs) < min_each:
        logger.info(
            "prompt_improvement: not enough runs for %s (go=%d no_go=%d min=%d)",
            pattern_id, len(go_runs), len(no_go_runs), min_each,
        )
        return None

    # Load backlog to get task descriptions
    sampled_go = go_runs[-max_sample:]
    sampled_no_go = no_go_runs[-max_sample:]

    def _task_text(run: WorkerRunRecord) -> str:
        try:
            from legacy_modernizer.backlog.json_store import JsonBacklogStore
            store = JsonBacklogStore(backlog_path=backlog_path)
            store.load()
            task = next((t for t in store.envelope.tasks if t.task_id == run.task_id), None)
            return _task_context_text(task) if task else f"task_id={run.task_id}"
        except Exception:  # noqa: BLE001
            return f"task_id={run.task_id}"

    go_text = "\n\n---\n\n".join(_task_text(r) for r in sampled_go)
    no_go_text = "\n\n---\n\n".join(_task_text(r) for r in sampled_no_go)

    user_prompt = (
        f"Pattern ID: {pattern_id}\n\n"
        f"Analysis guidance (shared context):\n{analysis_guidance[:1000]}\n\n"
        f"Successful run context samples ({len(sampled_go)}):\n{go_text}\n\n"
        f"Failed run context samples ({len(sampled_no_go)}):\n{no_go_text}\n\n"
        "Suggest 1-3 bullet improvements."
    )

    model_id = get_role_model_id(profile, "discovery")
    raw = invoke_llm_json(profile, user_prompt, system_prompt=SYSTEM, model_id=model_id)
    bullets = raw.get("suggestions") or []
    if not isinstance(bullets, list):
        bullets = [str(bullets)]
    bullets = [str(b) for b in bullets[:3]]

    return PromptSuggestion(
        pattern_id=pattern_id,
        generated_at=datetime.now(UTC).isoformat(),
        go_run_ids=[r.run_id for r in sampled_go],
        no_go_run_ids=[r.run_id for r in sampled_no_go],
        suggestions=bullets,
        model_id=model_id,
    )


def append_suggestion(suggestions_path: Path, suggestion: PromptSuggestion) -> None:
    suggestions_path.parent.mkdir(parents=True, exist_ok=True)
    with suggestions_path.open("a", encoding="utf-8") as f:
        f.write(suggestion.model_dump_json() + "\n")


def read_suggestions(suggestions_path: Path) -> list[PromptSuggestion]:
    if not suggestions_path.exists():
        return []
    results: list[PromptSuggestion] = []
    for line in suggestions_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            results.append(PromptSuggestion.model_validate(json.loads(line)))
        except Exception:  # noqa: BLE001
            continue
    return sorted(results, key=lambda s: s.generated_at, reverse=True)
```

---

## Step 3 — Resolve `suggestions_path` helper

Add a private helper `_suggestions_path(runs_path: Path) -> Path`:

```python
def _suggestions_path(runs_path: Path) -> Path:
    return runs_path.parent / "prompt_suggestions.jsonl"
```

This keeps the sidecar file adjacent to `worker_runs.jsonl`, within the same
`data/processed/` directory.

---

## Step 4 — Add API routes in `api/routes/repos.py`

```python
from legacy_modernizer.backlog.models import PromptSuggestion
from legacy_modernizer.services.prompt_improvement import (
    append_suggestion,
    generate_suggestions,
    read_suggestions,
)

@router.post(
    "/{repo_id}/patterns/{pattern_id}/suggest",
    response_model=PromptSuggestion,
)
def trigger_suggestion(repo_id: str, pattern_id: str) -> PromptSuggestion:
    stored, prof, _, runs_path = _load_repo_context(repo_id)  # existing helper pattern
    suggestions_path = runs_path.parent / "prompt_suggestions.jsonl"
    suggestion = generate_suggestions(
        pattern_id,
        runs_path,
        Path(stored.backlog_path or prof.persistence.backlog_path),
        prof,
        analysis_guidance=stored.analysis_guidance or "",
    )
    if suggestion is None:
        raise HTTPException(status_code=422, detail="Not enough run data for suggestions.")
    append_suggestion(suggestions_path, suggestion)
    return suggestion


@router.get(
    "/{repo_id}/patterns/suggestions",
    response_model=list[PromptSuggestion],
)
def get_suggestions(repo_id: str) -> list[PromptSuggestion]:
    _, __, ___, runs_path = _load_repo_context(repo_id)
    suggestions_path = runs_path.parent / "prompt_suggestions.jsonl"
    return read_suggestions(suggestions_path)
```

Both routes rely on the existing `_load_repo_context` private helper (or equivalent store
lookup + profile load pattern already present in `repos.py`).

---

## Step 5 — Frontend

### 5a. `web/src/api/schemas.ts`

```typescript
export interface PromptSuggestion {
  pattern_id: string;
  generated_at: string;
  go_run_ids: string[];
  no_go_run_ids: string[];
  suggestions: string[];
  model_id: string;
}
```

### 5b. `web/src/api/client.ts`

```typescript
export async function fetchSuggestions(repoId: string): Promise<PromptSuggestion[]> {
  const res = await fetch(`/api/dashboard/repos/${repoId}/patterns/suggestions`);
  if (!res.ok) return [];
  return res.json();
}

export async function triggerSuggest(
  repoId: string,
  patternId: string
): Promise<PromptSuggestion | null> {
  const res = await fetch(
    `/api/dashboard/repos/${repoId}/patterns/${encodeURIComponent(patternId)}/suggest`,
    { method: "POST" }
  );
  if (res.status === 422) return null;
  if (!res.ok) throw new Error(`suggest failed: ${res.status}`);
  return res.json();
}
```

### 5c. `web/src/features/patterns/PatternInsightsCard.tsx` (new file)

```tsx
// Renders an Accordion of pattern IDs with latest suggestion bullets.
// "Regenerate" button calls triggerSuggest() and refetches.
// Grouped by pattern_id; deduplicates to show only the most recent suggestion per pattern.
```

Key UI behaviour:
- On mount: `fetchSuggestions(repoId)`.
- Each accordion item: pattern ID as trigger, bullets as `<ul>` inside `<AccordionContent>`.
- **Regenerate** button: `POST /suggest`, shows `Loader2` spinner while in-flight,
  replaces stale suggestion on success, shows error toast on 422 (not enough data).
- Empty state: "No insights yet. Run the worker at least 3 times with GO and NO-GO outcomes
  for the same pattern to unlock suggestions."

### 5d. Mount in Patterns tab

Add `<PatternInsightsCard repoId={repo.id} />` below `PatternEffectivenessPanel` in the
Patterns tab render tree.

---

## Implementation Order Summary

1. `backlog/models.py` — add `PromptSuggestion`
2. `profile.py` — add `SubagentConfig.prompt_suggestion_min_each`
3. `services/prompt_improvement.py` — new module (generate, append, read)
4. `api/routes/repos.py` — POST + GET suggestion routes
5. `web/src/api/schemas.ts` + `client.ts` — types and fetch helpers
6. `web/src/features/patterns/PatternInsightsCard.tsx` — new component
7. Patterns tab — mount `PatternInsightsCard`

---

## Files Changed

| File | Kind |
|---|---|
| `src/legacy_modernizer/backlog/models.py` | Modify |
| `src/legacy_modernizer/profile.py` | Modify |
| `src/legacy_modernizer/services/prompt_improvement.py` | New |
| `src/legacy_modernizer/api/routes/repos.py` | Modify |
| `web/src/api/schemas.ts` | Modify |
| `web/src/api/client.ts` | Modify |
| `web/src/features/patterns/PatternInsightsCard.tsx` | New |
| `tests/test_prompt_improvement.py` | New |

# Validation Plan: Prompt Improvement Suggestions

See feature spec: `requirements.md`
See implementation plan: `plan.md`

---

## Unit Tests

### `tests/test_prompt_improvement.py`

All tests mock `invoke_llm_json`; no live Bedrock calls. Use `tmp_path` for JSONL files.

#### `generate_suggestions` core logic

| Test | Setup | Expected |
|---|---|---|
| `test_not_enough_go_runs_returns_none` | 2 GO runs, 3 NO-GO runs; `min_each=3` | `None` returned |
| `test_not_enough_no_go_runs_returns_none` | 5 GO runs, 1 NO-GO run; `min_each=3` | `None` returned |
| `test_sufficient_runs_calls_llm` | 3 GO + 3 NO-GO; mock LLM → `{"suggestions": ["A", "B"]}` | `PromptSuggestion` with `suggestions=["A", "B"]` |
| `test_llm_bullets_capped_at_3` | Mock LLM returns 5 bullets | Output has exactly 3 bullets |
| `test_dry_run_returns_none` | `dry_run=True` | `None` returned; `invoke_llm_json` not called |
| `test_model_id_is_discovery_tier` | Profile with no BEDROCK_MODEL_ID override | `suggestion.model_id == profile.bedrock.discovery_model_id` |
| `test_go_run_ids_in_suggestion` | 4 GO runs sampled | `suggestion.go_run_ids` contains exactly those run IDs |
| `test_max_sample_respected` | 10 GO + 10 NO-GO; `max_sample=5` | `len(go_run_ids) == 5`, `len(no_go_run_ids) == 5` |
| `test_analysis_guidance_truncated` | `analysis_guidance` of 5000 chars | LLM prompt contains at most 1000 chars of guidance |
| `test_wrong_pattern_id_ignored` | JSONL with runs for `"p1"` and `"p2"`; query `"p1"` | Only `"p1"` runs sampled |
| `test_empty_runs_file_returns_none` | `runs_path` does not exist | `None` returned |
| `test_malformed_jsonl_line_skipped` | One corrupted line in JSONL | Valid runs counted correctly |

#### Storage helpers

| Test | Setup | Expected |
|---|---|---|
| `test_append_creates_file` | Call `append_suggestion` with no pre-existing file | File is created with 1 line |
| `test_append_multiple_suggestions` | Call `append_suggestion` twice | File has 2 lines, both valid JSON |
| `test_read_suggestions_sorted_desc` | 3 suggestions with different `generated_at` timestamps | Returned list sorted newest-first |
| `test_read_suggestions_empty_file` | Non-existent file | Returns `[]` |
| `test_read_suggestions_skips_malformed` | 1 corrupted line + 2 valid | Returns 2 suggestions |

---

### `tests/test_repos_api.py` (additions)

| Test | Setup | Expected |
|---|---|---|
| `test_suggest_endpoint_422_when_not_enough_runs` | Repo with < 3 GO runs | `POST /suggest` → `422` |
| `test_suggest_endpoint_returns_suggestion` | 3 GO + 3 NO-GO runs; mock `generate_suggestions` | `POST /suggest` → `200` with `PromptSuggestion` JSON |
| `test_get_suggestions_empty` | No `prompt_suggestions.jsonl` | `GET /suggestions` → `200 []` |
| `test_get_suggestions_returns_all` | 2 stored suggestions | `GET /suggestions` → list of 2, newest first |
| `test_suggest_endpoint_404_unknown_repo` | Invalid `repo_id` | `404` |

---

## Integration Tests

| Test | Steps | Expected |
|---|---|---|
| `test_suggest_end_to_end` | Write 3 GO + 3 NO-GO `WorkerRunRecord` lines for `"p1"`; mock `invoke_llm_json` to return `{"suggestions": ["Fix X"]}`; call `generate_suggestions` | Returns `PromptSuggestion`; `append_suggestion` writes to `prompt_suggestions.jsonl` |
| `test_read_after_append_roundtrip` | Append 2 suggestions; call `read_suggestions` | Both suggestions returned |

---

## Manual Acceptance Tests

### AT-01: Suggestions unavailable with insufficient run data
1. Navigate to the Patterns tab for a repo with < 3 GO or NO-GO runs for any pattern.
2. **Pass:** Insights card shows empty state: "No insights yet. Run the worker at least 3
   times with GO and NO-GO outcomes for the same pattern to unlock suggestions."

### AT-02: Regenerate button triggers LLM call and displays bullets
1. Ensure a pattern has ≥ 3 GO and ≥ 3 NO-GO runs in `worker_runs.jsonl`.
2. Open the Patterns tab; locate the Insights accordion for that pattern.
3. Click **Regenerate**.
4. **Pass:** Spinner appears during call; 1–3 bullet suggestions appear in the accordion
   within 10 seconds; `prompt_suggestions.jsonl` has a new entry.

### AT-03: Suggestions persist across server restart
1. Trigger suggestions for a pattern via the UI.
2. Restart the backend (`make dev`).
3. Reload the Patterns tab.
4. **Pass:** Previously generated suggestions are still visible.

### AT-04: 422 response surfaces gracefully
1. Call `POST /api/dashboard/repos/{id}/patterns/{pid}/suggest` for a pattern with < 3
   GO runs via curl or the browser DevTools.
2. **Pass:** API returns `422`; UI shows an error toast ("Not enough run data").

### AT-05: `dry_run` blocks Bedrock call
1. Set `policies.dry_run: true` in `profile.yaml` (or use the UI dry-run toggle).
2. Trigger `POST /suggest` via the UI.
3. **Pass:** `None` returned; no Bedrock call fired; server log shows
   "dry_run=True — skipping Bedrock call".

### AT-06: Suggestions grouped by pattern in accordion
1. Ensure suggestions exist for two distinct pattern IDs.
2. Open the Insights card.
3. **Pass:** Each pattern has its own accordion section; both sections are visible and
   independently expandable.

---

## Definition of Done

- [ ] All tests in `tests/test_prompt_improvement.py` pass
- [ ] Full test suite passes (`pytest tests/`)
- [ ] `POST /suggest` returns `422` when prerequisites not met, `200` otherwise
- [ ] `GET /suggestions` returns stored suggestions sorted newest-first
- [ ] AT-01 through AT-06 pass manually
- [ ] `prompt_suggestions.jsonl` created adjacent to `worker_runs.jsonl`
- [ ] `SubagentConfig.prompt_suggestion_min_each` is documented in `data/profiles/example-php.yaml`

---

## Production Readiness Checklist

### Backward compatibility
- `PromptSuggestion` is a new model; no existing code reads `prompt_suggestions.jsonl`.
  Adding the file to an existing deployment cannot break existing functionality.

### Cost guard
- Each `POST /suggest` triggers exactly one Bedrock call using the `discovery` model tier
  (haiku). The prompt is capped at `profile.guardrails.max_llm_user_chars` via
  `_guardrail_user_prompt`. Confirm the analysis_guidance slice (1000 chars) + task texts
  (`max_sample=5 × ~500 chars each`) remain within the cap before deployment.

### Type safety
```bash
mypy src/legacy_modernizer/services/prompt_improvement.py
mypy src/legacy_modernizer/api/routes/repos.py
```

### Dead code / leakage
```bash
grep -r "PromptSuggestion" src/   # models.py + prompt_improvement.py + routes/repos.py only
grep -r "prompt_suggestions" src/ # prompt_improvement.py + routes/repos.py only
```

### Security
- `prompt_suggestions.jsonl` may contain snippets of task descriptions which could include
  code or business logic. Confirm the file is excluded from version control
  (`.gitignore` entry: `data/processed/prompt_suggestions.jsonl`).
- The `POST /suggest` endpoint does not accept user-controlled input beyond `repo_id` and
  `pattern_id` (URL path params, validated by path resolver). No free-form body.

### Resilience
- If `invoke_llm_json` raises (Bedrock throttle, timeout), the exception propagates up to
  the route handler which returns a `500`. The operator can retry via the Regenerate button.
  Do not silently catch and return empty suggestions.
- If `backlog.json` is unreadable (corrupted), `_task_text` falls back to
  `f"task_id={run.task_id}"` — the suggestion is still generated but with less context.
  This path is covered by `test_task_text_fallback_on_missing_backlog`.

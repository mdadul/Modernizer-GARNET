# Agent Middleware — Design Decisions

> Documents which LangChain middleware we use, why, and how each agent is configured.

---

## Background

The legacy modernizer pipeline runs four subagents (`planner`, `analyst`, `architect`, `engineer`) plus a `discovery` agent. Originally these ran on a custom `BedrockClient.invoke_with_tools()` loop. The full migration to LangChain's `create_agent` was chosen to unlock the middleware ecosystem cleanly, rather than hand-rolling retry, context, and summarization logic.

**Migration prerequisite:** Replace `BedrockClient.invoke_with_tools()` with `create_agent(model=bedrock_model, tools=...)` in each subagent. Preserve the existing guardrail injection as a system prompt prefix and keep the JSON repair layer (`maybe_repair_llm_json`) as a post-processor.

---

## Middleware Matrix

| Middleware | Planner | Analyst | Architect | Engineer | Discovery |
|---|:---:|:---:|:---:|:---:|:---:|
| `ModelRetryMiddleware` | ✓ | ✓ | ✓ | ✓ | ✓ |
| `ModelCallLimitMiddleware` | ✓ | ✓ | ✓ | ✓ | ✓ |
| `SummarizationMiddleware` | ✓ | | | ✓ | |
| `ContextEditingMiddleware` | | | | ✓ | |
| `ToolRetryMiddleware` | | | | ✓ | |
| `TodoListMiddleware` | | | ✓ | | |

---

## Middleware Details

### ModelRetryMiddleware — all agents

```python
from langchain.agents.middleware import ModelRetryMiddleware

ModelRetryMiddleware(
    max_retries=3,
    retry_on=(Exception,),
    backoff_factor=2.0,
    initial_delay=1.0,
    max_delay=30.0,
    jitter=True,
)
```

**Why:** AWS Bedrock throttles under load and has transient network failures. Without retry, a single throttle event aborts the entire pipeline run. Three retries with exponential backoff covers the typical Bedrock quota refill window.

---

### ModelCallLimitMiddleware — all agents

```python
from langchain.agents.middleware import ModelCallLimitMiddleware

ModelCallLimitMiddleware(
    run_limit=40,      # per single invocation
    exit_behavior="end",
)
```

**Why:** The planner and engineer can loop indefinitely on large repos (500+ files). `run_limit=40` is generous enough for real work but prevents runaway costs. `exit_behavior="end"` surfaces a graceful message rather than raising, so the orchestrator can log and continue.

---

### SummarizationMiddleware — Planner, Engineer

```python
from langchain.agents.middleware import SummarizationMiddleware

SummarizationMiddleware(
    model="anthropic.claude-haiku-4-5-20251001-v1:0",  # cheap summarization model
    trigger=[
        ("tokens", 60_000),
        ("messages", 50),
    ],
    keep=("messages", 20),
)
```

**Why:** Planner reads entire directory trees and many source files. Engineer accumulates file reads, linter output, and test results across many iterations. Both agents easily exceed 100k tokens in context on real repos. Summarization compresses older turns while keeping recent results sharp.

The trigger uses OR logic — whichever threshold is hit first kicks off summarization.

---

### ContextEditingMiddleware — Engineer

```python
from langchain.agents.middleware import ContextEditingMiddleware, ClearToolUsesEdit

ContextEditingMiddleware(
    edits=[
        ClearToolUsesEdit(
            trigger=80_000,
            keep=5,            # preserve 5 most recent tool results
            clear_tool_inputs=False,
            placeholder="[cleared — stale file read]",
        ),
    ],
)
```

**Why:** File read results from 15 turns ago are noise once the engineer has moved on to a different file. Clearing old tool outputs (while keeping 5 recent ones) reduces context bloat between summarization cycles without losing the current working set.

---

### ToolRetryMiddleware — Engineer

```python
from langchain.agents.middleware import ToolRetryMiddleware

ToolRetryMiddleware(
    tools=["run_linter", "run_tests"],
    max_retries=2,
    retry_on=(Exception,),
    backoff_factor=1.5,
    initial_delay=2.0,
    on_failure="return_message",  # LLM sees the error and can react
)
```

**Why:** `run_linter` and `run_tests` spawn subprocesses that can fail transiently — file lock contention, missing compiled artifacts, slow test setup. Two retries with a short backoff covers the typical transient window. `on_failure="return_message"` means the engineer sees the error text and can decide to skip or flag rather than crashing the run.

---

### TodoListMiddleware — Architect

```python
from langchain.agents.middleware import TodoListMiddleware

TodoListMiddleware()
```

**Why:** The architect produces a multi-step patch spec (sometimes 10–20 discrete file edits). Giving it a `write_todos` tool lets it track which patches are planned vs. complete, improving coherence in long architect sessions. No custom prompt needed — the built-in one is appropriate.

---

## What Was Explicitly Excluded

| Middleware | Reason skipped |
|---|---|
| `HumanInTheLoopMiddleware` | Engineer runs in automated pipelines. The Analyst + Architect guardrail chain is the approval gate. |
| `ModelFallbackMiddleware` | All agents use a single Bedrock model configured per profile. A fallback would require a second Bedrock model to be provisioned and credentialed — not worth the operational overhead. |
| `PIIMiddleware` | Agents process source code, not user data. Not applicable. |
| `LLMToolSelectorMiddleware` | Each agent has 7–8 tools at most. The overhead of an extra LLM call for selection outweighs any benefit. |
| `LLMToolEmulator` | Testing-only. Not for production. |

---

## Example: Engineer Agent Setup

```python
from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelRetryMiddleware,
    ModelCallLimitMiddleware,
    SummarizationMiddleware,
    ContextEditingMiddleware,
    ClearToolUsesEdit,
    ToolRetryMiddleware,
)

agent = create_agent(
    model=get_bedrock_model(profile, "engineer"),
    tools=make_engineer_tools(repo_path),
    middleware=[
        ModelRetryMiddleware(max_retries=3, backoff_factor=2.0, initial_delay=1.0),
        ModelCallLimitMiddleware(run_limit=40, exit_behavior="end"),
        SummarizationMiddleware(
            model=get_bedrock_model(profile, "summarizer"),
            trigger=[("tokens", 60_000), ("messages", 50)],
            keep=("messages", 20),
        ),
        ContextEditingMiddleware(
            edits=[ClearToolUsesEdit(trigger=80_000, keep=5)],
        ),
        ToolRetryMiddleware(
            tools=["run_linter", "run_tests"],
            max_retries=2,
            on_failure="return_message",
        ),
    ],
)
```

---

## Reference

- [LangChain prebuilt middleware docs](https://docs.langchain.com/oss/python/langchain/middleware/built-in)
- `src/legacy_modernizer/graphs/subagents/` — subagent implementations
- `src/legacy_modernizer/graphs/llm_utils.py` — current invocation wrapper (to be replaced)
- `docs/TECHNICAL_DESIGN_MVP.md` — overall pipeline architecture

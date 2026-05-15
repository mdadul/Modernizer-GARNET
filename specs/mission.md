# Mission — Legacy Modernizer (GARNET)

## Purpose

Legacy Modernizer is a self-hosted AI platform that discovers and modernizes legacy code across many repositories — autonomously, incrementally, and safely. It turns months of manual refactoring into a steady, operator-supervised trickle of small, human-reviewed PRs.

## Core problem

Large codebases accumulate legacy patterns (unsafe SQL, deprecated libraries, poor layering, outdated test frameworks). Manual modernization rarely scales: the risk is too high, the review burden too large, and the scope too wide to tackle in one sprint. Engineers defer it indefinitely.

## What we do

Given a repository and a YAML profile describing what "legacy" looks like and what "modern" looks like, Legacy Modernizer:

1. **Discovers** legacy findings by scanning the codebase (ripgrep + pattern matching) and refining results with an LLM.
2. **Plans** the safest fix for each finding, analyzing risk and blast radius before touching any code.
3. **Implements** the change — running Planner → Analyst → Architect → Engineer subagents via LangGraph.
4. **Opens a PR** with a clear body (impact, risk, validation), then waits for a human to review and merge.

No auto-merge. No batch refactors. One change at a time, with every step auditable.

## Guiding principles

| Principle | What it means in practice |
|-----------|--------------------------|
| **Safety first** | Every file write is path-checked. Every LLM output is schema-validated. Humans merge all PRs. |
| **Incremental by default** | One task per worker invocation. Quotas cap daily/weekly discover and worker activity. |
| **Profile-driven** | All behavior is configured per repo in a YAML profile. No hardcoded assumptions about language or stack. |
| **Operator in control** | The web dashboard and REST API are the primary control plane. The autonomous scheduler is opt-in. |
| **Auditable** | Every run appends to `worker_runs.jsonl`. Backlog state lives on a dedicated state branch. LangSmith tracing is opt-in. |
| **No vendor lock-in on LLM** | AWS Bedrock is the default; the `LlmClient` abstraction allows other providers. |

## Definition of success

A steady pipeline of **small, mergeable PRs** on real repositories — each addressing one legacy pattern, each passing CI, each reviewed and merged by a human — with the operator spending time on review rather than on finding and scoping the work.

# Agentic AI Design Patterns — Modernizer-GARNET

Reference: [Google Cloud — Choose a design pattern for your agentic AI system](https://cloud.google.com/architecture/choose-design-pattern-agentic-ai-system)

---

## Pattern Inventory

| # | Pattern | Status | Location in code |
|---|---------|--------|-----------------|
| 1 | **Single Agent** | Used (legacy path) | `worker.py` `_engineer_node` when `subagents.enabled: false` |
| 2 | **Multi-Agent Sequential** | Used (core) | Outer worker graph: `pick → impact_gate → supervisor → code_review → pr → validate → finalize` |
| 3 | **Multi-Agent Parallel** | Partial | `autonomous_scheduler.py` submits all eligible repos per tick; `MODERNIZER_MAX_CONCURRENT_JOBS` controls concurrency |
| 4 | **Multi-Agent Loop** | Used | `engineer.py` — linter feedback rounds up to `max_engineer_rounds` |
| 5 | **Review & Critique** | Added ✅ | `code_review` node (`worker.py`) + `subagents/code_reviewer.py` |
| 6 | **Iterative Refinement** | Used | `engineer.py` multi-round with linter; `engineer_self_review` follow-up pass |
| 7 | **Coordinator** | Used (core) | `supervisor.py` — dispatcher to planner/analyst/architect/engineer as tool calls |
| 8 | **Hierarchical Task Decomp** | Used | Scheduler → Worker → Supervisor → Subagents (3-level hierarchy) |
| 9 | **Swarm** | Not used | — |
| 10 | **ReAct** | Used | All tool-use subagents: planner, analyst, engineer (thought → tool → observe loop) |
| 11 | **Human-in-the-Loop** | Future work | Planned: `publish_mode: human_approve` before `_apply_and_pr` |
| 12 | **Custom Logic** | Used (core) | `worker.py` conditional routing: impact gate, analyst veto, scope checks, validation policy |

---

## System Architecture

```mermaid
flowchart TD
    subgraph Scheduler["🕐 Autonomous Scheduler (45s tick)"]
        TICK[_tick\nfor each repo] -->|eligible| SUBMIT[start_agent_job]
    end

    subgraph API["🌐 FastAPI Layer :8765"]
        REST["POST /api/dashboard/repos/{id}/agent-jobs"] --> JOB[AgentJob\nThread Pool]
        SSE["GET /agent-jobs/{id}/stream\nSSE events"] -.->|reads| JOB
    end

    subgraph Discovery["🔍 Discovery Pipeline"]
        SCAN[regex scanner] --> REFINE[LLM refine\n& rerank] --> MERGE[merge backlog\njson_store]
    end

    subgraph Worker["⚙️ Worker Pipeline — LangGraph StateGraph"]
        PICK[pick task] --> GATE[impact gate\nblast radius check]
        GATE -->|no-go| FNP[finalize_no_pr]
        GATE -->|go + subagents.enabled| SUP[supervisor node]
        GATE -->|go, legacy| ENG0[engineer node\ndirect]
        SUP --> CR[code_review node]
        ENG0 --> CR
        CR -->|approved| PR[apply & open PR\ngit branch + push]
        CR -->|rejected| FNP
        PR --> VAL[validate\nprofile steps]
        VAL --> POL[validation_policy\ndraft or comment]
        POL --> SLK[notify Slack]
        SLK --> FIN[finalize\nupdate backlog]
    end

    subgraph Supervisor["🧠 Supervisor — Coordinator Pattern"]
        PT[planner_tool\nmap scope] --> AT[analyst_tool\nrisk + go/no_go]
        AT -->|go| ART[architect_tool\nrefactoring plan]
        ART --> ET[engineer_tool\nfile changes]
        ET --> CRT[code_reviewer\nvalidate output]
    end

    subgraph Integrations["🔌 Integrations"]
        BEDROCK[AWS Bedrock\nClaude via langchain-aws]
        GITHUB[GitHub REST + gh CLI]
        SLACKINT[Slack Webhook]
        RG[ripgrep\nimpact analysis]
    end

    SUBMIT --> Discovery
    SUBMIT --> Worker
    JOB --> Worker
    SUP -.->|tool calls| Supervisor
    Supervisor -.->|invoke_llm| BEDROCK
    Worker -.-> GITHUB
    Worker -.-> SLACKINT
    Worker -.-> RG
```

---

## Worker Pipeline (Detailed)

```mermaid
flowchart TD
    START([START]) --> PICK

    PICK[pick_task\nselect queued task\npriority + filters] -->|stop=True| END1([END])
    PICK -->|task found| GATE

    GATE[impact_gate\nripgrep blast radius\ncaller count check]
    GATE -->|too_many_callers\nor blast_radius| FNP
    GATE -->|critical_path block| FNP
    GATE -->|critical_path draft| SUP
    GATE -->|go + subagents.enabled| SUP
    GATE -->|go, legacy| ENG

    SUP[supervisor_node\nCoordinator Pattern\nplanner→analyst→architect→engineer]
    SUP -->|analyst_go=false\nor supervisor_error| FNP
    SUP -->|engineer_error| FDRY
    SUP -->|no file_changes| FNP
    SUP -->|file_changes ready| CR

    ENG[engineer_node\nSingle Agent\nlinter feedback loop]
    ENG -->|engineer_error| FDRY
    ENG -->|dry_run| FDRY
    ENG -->|no file_changes| FNP
    ENG -->|file_changes ready| CR

    CR[code_review_node\nReview & Critique Pattern\nscope + security + coherence]
    CR -->|approved| PR
    CR -->|rejected + code_review_rejected in gate_reasons| FNP
    CR -->|dry_run| FDRY

    PR[apply_and_pr\ncheckout branch\nwrite files + git commit\npush + open PR]
    PR --> VAL

    VAL[validate_node\nrun profile validation_steps\nphp -l, composer test etc.]
    VAL --> POL

    POL[validation_policy_node\non_validation_failure:\ncomment_pr or draft_pr]
    POL --> SLK

    SLK[notify_slack_node\nBlock Kit message\nPR URL + validation status]
    SLK --> FIN

    FIN[finalize\nupdate backlog status\nappend worker_runs.jsonl] --> END2([END])

    FNP[finalize_no_pr\nstatus=blocked\nrecord gate_reasons] --> END3([END])
    FDRY[finalize_dry\ndry_run or engineer_error\nrecord outcome] --> END4([END])
```

---

## Supervisor — Coordinator Pattern

The supervisor (`supervisor.py`) is a `create_agent` with four tools. It is the **coordinator** that decomposes the modernization task and dispatches to specialized subagents.

```mermaid
flowchart LR
    USER["Worker pipeline\ncalls supervisor.invoke()"]

    subgraph SUP["Supervisor Agent — create_agent"]
        direction TB
        SYS["System prompt:\n1. planner_tool — always first\n2. analyst_tool — always\n3. architect_tool — only if go\n4. engineer_tool — after architect"]
        LLM["Claude claude-sonnet-4-5\nwith ModelRetryMiddleware\nModelCallLimitMiddleware run_limit=20"]
    end

    subgraph Tools["Tool Calls → Subagents"]
        PT["planner_tool()\nrun_planner()\nmap scope + blast radius\nreads files, searches code"]
        AT["analyst_tool()\nrun_analyst()\nrisk score + go/no_go\ntool-use with code search"]
        ART["architect_tool()\nrun_architect()\nfiles_to_touch + subtasks\nrefactoring_plan"]
        ET["engineer_tool()\nrun_engineer()\nfile_changes list\nlinter feedback loops"]
    end

    subgraph Store["InMemoryStore\nnamespace: (pipeline, task_id)"]
        SP[planner_payload]
        SA[analyst_report\nanalyst_go]
        SAR[architect_payload]
        SE[engineer_output]
    end

    USER --> SUP
    SUP -->|tool call 1| PT
    PT -->|writes| SP
    SUP -->|tool call 2| AT
    AT -->|reads| SP
    AT -->|writes| SA
    SUP -->|tool call 3 if go| ART
    ART -->|reads| SP
    ART -->|reads| SA
    ART -->|writes| SAR
    SUP -->|tool call 4| ET
    ET -->|reads| SAR
    ET -->|writes| SE
    SUP -->|returns results| USER
```

---

## Autonomous Scheduler — Parallel Pattern

```mermaid
flowchart TD
    SCHED["Autonomous Scheduler\nbackground thread\npoll every 45s"]

    subgraph TICK["_tick() — each 45s"]
        LOAD[load repo catalog] --> ITER[iterate all repos]
        ITER --> CHECK{eligible?\nautonomous_enabled\nnot busy\ninterval elapsed\nquota allows}
        CHECK -->|yes| DECIDE[decide_autonomous_job\nrun_cycle or worker_only]
        CHECK -->|no| SKIP[skip\nlog reason]
        DECIDE --> START_JOB[start_agent_job\nqueues to thread pool]
    end

    subgraph POOL["Thread Pool — MODERNIZER_MAX_CONCURRENT_JOBS (default: 2)"]
        T1[Job Thread 1\nrepo-A run_cycle]
        T2[Job Thread 2\nrepo-B run_cycle]
        T3[Job Thread 3\nrepo-C — waits for slot]
    end

    SCHED --> TICK
    START_JOB --> POOL

    note1["⚡ All eligible repos are submitted\nin the same tick. The semaphore\nlimits concurrent execution.\nSet MODERNIZER_MAX_CONCURRENT_JOBS=4\nto allow more parallel discovery runs."]
```

---

## Full Modernization Lifecycle — Sequence

```mermaid
sequenceDiagram
    participant SCH as Scheduler / API
    participant WRK as Worker Graph
    participant SUP as Supervisor
    participant PLN as Planner
    participant ANL as Analyst
    participant ARC as Architect
    participant ENG as Engineer
    participant REV as Code Reviewer
    participant GIT as GitHub
    participant SLK as Slack

    SCH->>WRK: invoke(task, repo_root, profile)
    WRK->>WRK: pick_task — select top queued task
    WRK->>WRK: impact_gate — ripgrep blast radius
    alt subagents.enabled
        WRK->>SUP: supervisor_node
        SUP->>PLN: planner_tool() → run_planner
        PLN-->>SUP: scope_summary, related_files, risk_areas
        SUP->>ANL: analyst_tool() → run_analyst
        ANL-->>SUP: risk_notes, failure_modes, go_recommendation
        alt analyst_go = true
            SUP->>ARC: architect_tool() → run_architect
            ARC-->>SUP: files_to_touch, subtasks, refactoring_plan
            SUP->>ENG: engineer_tool() → run_engineer
            ENG->>ENG: multi-round linter feedback loop
            ENG-->>SUP: file_changes, refactor_summary
        end
        SUP-->>WRK: file_changes, analyst/architect payloads
    else legacy path
        WRK->>ENG: engineer_node (no subagents)
        ENG-->>WRK: file_changes
    end
    WRK->>REV: code_review_node (if code_review_enabled)
    REV-->>WRK: approved / rejected + feedback
    alt approved
        WRK->>GIT: checkout branch, write files, commit, push, open PR
        GIT-->>WRK: pr_url
        WRK->>WRK: validate_node — run profile validation_steps
        WRK->>GIT: validation_policy — comment or draft if failed
        WRK->>SLK: notify PR created
    end
    WRK->>WRK: finalize — update backlog status, append runs log
```

---

## Gap Analysis

| Gap | Pattern | Before | After |
|-----|---------|--------|-------|
| No AI review of generated code | Review & Critique (#5) | Engineer output went directly to `_apply_and_pr` — scope violations and empty patches were only caught by file-write checks | `code_review` node validates file scope, coherence, and security before any files are written. Opt-in via `subagents.code_review_enabled: true` |
| Fixed concurrency limit | Multi-Agent Parallel (#3) | `_MAX_CONCURRENT_AGENT_JOBS = 2` was hardcoded — no way to scale for large repo fleets | `MODERNIZER_MAX_CONCURRENT_JOBS` env var controls the semaphore. Default stays 2; set higher to parallelize discovery jobs across repos |
| Human approval before write | Human-in-the-Loop (#11) | No pause point — AI writes files immediately after supervisor completes | **Future work**: `publish_mode: human_approve` with LangGraph `interrupt()` before `_apply_and_pr`. Infrastructure (profile field, node position) is ready |

---

## Configuration Reference

### Enable code review
```yaml
# data/profiles/my-repo.yaml
subagents:
  enabled: true
  code_review_enabled: true   # AI reviews file_changes before PR is created
```

### Increase parallel job concurrency
```bash
# .env or environment
MODERNIZER_MAX_CONCURRENT_JOBS=4   # default: 2
```

### Model used by code reviewer
The code reviewer shares the analyst model (`bedrock.analyst_model_id`). It does not use tool-use — a single LLM call with structured JSON output.

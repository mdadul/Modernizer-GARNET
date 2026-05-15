"""Pydantic models for repo profile YAML."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class SubagentConfig(BaseModel):
    """Multi-step LLM roles (Analyst → Architect → Engineer) inside the worker."""

    enabled: bool = True
    analyst_veto_enabled: bool = True
    """If True, Analyst `go_recommendation: no_go` blocks the task after numeric gate passed."""
    run_llm_in_dry_run: bool = False
    """When False, dry_run uses stubs (no Bedrock spend)."""
    max_file_context_chars: int = 12000
    """Max characters of file context passed to Analyst/Architect/Engineer."""
    max_engineer_rounds: int = 1
    """When >1 and Architect emitted subtasks, run Engineer once per subtask (capped) and merge."""
    relax_architect_scope_if_empty: bool = True
    """If Architect path filter removes all proposed edits, re-apply repo-safe paths only once."""
    planner_enabled: bool = True
    """Run the Planner subagent before Analyst to map full codebase scope with tool use."""
    max_tool_calls_per_agent: int = 12
    """Per-agent cap on LLM tool call rounds (separate from task-level max_tool_calls_per_task)."""
    engineer_self_review: bool = True
    """After generating file_changes, run one follow-up LLM call to verify all subtasks \
are addressed and fix any gaps before the PR step."""
    use_builtin_tools: bool = False
    """Use Anthropic's native bash + text_editor tools for analysis agents \
(planner/analyst/architect). Requires anthropic[bedrock] and AWS credentials."""
    engineer_generate_tests: bool = False
    """After engineering rounds, run a focused test-generation pass that creates or updates \
test files for the changed code. Uses the same LLM with a test-focused system prompt."""
    engineer_max_retry_empty: int = 1
    """If the engineer produces an empty file_changes array (not an explicit skip), retry up \
to this many times with a more directive prompt before giving up."""
    code_review_enabled: bool = False
    """Run an AI code-review pass on engineer output before opening the PR. Checks scope
compliance, non-empty changes, coherence with the architect plan, and obvious security issues."""


class RepoOperatorContextConfig(BaseModel):
    """Discover repo-local agent markdown (Cursor skills, rules, AGENTS.md) for prompts."""

    globs: list[str] = Field(
        default_factory=list,
        description="Relative glob patterns from repo root; empty uses built-in defaults.",
    )
    max_files: int = 24
    max_total_chars: int = 32_000
    per_file_max_chars: int = 12_000


class AgentsConfig(BaseModel):
    """LLM agents outside the worker: discovery refinement."""

    discovery_llm_enabled: bool = True
    """After regex scan, optionally refine/rank findings with Bedrock before backlog merge."""


class GuardrailsConfig(BaseModel):
    """Limits and path policies for production agent runs."""

    max_llm_user_chars: int = 56_000
    """Hard cap on user-portion of Bedrock prompts (system prompt is not counted)."""
    discovery_max_findings_per_llm_batch: int = 72
    """Max findings sent to discovery refinement in one Bedrock call."""
    discovery_snippet_chars: int = 240
    intent_discovery_max_tasks: int = 20
    """Max findings the IntentDiscoveryAgent may return (LLM ranks by importance)."""
    intent_discovery_max_tool_calls: int = 30
    """Max ReAct tool-call rounds for the IntentDiscoveryAgent."""
    blocked_path_substrings: list[str] = Field(
        default_factory=lambda: [
            ".env",
            ".pem",
            "id_rsa",
            "credentials",
            "secrets.",
            "/.ssh/",
            "token.json",
            "kubeconfig",
        ]
    )
    """Relative paths containing any of these (case-insensitive) are refused for writes."""
    max_repo_read_bytes: int = 200_000
    """Default max bytes for bounded repo reads (agent tools)."""
    max_engineer_file_bytes: int = 750_000
    """Max UTF-8 bytes per file body in Engineer `file_changes`."""
    max_patch_files_per_task: int = 32
    """After sanitize, keep at most this many distinct paths (excess dropped with warning)."""
    max_tool_calls_per_task: int = 48
    """Budget for deterministic prefetch tool steps (reads + search hits)."""
    engineer_prefetch_max_chars: int = 24_000
    """Max characters of gathered rg/file context appended before Engineer."""
    bedrock_timeout_sec: int = 120
    """Read timeout (seconds) for the Bedrock boto3 client used by ChatBedrockConverse."""
    write_glob_allowlist: list[str] = Field(
        default_factory=list,
        description=(
            "If non-empty, only repo-relative paths matching at least one glob may be written."
        ),
    )


class ModernizationConfig(BaseModel):
    """Org-wide target stack and principles for Analyst / Architect / Engineer."""

    target_php: str = "8.2"
    """Label for target PHP level (e.g. 8.2 or 8.3)."""
    framework: str = ""
    """Optional: Symfony, Laravel, Laminas, plain PHP, etc."""
    principles: list[str] = Field(
        default_factory=lambda: [
            "Prefer explicit types and clear error handling over silent failures.",
            "Prefer dependency injection or constructor injection over global state when "
            "touching new code.",
            "Avoid introducing new deprecated PHP extensions or removed functions.",
        ]
    )
    libraries_preferred: list[str] = Field(
        default_factory=list,
        description="e.g. 'PDO for SQL', 'symfony/console for CLI'",
    )
    reference_urls: list[str] = Field(
        default_factory=list,
        description="Links to internal style guides or PHP.net migration notes.",
    )
    composer_path: str = "composer.json"
    infer_runtime_from_composer: bool = True
    """If True, parse composer.json for require.php / platform.php and mention in prompts."""
    enforce_strict_types: bool = False
    """If True, Engineer is instructed to add declare(strict_types=1) when rewriting PHP files."""
    contributing_path: str = ""
    """Optional repo-relative path to CONTRIBUTING or style intro (bounded read into prompts)."""
    style_guide_globs: list[str] = Field(
        default_factory=list,
        description="Optional globs for style docs; first matches read with per-file cap.",
    )


class PatternSpec(BaseModel):
    """Single detectable legacy pattern for deterministic ripgrep scanning."""

    id: str
    description: str = ""
    regex: str
    include_globs: list[str] = Field(default_factory=lambda: ["**/*.py"])
    exclude_globs: list[str] = Field(default_factory=list)
    severity: Literal["info", "warning", "error"] = "warning"
    priority: int = 100
    modern_equivalent: str = ""
    migration_hints: list[str] = Field(default_factory=list)
    avoid_in_fix: list[str] = Field(default_factory=list)


class ImpactRecipe(BaseModel):
    """Ripgrep-style caller discovery hints."""

    id: str
    rg_args: list[str] = Field(
        default_factory=list,
        description="Extra ripgrep arguments after `rg` (e.g. pattern, path).",
    )


class GateThresholds(BaseModel):
    max_callers: int = 50
    max_blast_radius: int = 200
    critical_path_keywords: list[str] = Field(
        default_factory=lambda: ["payment", "auth", "checkout", "billing"]
    )


class ValidationStep(BaseModel):
    """Shell validation recipe step."""

    id: str
    command: str
    timeout_sec: int = 300


class HumanLoopConfig(BaseModel):
    """How code leaves the machine: drafts, ready PRs, or branch-only for human PR creation."""

    publish_mode: Literal["draft_pr", "ready_pr", "branch_only"] = "draft_pr"
    """draft_pr = draft PR (default). ready_pr = normal PR. branch_only = push, no PR."""
    critical_path_publish: Literal["block", "draft_only", "allow"] = "draft_only"
    """critical_path: block task, force draft PR, or allow without extra gate."""
    pr_reviewers: list[str] = Field(
        default_factory=list,
        description="GitHub usernames to request on the PR (REST + gh).",
    )
    review_checklist: list[str] = Field(
        default_factory=list,
        description="Bullets appended to the PR body for human reviewers.",
    )


class AutonomyConfig(BaseModel):
    """Preflight and safety rails so unattended runs do not clobber local state."""

    preflight_enabled: bool = True
    require_clean_worktree: bool = True
    """If True, refuse to run when `git status --porcelain` is non-empty."""
    git_fetch_before_pick: bool = True
    """If True, run `git fetch origin` once before processing tasks."""


class GitHubIntegration(BaseModel):
    base_branch: str = "main"
    pr_labels: list[str] = Field(default_factory=lambda: ["automated", "legacy-modernizer"])
    branch_prefix: str = "agent/modernize"
    """Default prefix when branch_name_template is unset."""
    branch_name_template: str = Field(
        default="",
        description=(
            "If set, agent branch name; else `{branch_prefix}-{task_short}`. "
            "Placeholders: {prefix}, {task_short}, {pattern_slug}, {iso_week}, {date}."
        ),
    )
    repository: str = ""
    """If set (owner/repo), used instead of GITHUB_REPOSITORY env (typical on a server agent)."""
    use_gh_cli: bool = True
    """Use local `git push origin` + `gh pr create` (requires `gh` on PATH with `gh auth login`).
    Set to False only when running in CI/CD with GH_TOKEN / GITHUB_TOKEN and no `gh` binary."""
    remote_name: str = "origin"
    """Remote for fetch/pull before branching."""
    sync_before_task: bool = False
    """If True, fetch remote and update local base_branch before creating the agent branch."""
    sync_strategy: Literal["ff-only", "merge", "rebase"] = "ff-only"
    """How to integrate remote base into the local checkout before branching."""


class SlackIntegration(BaseModel):
    """Post PR links to Slack via Incoming Webhook (recommended on servers)."""

    enabled: bool = False
    notify_on_pr: bool = True
    """Send a message when a PR URL is available (after open, before finalize backlog write)."""
    webhook_env_var: str = "SLACK_WEBHOOK_URL"
    """Environment variable name holding the webhook URL (secret on the host, not in YAML)."""
    bot_username: str = "legacy-modernizer"
    """Optional display name for the webhook post."""


class BedrockThinkingConfig(BaseModel):
    """Extended thinking settings for Claude 3.7+ on Bedrock."""

    enabled: bool = False
    budget_tokens: int = 8000
    """Token budget for thinking (must be strictly less than max_tokens)."""


class BedrockIntegration(BaseModel):
    region: str | None = None
    model_id: str = "us.anthropic.claude-sonnet-4-6"
    """Default model used when no per-role override is set."""
    max_tokens: int = 16000
    thinking: BedrockThinkingConfig = Field(default_factory=BedrockThinkingConfig)

    # Per-role model overrides — empty string falls back to model_id.
    # Tier assignments: light → haiku-4-5, medium → sonnet-4-5, heavy → sonnet-4-6
    planner_model_id: str = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
    """Planner: codebase scope mapping (medium tier — tool-heavy exploration)."""
    analyst_model_id: str = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
    """Analyst: risk assessment + go/no-go gate (medium tier — structured reasoning)."""
    architect_model_id: str = "us.anthropic.claude-sonnet-4-6"
    """Architect: concrete refactor plan with code patterns (heavy tier)."""
    engineer_model_id: str = "us.anthropic.claude-sonnet-4-6"
    """Engineer: full-file code generation (heavy tier — most capable model)."""
    discovery_model_id: str = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    """Discovery: finding refinement and ranking (light tier — classification only)."""
    intent_discovery_model_id: str = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
    """Intent Discovery: ReAct agent for task discovery (medium tier)."""


class PersistenceConfig(BaseModel):
    backend: Literal["json", "sqlite"] = "json"
    backlog_path: str = "data/processed/backlog.json"
    runs_log_path: str = "data/processed/worker_runs.jsonl"


class OrchestrationConfig(BaseModel):
    """Macro agent rate limits (None = unlimited). Counters live in dashboard store per repo."""

    max_discover_runs_per_day: int | None = None
    max_discover_runs_per_week: int | None = None
    max_worker_tasks_per_day: int | None = None
    max_pr_review_cycles_per_day: int | None = None


class Policies(BaseModel):
    tasks_per_invocation: int = 1
    dry_run: bool = False
    max_findings_per_discover: int = 500
    on_validation_failure: Literal["comment_pr", "draft_pr", "noop"] = "comment_pr"
    worker_collection_month: str = ""
    """If non-empty (YYYY-MM), pick only queued tasks whose meta.collection_month matches."""
    worker_target_week: str = ""
    """If non-empty (e.g. 2026-W20), pick only queued tasks whose meta.target_week matches."""


class LanguageDetectionConfig(BaseModel):
    """Auto-detection of repository language from config files and extensions."""

    auto_detect: bool = True
    """Scan composer.json, package.json, pyproject.toml etc. to infer language."""
    override_language: str = ""
    """Force a specific language (e.g. 'python', 'javascript', 'php'). Skips auto-detection."""


class RepoProfile(BaseModel):
    """Full repository modernization profile."""

    name: str
    language: str = "auto"
    language_detection: LanguageDetectionConfig = Field(default_factory=LanguageDetectionConfig)
    patterns: list[PatternSpec] = Field(default_factory=list)
    impact_recipes: list[ImpactRecipe] = Field(default_factory=list)
    gate_thresholds: GateThresholds = Field(default_factory=GateThresholds)
    human_loop: HumanLoopConfig = Field(default_factory=HumanLoopConfig)
    autonomy: AutonomyConfig = Field(default_factory=AutonomyConfig)
    validation_steps: list[ValidationStep] = Field(default_factory=list)
    github: GitHubIntegration = Field(default_factory=GitHubIntegration)
    bedrock: BedrockIntegration = Field(default_factory=BedrockIntegration)
    persistence: PersistenceConfig = Field(default_factory=PersistenceConfig)
    policies: Policies = Field(default_factory=Policies)
    subagents: SubagentConfig = Field(default_factory=SubagentConfig)
    agents: AgentsConfig = Field(default_factory=AgentsConfig)
    guardrails: GuardrailsConfig = Field(default_factory=GuardrailsConfig)
    modernization: ModernizationConfig = Field(default_factory=ModernizationConfig)
    slack: SlackIntegration = Field(default_factory=SlackIntegration)
    orchestration: OrchestrationConfig = Field(
        default_factory=OrchestrationConfig,
        description="Optional caps for discover/worker/pr-review jobs (dashboard counters).",
    )
    repo_operator_context: RepoOperatorContextConfig = Field(
        default_factory=RepoOperatorContextConfig,
        description="Globs and caps for repo-local operator markdown injected into LLM prompts.",
    )

    @classmethod
    def load(cls, path: str | Path) -> RepoProfile:
        p = Path(path)
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Profile must be a mapping: {p}")
        return cls.model_validate(raw)

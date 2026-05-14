import { z } from 'zod'

export const PatternIntentSchema = z.object({
  id: z.string(),
  legacy_label: z.string(),
  modern_approach: z.string(),
  notes: z.string(),
})

export const StoredRepoSchema = z.object({
  id: z.string(),
  name: z.string(),
  repo_root: z.string(),
  profile_path: z.string(),
  backlog_path: z.string().nullable(),
  runs_log_path: z.string().nullable(),
  github_repository: z.string().nullable().optional(),
  analysis_guidance: z.string().nullable().optional(),
  pattern_intents: z.array(PatternIntentSchema).default([]),
  pattern_doc_paths: z.array(z.string()).optional().default([]),
  governance_output_path: z.string().nullable().optional(),
  agent_collection_month: z.string().nullable().optional(),
  agent_collection_week: z.string().nullable().optional(),
  agent_worker_target_week: z.string().nullable().optional(),
  agent_max_new_tasks: z.number().nullable().optional(),
  agent_autonomous_enabled: z.boolean().optional().default(false),
  agent_interval_seconds: z.number().optional().default(3600),
  agent_last_cycle_at: z.string().nullable().optional(),
  agent_last_failed_at: z.string().nullable().optional(),
  agent_quota_day_utc: z.string().nullable().optional(),
  agent_quota_week_iso: z.string().nullable().optional(),
  agent_quota_discover_day: z.number().optional().default(0),
  agent_quota_discover_week: z.number().optional().default(0),
  agent_quota_worker_tasks_day: z.number().optional().default(0),
  agent_quota_pr_review_day: z.number().optional().default(0),
  agent_orchestration_max_discover_per_day: z.number().nullable().optional(),
  agent_orchestration_max_discover_per_week: z.number().nullable().optional(),
  agent_orchestration_max_worker_tasks_per_day: z.number().nullable().optional(),
  agent_orchestration_max_pr_review_cycles_per_day: z.number().nullable().optional(),
  agent_webhook_last_at: z.string().nullable().optional(),
  created_at: z.string(),
  updated_at: z.string(),
})

export const DashboardReposResponseSchema = z.object({
  repos: z.array(StoredRepoSchema),
})

export const RepoEnvelopeSchema = z.object({
  repo: StoredRepoSchema,
})

export const HealthResponseSchema = z.object({
  ok: z.boolean(),
  workspace_root: z.string().nullable().optional(),
  workspace_enforced: z.boolean().optional(),
  dashboard_catalog: z.string().optional(),
  autonomous_scheduler_poll_seconds: z.number().optional(),
  autonomous_repos_enabled: z.number().optional(),
  autonomous_repos_busy: z.number().optional(),
})

export const RecoverStaleResponseSchema = z.object({
  recovered_tasks: z.number(),
  backlog: z.string(),
})

export const BoardTaskSchema = z.object({
  task_id: z.string(),
  status: z.string(),
  kanban_column: z.enum(['todo', 'doing', 'review', 'done', 'attention']),
  pattern_id: z.string(),
  priority: z.number(),
  findings_count: z.number(),
  pr_url: z.string().nullable(),
  branch_name: z.string().nullable(),
  last_error: z.string().nullable(),
  headline: z.string(),
  meta: z.record(z.string(), z.unknown()).default({}),
})

export const FindingSchema = z.object({
  id: z.string(),
  file_path: z.string(),
  line: z.coerce.number(),
  pattern_id: z.string(),
  snippet: z.string(),
  snippet_hash: z.string(),
  severity: z.string(),
})

export const WorkerRunRecordSchema = z
  .object({
    run_id: z.string(),
    task_id: z.string(),
    started_at: z.string(),
    outcome: z.string(),
    pr_url: z.string().nullable().optional(),
    log_ref: z.string().nullable().optional(),
    failure_stage: z.string().nullable().optional(),
    detail: z.string().nullable().optional(),
  })
  .passthrough()

export const BacklogTaskDetailSchema = BoardTaskSchema.extend({
  findings: z.array(FindingSchema),
  content_hash: z.string(),
})

export const BacklogTaskDetailResponseSchema = z.object({
  task: BacklogTaskDetailSchema,
  worker_runs: z.array(WorkerRunRecordSchema),
  runs_log_path: z.string().optional(),
})

export const BacklogBoardResponseSchema = z.object({
  tasks: z.array(BoardTaskSchema),
  hint: z.string(),
  updated_at: z.string(),
  backlog_path: z.string().optional(),
  runs_log_path: z.string().optional(),
})

export const DeleteRepoResponseSchema = z.object({
  ok: z.boolean(),
})

/** POST `/api/dashboard/repos/{id}/analyze-jobs` success body (extra keys ignored). */
export const AnalyzeJobStartResponseSchema = z
  .object({
    stream_url: z.string(),
  })
  .passthrough()

export const AgentPreflightResponseSchema = z.object({
  ok: z.boolean(),
  errors: z.array(z.string()),
  warnings: z.array(z.string()),
  bedrock_configured: z.boolean(),
  profile_name: z.string().optional(),
  tasks_per_invocation: z.number().optional(),
})

export const AgentJobStartResponseSchema = z.object({
  job_id: z.string(),
  poll_url: z.string(),
  stream_url: z.string(),
})

export const AgentJobStatusSchema = z.object({
  id: z.string(),
  repo_id: z.string(),
  kind: z.string(),
  dry_run: z.boolean(),
  status: z.enum(['queued', 'running', 'completed', 'failed']),
  error: z.string().nullable(),
  summary: z.record(z.string(), z.unknown()).nullable().optional(),
  event_count: z.number(),
})

export const FromGitHubSetupSchema = z.object({
  github_repository: z.string(),
  detected_language: z.string(),
  default_branch: z.string(),
  clone_hint: z.string().optional(),
})

export const CloneJobStartResponseSchema = z.object({
  job_id: z.string(),
  status: z.string(),
  stream_url: z.string(),
})

export const FromGitHubResponseSchema = z.object({
  repo: StoredRepoSchema,
  setup: FromGitHubSetupSchema,
})

export type CloneJobStartResponse = z.infer<typeof CloneJobStartResponseSchema>
export type StoredRepo = z.infer<typeof StoredRepoSchema>
export type PatternIntent = z.infer<typeof PatternIntentSchema>
export type BacklogBoardResponse = z.infer<typeof BacklogBoardResponseSchema>
export type BacklogTaskDetailResponse = z.infer<typeof BacklogTaskDetailResponseSchema>

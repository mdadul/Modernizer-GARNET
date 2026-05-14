import { useQuery } from '@tanstack/react-query'
import { AlertCircle, ExternalLink, GitBranch, GitPullRequest, History, Loader2, RefreshCw } from 'lucide-react'
import type { ReactNode } from 'react'

import { fetchJsonParsed } from '@/api/client'
import { BacklogTaskDetailResponseSchema } from '@/api/schemas'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Separator } from '@/components/ui/separator'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { cn } from '@/lib/utils'

function statusAccentClass(status: string): string {
  switch (status) {
    case 'queued':      return 'bg-[#D1D5DB]'
    case 'in_progress': return 'bg-[#FBBF24]'
    case 'done':        return 'bg-[#4ADE80]'
    case 'blocked':     return 'bg-[#FB923C]'
    case 'error':       return 'bg-[#F87171]'
    default:            return 'bg-[#C8CDE0]'
  }
}

function outcomeBadgeClass(outcome: string): string {
  if (outcome === 'done') return 'border-[#86EFAC] bg-[#DCFCE7] text-[#16A34A]'
  if (outcome === 'error' || outcome === 'blocked') return 'border-[#FCA5A5] bg-[#FEE2E2] text-[#DC2626]'
  if (outcome.startsWith('dry_run')) return 'border-[#FCD34D] bg-[#FEF3C7] text-[#D97706]'
  return 'border-[#C8CDE0] bg-[#F8F9FC] text-[#6B7490]'
}

function statusBadgeClass(status: string): string {
  switch (status) {
    case 'queued':
      return 'border-[#C8CDE0] bg-[#F8F9FC] text-[#6B7490]'
    case 'in_progress':
      return 'border-[#C7CCEE] bg-[#EEF0FB] text-[#4051BF]'
    case 'done':
      return 'border-[#86EFAC] bg-[#DCFCE7] text-[#16A34A]'
    case 'blocked':
      return 'border-[#FCD34D] bg-[#FEF3C7] text-[#D97706]'
    case 'error':
      return 'border-[#FCA5A5] bg-[#FEE2E2] text-[#DC2626]'
    default:
      return 'border-[#E2E5EF] bg-[#F8F9FC] text-[#9AA3BE]'
  }
}

function SectionHeading({ id, children }: { id: string; children: ReactNode }) {
  return (
    <div className="flex items-center gap-2">
      <span className="h-3.5 w-0.5 rounded-full bg-[#4051BF]" aria-hidden />
      <h3 id={id} className="text-xs font-semibold text-[#374151]">
        {children}
      </h3>
    </div>
  )
}

export function TaskDetailSheet({
  repoId,
  taskId,
  open,
  onOpenChange,
}: {
  repoId: string | null
  taskId: string | null
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const enabled = Boolean(repoId && taskId && open)
  const detailQuery = useQuery({
    queryKey: ['backlog-task', repoId, taskId],
    queryFn: () =>
      fetchJsonParsed(
        `/api/dashboard/repos/${encodeURIComponent(repoId!)}/backlog-tasks/${encodeURIComponent(taskId!)}`,
        BacklogTaskDetailResponseSchema,
      ),
    enabled,
    refetchInterval: (q) => (q.state.data?.task.status === 'in_progress' ? 5000 : false),
  })

  const task = detailQuery.data?.task
  const runs = detailQuery.data?.worker_runs ?? []

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="right"
        className="flex h-[100dvh] max-h-[100dvh] w-full flex-col overflow-hidden border-[#E2E5EF] bg-white p-0 sm:max-w-2xl lg:max-w-3xl"
      >
        {/* Status accent bar */}
        <div
          className={cn(
            'h-1 w-full shrink-0 transition-colors duration-300',
            task ? statusAccentClass(task.status) : 'bg-[#E2E5EF]',
          )}
          aria-hidden
        />

        {/* Sheet header */}
        <div className="border-b border-[#E2E5EF] bg-[#F8F9FC] px-6 pb-4 pt-5">
          <SheetHeader className="space-y-3 text-left">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <SheetTitle className="pr-8 text-xl font-semibold leading-snug text-[#1A2332]">
                {task?.headline ?? 'Task details'}
              </SheetTitle>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="shrink-0 gap-1.5 border-[#E2E5EF] text-[#6B7490] hover:bg-white hover:text-[#4051BF]"
                disabled={!enabled || detailQuery.isFetching}
                onClick={() => void detailQuery.refetch()}
              >
                <RefreshCw
                  className={cn('h-3.5 w-3.5', detailQuery.isFetching && 'animate-spin motion-reduce:animate-none')}
                />
                Refresh
              </Button>
            </div>
            <SheetDescription className="font-mono text-[11px] leading-relaxed text-[#9AA3BE]">
              {taskId ? taskId : 'Select a task on the board'}
            </SheetDescription>
            {task ? (
              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                <Badge
                  variant="outline"
                  className={cn('text-[10px] font-medium uppercase tracking-wide', statusBadgeClass(task.status))}
                >
                  {task.status.replace(/_/g, ' ')}
                </Badge>
                <Badge
                  variant="secondary"
                  className="max-w-[14rem] truncate border border-[#C7CCEE] bg-[#EEF0FB] text-[10px] text-[#4051BF]"
                >
                  {task.pattern_id || '—'}
                </Badge>
                <span className="rounded-full border border-[#E2E5EF] bg-white px-2 py-0.5 text-[11px] font-medium tabular-nums text-[#6B7490]">
                  p{task.priority}
                </span>
                <span className="text-[11px] text-[#9AA3BE]">
                  <span className="text-[#6B7490]">{task.kanban_column}</span>
                </span>
              </div>
            ) : null}
          </SheetHeader>
        </div>

        <ScrollArea className="min-h-0 flex-1 bg-white">
          <div className="space-y-6 px-6 py-5">
            {!enabled ? (
              <p className="text-sm text-[#9AA3BE]">Open a task from the board to see details.</p>
            ) : detailQuery.isPending ? (
              <div className="flex items-center gap-2 text-sm text-[#6B7490]" role="status" aria-busy="true">
                <Loader2 className="h-4 w-4 animate-spin text-[#4051BF] motion-reduce:animate-none" />
                Loading task…
              </div>
            ) : detailQuery.isError ? (
              <div className="flex gap-2 rounded-xl border border-[#FCA5A5] bg-[#FEF2F2] p-3 text-sm text-[#DC2626]">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                {detailQuery.error instanceof Error ? detailQuery.error.message : 'Failed to load task'}
              </div>
            ) : task ? (
              <>
                {/* What is happening */}
                <section aria-labelledby="task-context-heading">
                  <SectionHeading id="task-context-heading">What is happening</SectionHeading>
                  <p className="mt-2.5 text-sm leading-relaxed text-[#6B7490]">
                    {task.status === 'in_progress' && (
                      <>
                        The worker has claimed this task. When a PR exists it moves to{' '}
                        <strong className="text-[#D95E1B]">Review</strong>; run history below is
                        appended after each worker attempt. This panel refreshes every few seconds
                        while status is{' '}
                        <span className="font-mono text-[#4051BF]">in_progress</span>.
                      </>
                    )}
                    {task.status === 'queued' && (
                      <>This task is waiting in the backlog queue for the worker to pick it up.</>
                    )}
                    {task.status === 'done' && (
                      <>The worker finished this task and validation passed.</>
                    )}
                    {(task.status === 'error' || task.status === 'blocked') && (
                      <>
                        The worker stopped with an error or gate result. Check{' '}
                        <strong className="text-[#454E6E]">Last error</strong> and the latest run
                        row below.
                      </>
                    )}
                  </p>

                  {task.last_error ? (
                    <div className="mt-3 flex gap-2.5 rounded-xl border border-[#FCA5A5] bg-[#FEF2F2] px-3 py-2.5">
                      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#DC2626]" />
                      <p className="text-sm text-[#DC2626]">{task.last_error}</p>
                    </div>
                  ) : null}

                  {task.branch_name ? (
                    <div className="mt-3 flex items-center gap-1.5">
                      <GitBranch className="h-3.5 w-3.5 text-[#9AA3BE]" aria-hidden />
                      <span className="font-mono text-xs text-[#4051BF]">{task.branch_name}</span>
                    </div>
                  ) : null}

                  {task.pr_url ? (
                    <a
                      href={task.pr_url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-3 inline-flex items-center gap-2 rounded-lg border border-[#DBEAFE] bg-[#EFF6FF] px-3 py-2 text-sm font-medium text-[#1D4ED8] transition hover:bg-[#DBEAFE]"
                    >
                      <GitPullRequest className="h-4 w-4" />
                      Open pull request
                      <ExternalLink className="h-3.5 w-3.5 opacity-60" />
                    </a>
                  ) : null}
                </section>

                <Separator className="bg-[#E2E5EF]" />

                {/* Task metadata */}
                <section aria-labelledby="task-meta-heading">
                  <SectionHeading id="task-meta-heading">Task metadata</SectionHeading>
                  <p className="mt-1.5 text-[11px] text-[#9AA3BE]">
                    Stored on the task row in{' '}
                    <span className="font-mono text-[#6B7490]">backlog.json</span> (e.g.{' '}
                    <span className="font-mono">claimed_at</span>).
                  </p>
                  <pre className="mt-2.5 max-h-44 overflow-auto rounded-xl border border-[#E2E5EF] bg-[#F8F9FC] p-3 text-[11px] leading-relaxed text-[#454E6E]">
                    {JSON.stringify(task.meta ?? {}, null, 2)}
                  </pre>
                  {task.content_hash ? (
                    <p className="mt-2 text-[11px] text-[#9AA3BE]">
                      Content hash{' '}
                      <span className="break-all font-mono text-[#6B7490]">{task.content_hash}</span>
                    </p>
                  ) : null}
                </section>

                <Separator className="bg-[#E2E5EF]" />

                {/* Findings */}
                <section aria-labelledby="task-findings-heading">
                  <SectionHeading id="task-findings-heading">
                    Discovery findings ({task.findings.length})
                  </SectionHeading>
                  {task.findings.length === 0 ? (
                    <p className="mt-2.5 text-sm text-[#9AA3BE]">
                      No findings attached to this task yet.
                    </p>
                  ) : (
                    <ul className="mt-3 space-y-3">
                      {task.findings.map((f) => (
                        <li
                          key={f.id}
                          className="overflow-hidden rounded-xl border border-[#E2E5EF] bg-white shadow-sm"
                        >
                          {/* Finding header */}
                          <div className="flex flex-wrap items-center gap-2 border-b border-[#E2E5EF] bg-[#F8F9FC] px-3 py-2">
                            <span className="rounded-md bg-[#EEF0FB] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#4051BF]">
                              {f.file_path}:{f.line}
                            </span>
                            <Badge
                              variant="outline"
                              className="border-[#E2E5EF] text-[9px] font-medium uppercase tracking-wide text-[#6B7490]"
                            >
                              {f.severity}
                            </Badge>
                            {f.pattern_id ? (
                              <span className="font-mono text-[10px] text-[#9AA3BE]">
                                {f.pattern_id}
                              </span>
                            ) : null}
                          </div>
                          {/* Code snippet */}
                          <pre className="overflow-auto bg-[#1A2332] px-3 py-2.5 font-mono text-[12px] leading-relaxed text-[#86EFAC] whitespace-pre-wrap">
                            {f.snippet}
                          </pre>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <Separator className="bg-[#E2E5EF]" />

                {/* Worker run history */}
                <section aria-labelledby="task-runs-heading">
                  <div className="flex items-center gap-2">
                    <History className="h-4 w-4 text-[#9AA3BE]" aria-hidden />
                    <SectionHeading id="task-runs-heading">Worker run history</SectionHeading>
                  </div>
                  <p className="mt-1.5 text-[11px] leading-relaxed text-[#9AA3BE]">
                    Rows from{' '}
                    <span className="font-mono">{detailQuery.data?.runs_log_path}</span>{' '}
                    for this task id (oldest first).
                  </p>
                  {runs.length === 0 ? (
                    <p className="mt-3 text-sm text-[#9AA3BE]">
                      No runs logged yet. Dry runs and worker finishes append JSON lines here.
                    </p>
                  ) : (
                    <ol className="mt-4 space-y-2 border-l-2 border-[#E2E5EF] pl-5">
                      {runs.map((run, i) => (
                        <li key={`${run.run_id}-${i}`} className="relative">
                          <span
                            className="absolute -left-[25px] top-3 h-3 w-3 rounded-full border-2 border-[#4051BF] bg-white shadow-sm"
                            aria-hidden
                          />
                          <div className="rounded-xl border border-[#E2E5EF] bg-white p-3 shadow-sm">
                            <div className="flex flex-wrap items-center gap-2">
                              <Badge
                                variant="outline"
                                className={cn('text-[10px] font-medium uppercase', outcomeBadgeClass(run.outcome))}
                              >
                                {run.outcome.replace(/_/g, ' ')}
                              </Badge>
                              <time className="text-[11px] text-[#9AA3BE]" dateTime={run.started_at}>
                                {run.started_at}
                              </time>
                            </div>
                            {run.failure_stage ? (
                              <p className="mt-1.5 text-[11px] font-medium text-[#D97706]">
                                Stage: {run.failure_stage}
                              </p>
                            ) : null}
                            {run.detail ? (
                              <p className="mt-1.5 text-xs leading-relaxed text-[#6B7490]">
                                {run.detail}
                              </p>
                            ) : null}
                            {run.pr_url ? (
                              <a
                                href={run.pr_url}
                                target="_blank"
                                rel="noreferrer"
                                className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-[#4051BF] hover:underline"
                              >
                                <GitPullRequest className="h-3 w-3" />
                                View PR
                                <ExternalLink className="h-2.5 w-2.5 opacity-60" />
                              </a>
                            ) : null}
                            <p className="mt-2 font-mono text-[10px] text-[#C8CDE0]">
                              run {run.run_id}
                            </p>
                          </div>
                        </li>
                      ))}
                    </ol>
                  )}
                </section>
              </>
            ) : null}
          </div>
        </ScrollArea>
      </SheetContent>
    </Sheet>
  )
}

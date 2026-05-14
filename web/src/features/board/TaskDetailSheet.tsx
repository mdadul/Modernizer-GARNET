import { useQuery } from '@tanstack/react-query'
import { AlertCircle, ExternalLink, History, Loader2, RefreshCw } from 'lucide-react'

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
        <div className="border-b border-[#E2E5EF] bg-[#F8F9FC] px-6 pb-4 pt-6">
          <SheetHeader className="space-y-3 text-left">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <SheetTitle className="pr-8 text-xl leading-snug text-[#454E6E]">
                {task?.headline ?? 'Task details'}
              </SheetTitle>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="shrink-0 gap-1.5 border-[#E2E5EF] text-[#6B7490] hover:bg-[#F8F9FC] hover:text-[#4051BF]"
                disabled={!enabled || detailQuery.isFetching}
                onClick={() => void detailQuery.refetch()}
              >
                <RefreshCw
                  className={cn('h-3.5 w-3.5', detailQuery.isFetching && 'animate-spin motion-reduce:animate-none')}
                />
                Refresh
              </Button>
            </div>
            <SheetDescription className="font-mono text-xs leading-relaxed text-[#9AA3BE]">
              {taskId ? taskId : 'Select a task on the board'}
            </SheetDescription>
            {task ? (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <Badge
                  variant="outline"
                  className={cn('text-[10px] font-normal uppercase', statusBadgeClass(task.status))}
                >
                  {task.status.replace(/_/g, ' ')}
                </Badge>
                <Badge
                  variant="secondary"
                  className="max-w-[14rem] truncate text-[10px] bg-[#EEF0FB] text-[#4051BF] border border-[#C7CCEE]"
                >
                  {task.pattern_id || '—'}
                </Badge>
                <span className="text-[11px] tabular-nums text-[#9AA3BE]">p{task.priority}</span>
                <span className="text-[11px] text-[#9AA3BE]">
                  Column: <span className="text-[#6B7490]">{task.kanban_column}</span>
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
                <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none text-[#4051BF]" />
                Loading task…
              </div>
            ) : detailQuery.isError ? (
              <div className="flex gap-2 rounded-lg border border-[#FCA5A5] bg-[#FEE2E2] p-3 text-sm text-[#DC2626]">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                {detailQuery.error instanceof Error ? detailQuery.error.message : 'Failed to load task'}
              </div>
            ) : task ? (
              <>
                <section aria-labelledby="task-context-heading">
                  <h3 id="task-context-heading" className="text-xs font-semibold uppercase tracking-wider text-[#9AA3BE]">
                    What is happening
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#6B7490]">
                    {task.status === 'in_progress' && (
                      <>
                        The worker has claimed this task. When a PR exists it moves to{' '}
                        <strong className="text-[#D95E1B]">Review</strong>; run history below is appended after each
                        worker attempt. This panel refreshes every few seconds while status is{' '}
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
                        <strong className="text-[#454E6E]">Last error</strong> and the latest run row below.
                      </>
                    )}
                  </p>
                  {task.last_error ? (
                    <p className="mt-3 rounded-lg border border-[#FCA5A5] bg-[#FEE2E2] px-3 py-2 text-sm text-[#DC2626]">
                      {task.last_error}
                    </p>
                  ) : null}
                  {task.branch_name ? (
                    <p className="mt-3 text-xs text-[#9AA3BE]">
                      Branch{' '}
                      <span className="font-mono text-[#4051BF]">{task.branch_name}</span>
                    </p>
                  ) : null}
                  {task.pr_url ? (
                    <a
                      href={task.pr_url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-3 inline-flex items-center gap-2 text-sm font-medium text-[#4051BF] hover:text-[#3344A8]"
                    >
                      <ExternalLink className="h-4 w-4" />
                      Open pull request
                    </a>
                  ) : null}
                </section>

                <Separator className="bg-[#E2E5EF]" />

                <section aria-labelledby="task-meta-heading">
                  <h3 id="task-meta-heading" className="text-xs font-semibold uppercase tracking-wider text-[#9AA3BE]">
                    Task metadata
                  </h3>
                  <p className="mt-1 text-[11px] text-[#C8CDE0]">
                    Stored on the task row in{' '}
                    <span className="font-mono text-[#9AA3BE]">backlog.json</span> (e.g.{' '}
                    <span className="font-mono">claimed_at</span>).
                  </p>
                  <pre className="mt-2 max-h-40 overflow-auto rounded-xl border border-[#E2E5EF] bg-[#F8F9FC] p-3 text-[11px] leading-relaxed text-[#454E6E]">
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

                <section aria-labelledby="task-findings-heading">
                  <h3 id="task-findings-heading" className="text-xs font-semibold uppercase tracking-wider text-[#9AA3BE]">
                    Discovery findings ({task.findings.length})
                  </h3>
                  {task.findings.length === 0 ? (
                    <p className="mt-2 text-sm text-[#9AA3BE]">No findings attached to this task yet.</p>
                  ) : (
                    <ul className="mt-3 space-y-3">
                      {task.findings.map((f) => (
                        <li
                          key={f.id}
                          className="rounded-xl border border-[#E2E5EF] bg-[#F8F9FC] p-3 text-sm"
                        >
                          <div className="flex flex-wrap items-center gap-2 text-xs text-[#9AA3BE]">
                            <span className="font-mono text-[#4051BF]">
                              {f.file_path}:{f.line}
                            </span>
                            <Badge
                              variant="outline"
                              className="text-[9px] font-normal uppercase border-[#E2E5EF] text-[#6B7490]"
                            >
                              {f.severity}
                            </Badge>
                            {f.pattern_id ? (
                              <span className="font-mono text-[10px] text-[#9AA3BE]">{f.pattern_id}</span>
                            ) : null}
                          </div>
                          <pre className="mt-2 whitespace-pre-wrap font-mono text-[12px] leading-relaxed text-[#454E6E]">
                            {f.snippet}
                          </pre>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <Separator className="bg-[#E2E5EF]" />

                <section aria-labelledby="task-runs-heading">
                  <div className="flex items-center gap-2">
                    <History className="h-4 w-4 text-[#9AA3BE]" aria-hidden />
                    <h3 id="task-runs-heading" className="text-xs font-semibold uppercase tracking-wider text-[#9AA3BE]">
                      Worker run history
                    </h3>
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-[#C8CDE0]">
                    Rows from{' '}
                    <span className="font-mono text-[#9AA3BE]">{detailQuery.data?.runs_log_path}</span>{' '}
                    for this task id (oldest first). Each worker completion appends one line.
                  </p>
                  {runs.length === 0 ? (
                    <p className="mt-3 text-sm text-[#9AA3BE]">
                      No runs logged yet. Dry runs and worker finishes append JSON lines here.
                    </p>
                  ) : (
                    <ol className="mt-4 space-y-3 border-l-2 border-[#E2E5EF] pl-4">
                      {runs.map((run, i) => (
                        <li key={`${run.run_id}-${i}`} className="relative">
                          <span
                            className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-[#4051BF] bg-white"
                            aria-hidden
                          />
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge
                              variant="outline"
                              className={cn('text-[9px] font-normal uppercase', outcomeBadgeClass(run.outcome))}
                            >
                              {run.outcome.replace(/_/g, ' ')}
                            </Badge>
                            <time className="text-[11px] text-[#9AA3BE]" dateTime={run.started_at}>
                              {run.started_at}
                            </time>
                          </div>
                          {run.failure_stage ? (
                            <p className="mt-1 text-[11px] text-[#D97706]">Stage: {run.failure_stage}</p>
                          ) : null}
                          {run.detail ? (
                            <p className="mt-1 text-xs leading-relaxed text-[#6B7490]">{run.detail}</p>
                          ) : null}
                          {run.pr_url ? (
                            <a
                              href={run.pr_url}
                              target="_blank"
                              rel="noreferrer"
                              className="mt-2 inline-flex items-center gap-1 text-xs text-[#4051BF] hover:underline"
                            >
                              PR <ExternalLink className="h-3 w-3" />
                            </a>
                          ) : null}
                          <p className="mt-1 font-mono text-[10px] text-[#C8CDE0]">run {run.run_id}</p>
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

import type { LucideIcon } from 'lucide-react'
import {
  AlertCircle,
  Box,
  CheckCircle2,
  CircleDashed,
  Clock,
  ExternalLink,
  FileSearch,
  GitBranch,
  GitPullRequest,
  HelpCircle,
  Info,
  MoreHorizontal,
  PlayCircle,
  Plus,
} from 'lucide-react'
import { useState } from 'react'

import { ScrollArea } from '@/components/ui/scroll-area'
import { TaskDetailSheet } from '@/features/board/TaskDetailSheet'
import { cn } from '@/lib/utils'

export type BoardTask = {
  task_id: string
  status: string
  kanban_column: 'todo' | 'doing' | 'review' | 'done' | 'attention'
  pattern_id: string
  priority: number
  findings_count: number
  pr_url: string | null
  branch_name: string | null
  last_error: string | null
  headline: string
  meta: Record<string, unknown>
}

// ── Column config ────────────────────────────────────────────────────────────

type ColumnDef = {
  id: BoardTask['kanban_column']
  title: string
  blurb: string
  /** Small status icon in column header */
  headerIcon: LucideIcon
  headerIconClass: string
  /** Muted count chip */
  countChipClass: string
  emptyHint: string
}

const COLUMNS: ColumnDef[] = [
  {
    id: 'todo',
    title: 'Todo',
    blurb: 'Waiting in queue. The worker picks these up in priority order when it next runs.',
    headerIcon: CircleDashed,
    headerIconClass: 'text-[#9CA3AF]',
    countChipClass: 'bg-[#ECEEF2] text-[#6B7280]',
    emptyHint: 'No tasks in queue.',
  },
  {
    id: 'doing',
    title: 'In Progress',
    blurb: 'Worker is actively planning and writing code. Stages: Plan → Analyze → Architect → Engineer.',
    headerIcon: PlayCircle,
    headerIconClass: 'text-[#CA8A04]',
    countChipClass: 'bg-[#FEF9C3] text-[#854D0E]',
    emptyHint: 'Nothing in flight.',
  },
  {
    id: 'review',
    title: 'In Review',
    blurb: 'A PR is open. Review the diff, run CI, then merge. The task moves to Done on next sync.',
    headerIcon: GitPullRequest,
    headerIconClass: 'text-[#16A34A]',
    countChipClass: 'bg-[#DCFCE7] text-[#166534]',
    emptyHint: 'No open PRs here.',
  },
  {
    id: 'done',
    title: 'Done',
    blurb: 'Completed successfully. The modernization was applied and saved back to the backlog file.',
    headerIcon: CheckCircle2,
    headerIconClass: 'text-[#2563EB]',
    countChipClass: 'bg-[#DBEAFE] text-[#1E40AF]',
    emptyHint: 'No completed tasks yet.',
  },
  {
    id: 'attention',
    title: 'Needs attention',
    blurb: 'Blocked or errored. Check the last error, inspect the run history, then re-queue manually.',
    headerIcon: AlertCircle,
    headerIconClass: 'text-[#DC2626]',
    countChipClass: 'bg-[#FEE2E2] text-[#991B1B]',
    emptyHint: 'All clear — no blocked tasks.',
  },
]

// ── Pipeline stages ──────────────────────────────────────────────────────────

const PIPELINE_STAGES = ['Plan', 'Analyze', 'Architect', 'Engineer', 'PR']

const STAGE_ALIASES: Record<string, number> = {
  planner: 0, plan: 0,
  analyst: 1, analysis: 1, analyze: 1,
  architect: 2, architecture: 2,
  engineer: 3, engineering: 3,
  pr: 4, validate: 4, finalize: 4,
}

function stageIndexFromMeta(meta: Record<string, unknown>): number {
  const raw = meta.stage ?? meta.current_stage ?? meta.failure_stage
  if (typeof raw !== 'string') return -1
  return STAGE_ALIASES[raw.toLowerCase()] ?? -1
}

// ── Helpers ──────────────────────────────────────────────────────────────────

function timeAgo(iso: unknown): string {
  if (typeof iso !== 'string' || !iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const sec = Math.floor((Date.now() - d.getTime()) / 1000)
  if (sec < 60) return 'just now'
  const min = Math.floor(sec / 60)
  if (min < 60) return `${min}m ago`
  const hr = Math.floor(min / 60)
  if (hr < 24) return `${hr}h ago`
  return `${Math.floor(hr / 24)}d ago`
}

function formatCreatedLine(meta: Record<string, unknown>): string {
  const created = meta.created_at
  const updated = meta.updated_at
  if (typeof created === 'string' && created.trim()) {
    const d = new Date(created)
    if (!Number.isNaN(d.getTime())) {
      return `Created ${d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' })}`
    }
  }
  if (typeof updated === 'string' && updated.trim()) {
    const d = new Date(updated)
    if (!Number.isNaN(d.getTime())) {
      return `Updated ${d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`
    }
  }
  return ''
}

function taskDisplayId(taskId: string): string {
  const compact = taskId.replace(/-/g, '').toUpperCase()
  if (compact.length >= 6) return `${compact.slice(0, 6)}`
  return taskId.slice(0, 10)
}

function avatarInitials(patternId: string, taskId: string): string {
  const src = patternId || taskId
  const parts = src.split(/[-_/]/).filter(Boolean)
  if (parts.length >= 2) return (parts[0]![0]! + parts[1]![0]!).toUpperCase()
  const p = src.replace(/[^a-zA-Z0-9]/g, '')
  return p.slice(0, 2).toUpperCase() || '—'
}

function avatarHue(taskId: string): string {
  let h = 0
  for (let i = 0; i < taskId.length; i++) h = (h + taskId.charCodeAt(i) * 13) % 360
  return `hsl(${h} 42% 46%)`
}

function formatUpdatedAt(iso: string): string {
  if (!iso.trim()) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function priorityConfig(p: number): { short: string; dotClass: string; textClass: string } {
  if (p === 1) return { short: 'P1', dotClass: 'bg-[#EF4444]', textClass: 'text-[#DC2626]' }
  if (p === 2) return { short: 'P2', dotClass: 'bg-[#CA8A04]', textClass: 'text-[#A16207]' }
  return { short: `P${p}`, dotClass: 'bg-[#3B82F6]', textClass: 'text-[#1D4ED8]' }
}

function statusPillClass(status: string): string {
  switch (status) {
    case 'queued':
      return 'border-[#E5E7EB] bg-[#F9FAFB] text-[#6B7280]'
    case 'in_progress':
      return 'border-[#BFDBFE] bg-[#EFF6FF] text-[#1D4ED8]'
    case 'done':
      return 'border-[#BBF7D0] bg-[#F0FDF4] text-[#15803D]'
    case 'blocked':
      return 'border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]'
    case 'error':
      return 'border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]'
    default:
      return 'border-[#E5E7EB] bg-white text-[#6B7280]'
  }
}

// ── Pipeline progress bar ─────────────────────────────────────────────────────

function PipelineProgress({ meta }: { meta: Record<string, unknown> }) {
  const activeIdx = stageIndexFromMeta(meta)

  return (
    <div className="mt-2.5">
      <p className="mb-1 text-[10px] font-medium uppercase tracking-wide text-[#9CA3AF]">Pipeline</p>
      <div className="flex items-center gap-0.5">
        {PIPELINE_STAGES.map((stage, i) => {
          const done = activeIdx >= 0 && i < activeIdx
          const active = i === activeIdx
          const pending = !done && !active
          return (
            <div key={stage} className="flex flex-1 flex-col items-center gap-0.5">
              <div
                className={cn(
                  'h-1 w-full rounded-full transition-colors',
                  done && 'bg-[#3B82F6]',
                  active && 'animate-pulse bg-[#93C5FD] motion-reduce:animate-none',
                  pending && 'bg-[#E5E7EB]',
                )}
              />
              <span
                className={cn(
                  'text-[8px] leading-none',
                  done && 'font-medium text-[#374151]',
                  active && 'font-semibold text-[#2563EB]',
                  pending && 'text-[#D1D5DB]',
                )}
              >
                {stage}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

// ── Task card (Linear-style: id row, avatar, title, pills, footer) ───────────

function TaskCard({
  task,
  col,
  onSelect,
}: {
  task: BoardTask
  col: ColumnDef
  onSelect: () => void
}) {
  const isAttention = col.id === 'attention' || task.status === 'error' || task.status === 'blocked'
  const isDoing = col.id === 'doing'
  const prio = priorityConfig(task.priority)
  const createdLine = formatCreatedLine(task.meta)
  const initials = avatarInitials(task.pattern_id, task.task_id)
  const bg = avatarHue(task.task_id)

  return (
    <li>
      <div
        role="button"
        tabIndex={0}
        onClick={onSelect}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            onSelect()
          }
        }}
        className={cn(
          'group cursor-pointer rounded-md border bg-white text-left shadow-sm ring-1 ring-black/[0.04] transition-shadow duration-150',
          'hover:shadow-md hover:ring-black/[0.06]',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#3B82F6] focus-visible:ring-offset-2',
          isAttention ? 'border-[#FECACA]' : 'border-[#E5E7EB]',
        )}
      >
        <div className="px-3 pb-2.5 pt-2.5">
          <div className="flex items-start justify-between gap-2">
            <span
              className="font-mono text-[11px] font-medium tabular-nums tracking-tight text-[#9CA3AF]"
              title={task.task_id}
            >
              {taskDisplayId(task.task_id)}
            </span>
            <span
              className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[10px] font-semibold text-white shadow-inner"
              style={{ backgroundColor: bg }}
              aria-hidden
            >
              {initials}
            </span>
          </div>

          <p className="mt-1.5 text-[13px] font-semibold leading-snug text-[#111827]">{task.headline}</p>

          <div className="mt-2 flex flex-wrap items-center gap-1">
            <span
              className={cn(
                'inline-flex max-w-full items-center gap-1 truncate rounded border px-1.5 py-0.5 text-[10px] font-medium',
                statusPillClass(task.status),
              )}
            >
              {task.status.replace(/_/g, ' ')}
            </span>

            {task.pattern_id ? (
              <span
                className="inline-flex max-w-[10rem] items-center gap-0.5 truncate rounded border border-[#E5E7EB] bg-[#F9FAFB] px-1.5 py-0.5 text-[10px] font-medium text-[#4B5563]"
                title={task.pattern_id}
              >
                <Box className="h-3 w-3 shrink-0 text-[#6B7280]" aria-hidden />
                {task.pattern_id}
              </span>
            ) : null}

            <span className="inline-flex items-center gap-1 rounded border border-[#E5E7EB] bg-white px-1.5 py-0.5 text-[10px] font-medium">
              <span className={cn('h-2 w-2 shrink-0 rounded-full', prio.dotClass)} aria-hidden />
              <span className={cn('tabular-nums', prio.textClass)}>{prio.short}</span>
            </span>

            <span className="inline-flex items-center gap-0.5 rounded border border-[#E5E7EB] bg-[#F9FAFB] px-1.5 py-0.5 text-[10px] tabular-nums text-[#4B5563]">
              <FileSearch className="h-3 w-3 shrink-0 text-[#9CA3AF]" aria-hidden />
              {task.findings_count}
            </span>

            {task.pr_url ? (
              <span className="inline-flex items-center gap-0.5 rounded border border-[#DBEAFE] bg-[#EFF6FF] px-1.5 py-0.5 text-[10px] font-medium text-[#1D4ED8]">
                <GitPullRequest className="h-3 w-3 shrink-0" aria-hidden />1 PR
              </span>
            ) : null}
          </div>

          {isDoing ? <PipelineProgress meta={task.meta} /> : null}

          {task.branch_name ? (
            <div className="mt-2 flex items-center gap-1 text-[10px] text-[#6B7280]">
              <GitBranch className="h-3 w-3 shrink-0 text-[#9CA3AF]" aria-hidden />
              <span className="truncate font-mono" title={task.branch_name}>
                {task.branch_name}
              </span>
            </div>
          ) : null}

          {task.pr_url ? (
            <a
              href={task.pr_url}
              target="_blank"
              rel="noreferrer"
              onClick={(e) => e.stopPropagation()}
              className="mt-2 inline-flex w-full items-center justify-center gap-1.5 rounded border border-[#E5E7EB] bg-[#F9FAFB] px-2 py-1.5 text-[11px] font-medium text-[#374151] transition hover:border-[#D1D5DB] hover:bg-white"
            >
              <GitPullRequest className="h-3.5 w-3.5 shrink-0 text-[#2563EB]" aria-hidden />
              Open pull request
              <ExternalLink className="h-3 w-3 shrink-0 opacity-50" aria-hidden />
            </a>
          ) : null}

          {task.last_error ? (
            <div className="mt-2 flex gap-1.5 rounded-md border border-[#FECACA] bg-[#FEF2F2] px-2 py-1.5">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#DC2626]" aria-hidden />
              <p className="text-[11px] leading-relaxed text-[#991B1B]">{task.last_error}</p>
            </div>
          ) : null}

          <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-[#F3F4F6] pt-2">
            {createdLine ? (
              <span className="text-[11px] text-[#9CA3AF]">{createdLine}</span>
            ) : (
              <span className="inline-flex items-center gap-1 text-[11px] text-[#9CA3AF]">
                <Clock className="h-3 w-3 shrink-0 opacity-70" aria-hidden />
                {timeAgo(task.meta.completed_at) ||
                  timeAgo(task.meta.claimed_at) ||
                  timeAgo(task.meta.updated_at) ||
                  'No recent activity'}
              </span>
            )}
            <span className="text-[11px] font-medium text-[#D1D5DB] transition-colors group-hover:text-[#6B7280]">
              View
            </span>
          </div>
        </div>
      </div>
    </li>
  )
}

// ── Legend / how-it-works banner ──────────────────────────────────────────────

function PipelineLegend({ onDismiss }: { onDismiss: () => void }) {
  return (
    <div className="relative rounded-lg border border-[#E5E7EB] bg-white px-4 py-3.5 shadow-sm">
      <button
        type="button"
        onClick={onDismiss}
        className="absolute right-3 top-3 flex h-5 w-5 items-center justify-center rounded text-[#9CA3AF] hover:text-[#374151]"
        aria-label="Dismiss"
      >
        ×
      </button>
      <div className="flex items-start gap-2.5">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#3B82F6]" aria-hidden />
        <div>
          <p className="text-xs font-semibold text-[#111827]">How the task board works</p>
          <p className="mt-1 text-[11px] leading-relaxed text-[#6B7280]">
            After running <strong>Live Analysis</strong>, discovered findings become tasks here. The
            worker picks <strong>Todo</strong> by priority, runs <em>Plan → Analyze → Architect →
            Engineer → PR</em>, then opens a pull request. Tasks with a PR sit in{' '}
            <strong>In Review</strong>; merged work is <strong>Done</strong>. Failures land in{' '}
            <strong>Needs attention</strong>.
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            {PIPELINE_STAGES.map((s, i) => (
              <span key={s} className="flex items-center gap-1">
                <span className="rounded-md border border-[#E5E7EB] bg-[#F9FAFB] px-1.5 py-0.5 text-[10px] font-medium text-[#374151]">
                  {s}
                </span>
                {i < PIPELINE_STAGES.length - 1 && (
                  <span className="text-[10px] text-[#D1D5DB]">→</span>
                )}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

// ── Main TaskBoard ────────────────────────────────────────────────────────────

export function TaskBoard({
  repoId,
  tasks,
  hint,
  updatedAt,
  backlogPath,
  runsLogPath,
  isLoading,
  isError,
  errorMessage,
}: {
  repoId: string | null
  tasks: BoardTask[]
  hint: string
  updatedAt: string
  backlogPath: string
  runsLogPath?: string
  isLoading: boolean
  isError: boolean
  errorMessage: string | null
}) {
  const [detailTaskId, setDetailTaskId] = useState<string | null>(null)
  const [legendVisible, setLegendVisible] = useState(true)

  const byCol = (col: BoardTask['kanban_column']) => tasks.filter((t) => t.kanban_column === col)

  const columnStripClass = cn(
    'snap-x snap-mandatory pb-2',
    '[-ms-overflow-style:none] [scrollbar-width:thin]',
    '[&::-webkit-scrollbar]:h-1.5 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-[#C8CDE0]',
    'flex gap-4 overflow-x-auto',
    'xl:grid xl:grid-cols-5 xl:gap-4 xl:overflow-visible xl:pb-0 xl:snap-none',
  )

  // ── Loading skeleton ─────────────────────────────────────────────────────

  if (isLoading) {
    return (
      <div
        className={cn(
          columnStripClass,
          'rounded-xl border border-[#E5E7EB] bg-[#F4F5F7] p-3 sm:p-4',
        )}
        role="status"
        aria-busy="true"
        aria-label="Loading backlog"
      >
        {COLUMNS.map((col) => (
          <div
            key={col.id}
            className="flex w-[min(90vw,280px)] shrink-0 snap-start flex-col gap-3 sm:w-[280px] xl:w-auto xl:min-h-[28rem]"
          >
            <div className="flex items-center justify-between px-0.5">
              <div className="h-4 w-28 animate-pulse rounded-md bg-[#E5E7EB] motion-reduce:animate-none" />
              <div className="h-6 w-14 animate-pulse rounded-md bg-[#E5E7EB] motion-reduce:animate-none" />
            </div>
            <div className="space-y-2">
              {[1, 0.85, 0.7].map((o, i) => (
                <div
                  key={i}
                  className="h-[4.5rem] animate-pulse rounded-md border border-[#E5E7EB] bg-white motion-reduce:animate-none"
                  style={{ opacity: o }}
                />
              ))}
            </div>
          </div>
        ))}
      </div>
    )
  }

  // ── Error state ──────────────────────────────────────────────────────────

  if (isError) {
    return (
      <div className="flex gap-3 rounded-xl border border-[#FCA5A5] bg-[#FEE2E2] p-4">
        <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-[#DC2626]" aria-hidden />
        <div>
          <p className="font-semibold text-[#DC2626]">Could not load the board</p>
          <p className="mt-1 text-sm text-[#B91C1C]">{errorMessage ?? 'Unknown error'}</p>
        </div>
      </div>
    )
  }

  const updatedLabel = formatUpdatedAt(updatedAt)

  return (
    <div className="space-y-3">
      {hint ? (
        <div className="flex gap-3 rounded-lg border border-[#FDE68A] bg-[#FFFBEB] px-4 py-3">
          <HelpCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#CA8A04]" aria-hidden />
          <p className="text-sm leading-relaxed text-[#854D0E]">{hint}</p>
        </div>
      ) : null}

      {legendVisible && tasks.length === 0 && (
        <PipelineLegend onDismiss={() => setLegendVisible(false)} />
      )}

      <div className="rounded-xl border border-[#E5E7EB] bg-[#F4F5F7] p-3 shadow-sm sm:p-4">
        <div className="mb-3 flex flex-col gap-1.5 border-b border-[#E5E7EB] pb-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-[12px] text-[#6B7280]">
            <span>
              <span className="font-semibold text-[#111827]">{tasks.length}</span> tasks
            </span>
            {updatedLabel ? (
              <span className="text-[11px] text-[#9CA3AF]">Synced {updatedLabel}</span>
            ) : null}
          </div>
          <div className="min-w-0 space-y-0.5 sm:text-right">
            {backlogPath ? (
              <p className="truncate font-mono text-[10px] text-[#9CA3AF]" title={backlogPath}>
                {backlogPath}
              </p>
            ) : null}
            {runsLogPath ? (
              <p className="truncate font-mono text-[10px] text-[#9CA3AF]" title={runsLogPath}>
                runs · {runsLogPath}
              </p>
            ) : null}
          </div>
        </div>

        <div className={columnStripClass}>
          {COLUMNS.map((col) => {
            const items = byCol(col.id)
            const HeaderIcon = col.headerIcon
            return (
              <div
                key={col.id}
                className={cn(
                  'flex w-[min(90vw,280px)] shrink-0 snap-start flex-col xl:min-h-[min(32rem,72vh)]',
                  'sm:w-[280px] xl:h-full xl:w-auto',
                )}
              >
                <div className="mb-3 flex min-h-9 items-center justify-between gap-2 px-0.5" title={col.blurb}>
                  <div className="flex min-w-0 flex-1 items-center gap-2">
                    <HeaderIcon className={cn('h-4 w-4 shrink-0', col.headerIconClass)} aria-hidden />
                    <h3 className="truncate text-[13px] font-semibold tracking-tight text-[#374151]">
                      {col.title}
                    </h3>
                    <span
                      className={cn(
                        'shrink-0 rounded-md px-2 py-0.5 text-[11px] font-semibold tabular-nums',
                        col.countChipClass,
                      )}
                    >
                      {items.length}
                    </span>
                  </div>
                  <div className="flex shrink-0 items-center text-[#9CA3AF]" aria-hidden="true">
                    <span className="inline-flex h-8 w-8 items-center justify-center rounded-md hover:bg-black/[0.04]">
                      <MoreHorizontal className="h-4 w-4" />
                    </span>
                    <span className="inline-flex h-8 w-8 items-center justify-center rounded-md hover:bg-black/[0.04]">
                      <Plus className="h-4 w-4" />
                    </span>
                  </div>
                </div>

                <ScrollArea className="h-[min(26rem,56vh)] min-h-0 flex-1 xl:h-[min(30rem,68vh)]">
                  <div className="pr-2 pt-0.5">
                    {items.length === 0 ? (
                      <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[#D1D5DB] bg-white/70 py-12 text-center">
                        <HeaderIcon className={cn('h-5 w-5 opacity-50', col.headerIconClass)} aria-hidden />
                        <p className="mt-2 text-xs font-medium text-[#9CA3AF]">Empty</p>
                        <p className="mt-1 max-w-[12rem] px-2 text-[11px] leading-relaxed text-[#9CA3AF]">
                          {col.emptyHint}
                        </p>
                      </div>
                    ) : (
                      <ul className="flex flex-col gap-2">
                        {items.map((t) => (
                          <TaskCard
                            key={t.task_id}
                            task={t}
                            col={col}
                            onSelect={() => setDetailTaskId(t.task_id)}
                          />
                        ))}
                      </ul>
                    )}
                  </div>
                </ScrollArea>
              </div>
            )
          })}
        </div>
      </div>

      <TaskDetailSheet
        repoId={repoId}
        taskId={detailTaskId}
        open={detailTaskId !== null}
        onOpenChange={(next) => {
          if (!next) setDetailTaskId(null)
        }}
      />
    </div>
  )
}

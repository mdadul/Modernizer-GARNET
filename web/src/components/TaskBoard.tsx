import type { LucideIcon } from 'lucide-react'
import {
  AlertCircle,
  CheckCircle2,
  CircleDashed,
  Clock,
  ExternalLink,
  FileSearch,
  GitPullRequest,
  HelpCircle,
  Info,
  PlayCircle,
  X,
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
  headerIcon: LucideIcon
  headerIconClass: string
  countChipClass: string
  topBorderClass: string
  emptyHint: string
}

const COLUMNS: ColumnDef[] = [
  {
    id: 'todo',
    title: 'Todo',
    blurb: 'Waiting in queue. The worker picks these up in priority order when it next runs.',
    headerIcon: CircleDashed,
    headerIconClass: 'text-[#9CA3AF]',
    countChipClass: 'bg-[#F3F4F6] text-[#6B7280]',
    topBorderClass: 'border-t-[#D1D5DB]',
    emptyHint: 'No tasks in queue.',
  },
  {
    id: 'doing',
    title: 'In Progress',
    blurb: 'Worker is actively planning and writing code. Stages: Plan → Analyze → Architect → Engineer.',
    headerIcon: PlayCircle,
    headerIconClass: 'text-[#D97706]',
    countChipClass: 'bg-[#FEF9C3] text-[#854D0E]',
    topBorderClass: 'border-t-[#FBBF24]',
    emptyHint: 'Nothing in flight.',
  },
  {
    id: 'review',
    title: 'In Review',
    blurb: 'A PR is open. Review the diff, run CI, then merge. The task moves to Done on next sync.',
    headerIcon: GitPullRequest,
    headerIconClass: 'text-[#16A34A]',
    countChipClass: 'bg-[#DCFCE7] text-[#166534]',
    topBorderClass: 'border-t-[#4ADE80]',
    emptyHint: 'No open PRs here.',
  },
  {
    id: 'done',
    title: 'Done',
    blurb: 'Completed successfully. The modernization was applied and saved back to the backlog file.',
    headerIcon: CheckCircle2,
    headerIconClass: 'text-[#2563EB]',
    countChipClass: 'bg-[#DBEAFE] text-[#1E40AF]',
    topBorderClass: 'border-t-[#60A5FA]',
    emptyHint: 'No completed tasks yet.',
  },
  {
    id: 'attention',
    title: 'Needs attention',
    blurb: 'Blocked or errored. Check the last error, inspect the run history, then re-queue manually.',
    headerIcon: AlertCircle,
    headerIconClass: 'text-[#DC2626]',
    countChipClass: 'bg-[#FEE2E2] text-[#991B1B]',
    topBorderClass: 'border-t-[#F87171]',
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

/**
 * Produces a short, human-readable ticket label from the raw task_id.
 *
 * Slug IDs  (e.g. "modernize-auth-service-a1b2c3d")
 *   → "modernize-auth · a1b2"  — first two words + 4-char suffix
 *
 * UUID / hex IDs → first 8 chars kept as-is, lowercase.
 */
function readableTicketId(taskId: string): string {
  const parts = taskId.split('-').filter(Boolean)
  if (parts.length >= 3) {
    const suffix = parts[parts.length - 1]!.slice(0, 4).toLowerCase()
    const label = parts
      .slice(0, Math.min(2, parts.length - 1))
      .map((p) => p.toLowerCase())
      .join('-')
    return `${label} · ${suffix}`
  }
  return taskId.slice(0, 10).toLowerCase()
}


function priorityConfig(p: number): { short: string; dotClass: string; textClass: string } {
  if (p === 1) return { short: 'P1', dotClass: 'bg-[#EF4444]', textClass: 'text-[#DC2626]' }
  if (p === 2) return { short: 'P2', dotClass: 'bg-[#F59E0B]', textClass: 'text-[#B45309]' }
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
    <div className="mt-3">
      <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-[#9CA3AF]">
        Pipeline
      </p>
      <div className="flex items-center gap-0.5">
        {PIPELINE_STAGES.map((stage, i) => {
          const done = activeIdx >= 0 && i < activeIdx
          const active = i === activeIdx
          const pending = !done && !active
          return (
            <div key={stage} className="flex flex-1 flex-col items-center gap-1">
              <div
                className={cn(
                  'h-1.5 w-full rounded-full transition-colors duration-300',
                  done && 'bg-[#3B82F6]',
                  active && 'animate-pulse bg-[#93C5FD] motion-reduce:animate-none',
                  pending && 'bg-[#E5E7EB]',
                )}
              />
              <span
                className={cn(
                  'text-[9px] leading-none',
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

// ── Task card ─────────────────────────────────────────────────────────────────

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
  const ago =
    timeAgo(task.meta.completed_at) ||
    timeAgo(task.meta.claimed_at) ||
    timeAgo(task.meta.updated_at) ||
    ''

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
          'group cursor-pointer rounded-xl border bg-white text-left shadow-sm transition-all duration-150',
          'hover:-translate-y-0.5 hover:shadow-md',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4051BF] focus-visible:ring-offset-2',
          isAttention ? 'border-[#FECACA]' : 'border-[#E5E7EB]',
        )}
      >
        {/* ── Top row: readable ticket id + priority ── */}
        <div className="flex items-center justify-between gap-2 px-3 pt-2.5">
          <span
            className="truncate font-mono text-[10px] text-[#9CA3AF]"
            title={task.task_id}
          >
            {readableTicketId(task.task_id)}
          </span>
          <span
            className={cn(
              'inline-flex shrink-0 items-center gap-1 rounded-md border border-[#E5E7EB] bg-white px-1.5 py-0.5 text-[10px] font-semibold',
              prio.textClass,
            )}
          >
            <span className={cn('h-1.5 w-1.5 shrink-0 rounded-full', prio.dotClass)} aria-hidden />
            {prio.short}
          </span>
        </div>

        {/* ── Headline ── */}
        <p className="mt-1.5 line-clamp-2 px-3 text-[13px] font-semibold leading-snug text-[#111827]">
          {task.headline}
        </p>

        {/* ── Status badge ── */}
        <div className="mt-2 px-3">
          <span
            className={cn(
              'inline-flex items-center rounded-md border px-1.5 py-0.5 text-[10px] font-medium',
              statusPillClass(task.status),
            )}
          >
            {task.status.replace(/_/g, ' ')}
          </span>
        </div>

        {/* ── Pipeline progress (in-progress column only) ── */}
        {isDoing ? (
          <div className="px-3">
            <PipelineProgress meta={task.meta} />
          </div>
        ) : null}

        {/* ── Footer: time · findings · PR link · error dot ── */}
        <div className="mt-2.5 flex items-center justify-between gap-2 rounded-b-xl border-t border-[#F3F4F6] bg-[#FAFAFA] px-3 py-2">
          <div className="flex min-w-0 items-center gap-2">
            {ago ? (
              <span className="flex items-center gap-1 text-[10px] text-[#9CA3AF]">
                <Clock className="h-3 w-3 shrink-0 opacity-50" aria-hidden />
                {ago}
              </span>
            ) : null}
            {task.findings_count > 0 ? (
              <span className="flex items-center gap-0.5 text-[10px] tabular-nums text-[#9CA3AF]">
                <FileSearch className="h-3 w-3 shrink-0 opacity-50" aria-hidden />
                {task.findings_count}
              </span>
            ) : null}
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            {task.last_error ? (
              <AlertCircle
                className="h-3.5 w-3.5 text-[#DC2626]"
                aria-label="Has error"
              />
            ) : null}
            {task.pr_url ? (
              <a
                href={task.pr_url}
                target="_blank"
                rel="noreferrer"
                onClick={(e) => e.stopPropagation()}
                className="flex items-center gap-0.5 rounded-md border border-[#DBEAFE] bg-[#EFF6FF] px-1.5 py-0.5 text-[10px] font-medium text-[#1D4ED8] transition hover:bg-[#DBEAFE]"
                title={task.pr_url}
              >
                <GitPullRequest className="h-3 w-3 shrink-0" aria-hidden />
                PR
                <ExternalLink className="h-2.5 w-2.5 shrink-0 opacity-60" aria-hidden />
              </a>
            ) : null}
            <span className="text-[10px] font-medium text-[#D1D5DB] transition-colors group-hover:text-[#4051BF]">
              View →
            </span>
          </div>
        </div>
      </div>
    </li>
  )
}

// ── Pipeline legend banner ────────────────────────────────────────────────────

function PipelineLegend({ onDismiss }: { onDismiss: () => void }) {
  return (
    <div className="relative overflow-hidden rounded-xl border border-[#C7CCEE] bg-gradient-to-r from-[#EEF0FB] to-white px-4 py-3.5 shadow-sm">
      <button
        type="button"
        onClick={onDismiss}
        className="absolute right-3 top-3 flex h-6 w-6 items-center justify-center rounded-md text-[#9CA3AF] transition hover:bg-black/[0.06] hover:text-[#374151]"
        aria-label="Dismiss"
      >
        <X className="h-3.5 w-3.5" />
      </button>
      <div className="flex items-start gap-3">
        <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#4051BF]/10">
          <Info className="h-4 w-4 text-[#4051BF]" aria-hidden />
        </div>
        <div>
          <p className="text-xs font-semibold text-[#1A2332]">How the task board works</p>
          <p className="mt-1 text-[11px] leading-relaxed text-[#6B7280]">
            After running <strong>Live Analysis</strong>, discovered findings become tasks here. The
            worker picks <strong>Todo</strong> by priority, runs{' '}
            <em>Plan → Analyze → Architect → Engineer → PR</em>, then opens a pull request. Tasks
            with a PR sit in <strong>In Review</strong>; merged work is <strong>Done</strong>.
            Failures land in <strong>Needs attention</strong>.
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            {PIPELINE_STAGES.map((s, i) => (
              <span key={s} className="flex items-center gap-1">
                <span className="rounded-md border border-[#C7CCEE] bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#4051BF]">
                  {s}
                </span>
                {i < PIPELINE_STAGES.length - 1 && (
                  <span className="text-[10px] text-[#C7CCEE]">→</span>
                )}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

// ── Hint banner ───────────────────────────────────────────────────────────────

function HintBanner({ hint }: { hint: string }) {
  return (
    <div className="flex gap-3 rounded-xl border border-[#FDE68A] bg-[#FFFBEB] px-4 py-3">
      <HelpCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D97706]" aria-hidden />
      <p className="text-sm leading-relaxed text-[#854D0E]">{hint}</p>
    </div>
  )
}

// ── Main TaskBoard ────────────────────────────────────────────────────────────

export function TaskBoard({
  repoId,
  tasks,
  hint,
  isLoading,
  isError,
  errorMessage,
}: {
  repoId: string | null
  tasks: BoardTask[]
  hint: string
  isLoading: boolean
  isError: boolean
  errorMessage: string | null
}) {
  const [detailTaskId, setDetailTaskId] = useState<string | null>(null)
  const [legendVisible, setLegendVisible] = useState(true)

  const byCol = (col: BoardTask['kanban_column']) => tasks.filter((t) => t.kanban_column === col)

  const columnStripClass = cn(
    'snap-x snap-mandatory',
    '[-ms-overflow-style:none] [scrollbar-width:thin]',
    '[&::-webkit-scrollbar]:h-1.5 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-[#C8CDE0]',
    'flex gap-3 overflow-x-auto pb-3',
    'xl:grid xl:grid-cols-5 xl:gap-3 xl:overflow-visible xl:pb-0 xl:snap-none',
  )

  // Shared column width classes
  const colWidthClass = cn(
    'w-[84vw] shrink-0 snap-start',
    'sm:w-[48vw]',
    'md:w-[34vw]',
    'lg:w-[24vw]',
    'xl:w-auto xl:min-w-[180px]',
  )

  // ── Loading skeleton ─────────────────────────────────────────────────────

  if (isLoading) {
    return (
      <div className="px-4 pb-4 pt-3 sm:px-6">
        <div
          className={columnStripClass}
          role="status"
          aria-busy="true"
          aria-label="Loading backlog"
        >
          {COLUMNS.map((col) => (
            <div
              key={col.id}
              className={cn(
                colWidthClass,
                'flex flex-col rounded-xl border border-[#E5E7EB] bg-white shadow-sm border-t-2',
                col.topBorderClass,
              )}
            >
              <div className="flex items-center justify-between p-3">
                <div className="h-3.5 w-24 animate-pulse rounded-md bg-[#E5E7EB] motion-reduce:animate-none" />
                <div className="h-5 w-8 animate-pulse rounded-full bg-[#E5E7EB] motion-reduce:animate-none" />
              </div>
              <div className="space-y-2 px-3 pb-3">
                {[1, 0.85, 0.7].map((o, i) => (
                  <div
                    key={i}
                    className="h-[5rem] animate-pulse rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] motion-reduce:animate-none"
                    style={{ opacity: o }}
                  />
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  // ── Error state ──────────────────────────────────────────────────────────

  if (isError) {
    return (
      <div className="mx-4 mt-3 sm:mx-6">
        <div className="flex gap-3 rounded-xl border border-[#FCA5A5] bg-[#FEE2E2] p-4">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-[#DC2626]" aria-hidden />
          <div>
            <p className="font-semibold text-[#DC2626]">Could not load the board</p>
            <p className="mt-1 text-sm text-[#B91C1C]">{errorMessage ?? 'Unknown error'}</p>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-3 px-4 pb-6 pt-3 sm:px-6">
      {hint ? <HintBanner hint={hint} /> : null}

      {legendVisible && tasks.length === 0 && (
        <PipelineLegend onDismiss={() => setLegendVisible(false)} />
      )}

      {/* Column strip — relative wrapper enables the right-edge fade affordance */}
      <div className="relative">
        {/* Scroll-fade: gradient mask hints at more columns on mobile; hidden at xl */}
        <div
          className="pointer-events-none absolute inset-y-0 right-0 z-10 w-10 bg-gradient-to-l from-[#F7F8FA] to-transparent xl:hidden"
          aria-hidden />
        <div className={columnStripClass}>
          {COLUMNS.map((col) => {
            const items = byCol(col.id)
            const HeaderIcon = col.headerIcon
            return (
              <div
                key={col.id}
                className={cn(
                  colWidthClass,
                  'flex flex-col rounded-xl border border-[#E5E7EB] bg-white shadow-sm border-t-2',
                  col.topBorderClass
                )}
              >
                {/* Column header */}
                <div
                  className="flex items-center justify-between gap-2 px-3 py-2.5"
                  title={col.blurb}
                >
                  <div className="flex min-w-0 flex-1 items-center gap-2">
                    <HeaderIcon className={cn('h-3.5 w-3.5 shrink-0', col.headerIconClass)} aria-hidden />
                    <h3 className="truncate text-[12px] font-semibold tracking-tight text-[#374151]">
                      {col.title}
                    </h3>
                  </div>
                  <span
                    className={cn(
                      'shrink-0 rounded-full px-2 py-0.5 text-[11px] font-bold tabular-nums',
                      col.countChipClass
                    )}
                  >
                    {items.length}
                  </span>
                </div>

                {/* Divider */}
                <div className="mx-3 border-t border-[#F3F4F6]" />

                {/* Task list — fills remaining viewport height dynamically */}
                <ScrollArea
                  className="min-h-[12rem] flex-1"
                  style={{ height: 'calc(100dvh - 230px)' }}
                >
                  <div className="space-y-2 p-2">
                    {items.length === 0 ? (
                      <div
                        className="flex flex-col items-center justify-center gap-2 text-center"
                        style={{ height: 'calc(100dvh - 280px)', minHeight: '8rem' }}
                      >
                        <HeaderIcon
                          className={cn('h-7 w-7 opacity-[0.12]', col.headerIconClass)}
                          aria-hidden />
                        <p className="text-xs text-[#9CA3AF]">{col.emptyHint}</p>
                      </div>
                    ) : (
                      <ul className="flex flex-col gap-2">
                        {items.map((t) => (
                          <TaskCard
                            key={t.task_id}
                            task={t}
                            col={col}
                            onSelect={() => setDetailTaskId(t.task_id)} />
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

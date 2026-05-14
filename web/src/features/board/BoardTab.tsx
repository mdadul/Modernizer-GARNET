import { FileJson, LayoutGrid, RefreshCw } from 'lucide-react'

import { TaskBoard } from '@/components/TaskBoard'

import type { BacklogBoardResponse } from '@/features/repos/types'

function formatSyncLabel(iso: string): string {
  if (!iso.trim()) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const sec = Math.floor((Date.now() - d.getTime()) / 1000)
  if (sec < 60) return 'just now'
  const min = Math.floor(sec / 60)
  if (min < 60) return `${min}m ago`
  const hr = Math.floor(min / 60)
  if (hr < 24) return `${hr}h ago`
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

function basename(p: string): string {
  return p.split('/').filter(Boolean).pop() ?? p
}

export function BoardTab({
  repoId,
  board,
  isLoading,
  isError,
  errorMessage,
}: {
  repoId: string
  board: BacklogBoardResponse | undefined
  isLoading: boolean
  isError: boolean
  errorMessage: string | null
}) {
  const taskCount = board?.tasks?.length ?? 0
  const syncLabel = board?.updated_at ? formatSyncLabel(board.updated_at) : ''
  const backlogFile = board?.backlog_path ? basename(board.backlog_path) : ''
  const runsFile = board?.runs_log_path ? basename(board.runs_log_path) : ''

  return (
    <div className="flex flex-col">
      {/* ── Single merged board header ──────────────────────────────────── */}
      <div className="flex items-center gap-3 border-b border-[#E4E8F0] bg-white px-4 py-2.5 sm:px-6">
        {/* Left: title */}
        <div className="flex items-center gap-2">
          <LayoutGrid className="h-4 w-4 shrink-0 text-[#4051BF]" aria-hidden />
          <span className="text-sm font-semibold text-[#1A2332]">Board</span>
        </div>

        <div className="mx-1 h-4 w-px shrink-0 bg-[#E4E8F0]" aria-hidden />

        {/* Center: task count + sync */}
        {!isLoading && !isError && board && (
          <div className="flex items-center gap-2.5 text-[11px] text-[#8A93B0]">
            <span className="inline-flex items-center gap-1 rounded-full border border-[#E5E7EB] bg-[#F9FAFB] px-2 py-0.5 font-medium text-[#374151]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#4051BF]" aria-hidden />
              {taskCount} task{taskCount !== 1 ? 's' : ''}
            </span>
            {syncLabel && <span>Synced {syncLabel}</span>}
          </div>
        )}

        {/* Spacer */}
        <div className="flex-1" />

        {/* Right: file paths + refresh indicator */}
        <div className="flex items-center gap-2">
          {(backlogFile || runsFile) && (
            <div
              className="hidden items-center gap-1 sm:flex"
              title={[board?.backlog_path, board?.runs_log_path].filter(Boolean).join('\n')}
            >
              <FileJson className="h-3 w-3 shrink-0 text-[#C8CDE0]" aria-hidden />
              <span className="font-mono text-[10px] text-[#C8CDE0]">
                {backlogFile}
                {runsFile && runsFile !== backlogFile ? ` · ${runsFile}` : ''}
              </span>
            </div>
          )}

          {!isLoading && (
            <div className="flex items-center gap-1 text-[10px] text-[#C8CDE0]">
              <RefreshCw className="h-3 w-3" aria-hidden />
              <span className="hidden sm:inline">15s</span>
            </div>
          )}
        </div>
      </div>

      {/* ── Kanban ───────────────────────────────────────────────────────── */}
      <TaskBoard
        repoId={repoId}
        tasks={board?.tasks ?? []}
        hint={board?.hint ?? ''}
        isLoading={isLoading}
        isError={isError}
        errorMessage={errorMessage}
      />
    </div>
  )
}

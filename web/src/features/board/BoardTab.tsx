import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { TaskBoard } from '@/components/TaskBoard'

import type { BacklogBoardResponse } from '@/features/repos/types'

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
  return (
    <Card className="overflow-hidden border-[#E2E5EF] bg-white shadow-sm">
      <CardHeader className="border-b border-[#E2E5EF] bg-[#F8F9FC] pb-4">
        <CardTitle className="text-lg font-semibold tracking-tight text-[#454E6E]">
          Task board
        </CardTitle>
        <CardDescription className="max-w-3xl text-sm leading-relaxed text-[#6B7490]">
          Kanban view of backlog tasks. Click a card for findings, metadata, and worker run history
          (from <span className="font-mono text-[#454E6E]">runs.jsonl</span>). On small screens,
          swipe horizontally across columns; on wide screens, columns expand to fill the row.{' '}
          <strong className="text-[#454E6E]">Todo</strong> is queued;{' '}
          <strong className="text-[#4051BF]">In Progress</strong> is active work before a PR;{' '}
          <strong className="text-[#D95E1B]">In Review</strong> means a PR exists;{' '}
          <strong className="text-[#16A34A]">Done</strong> is finished;{' '}
          <strong className="text-[#DC2626]">Needs attention</strong> is blocked or errored.
        </CardDescription>
      </CardHeader>
      <CardContent className="pt-6">
        <TaskBoard
          repoId={repoId}
          tasks={board?.tasks ?? []}
          hint={board?.hint ?? ''}
          updatedAt={board?.updated_at ?? ''}
          backlogPath={board?.backlog_path ?? ''}
          runsLogPath={board?.runs_log_path}
          isLoading={isLoading}
          isError={isError}
          errorMessage={errorMessage}
        />
      </CardContent>
    </Card>
  )
}

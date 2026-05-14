import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { LayoutGrid, Loader2, Menu, Server, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Toaster } from 'sonner'

import { fetchJsonParsed } from '@/api/client'
import {
  BacklogBoardResponseSchema,
  DashboardReposResponseSchema,
  DeleteRepoResponseSchema,
  HealthResponseSchema,
  RepoEnvelopeSchema,
  type PatternIntent,
  type StoredRepo,
} from '@/api/schemas'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { AnalysisTab } from '@/features/analysis/AnalysisTab'
import { useAnalysisStream } from '@/features/analysis/useAnalysisStream'
import { AgentTab } from '@/features/agent/AgentTab'
import { BoardTab } from '@/features/board/BoardTab'
import { OverviewTab } from '@/features/overview/OverviewTab'
import { PatternEditor } from '@/features/patterns/PatternEditor'
import { AddRepoSheet } from '@/features/repos/AddRepoSheet'
import { ReposSidebar } from '@/features/repos/ReposSidebar'
import { type DashboardTab, normalizeDashboardTab } from '@/lib/dashboard-url'

export function AppShell() {
  const qc = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [sheetOpen, setSheetOpen] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [runKey, setRunKey] = useState(0)
  const [streamDryRun, setStreamDryRun] = useState(true)

  const repoParam = searchParams.get('repo')
  const tab = normalizeDashboardTab(searchParams.get('tab'))

  const reposQuery = useQuery({
    queryKey: ['dashboard-repos'],
    queryFn: () => fetchJsonParsed('/api/dashboard/repos', DashboardReposResponseSchema),
  })

  const repos = useMemo(() => reposQuery.data?.repos ?? [], [reposQuery.data])

  useEffect(() => {
    if (reposQuery.isPending) return

    if (repos.length === 0) {
      if (repoParam) {
        setSearchParams(
          (prev) => {
            const next = new URLSearchParams(prev)
            next.delete('repo')
            return next
          },
          { replace: true },
        )
      }
      return
    }

    const hasValidRepo =
      repoParam != null && repoParam !== '' && repos.some((r) => r.id === repoParam)
    if (!hasValidRepo) {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          next.set('repo', repos[0]!.id)
          next.set('tab', normalizeDashboardTab(next.get('tab')))
          return next
        },
        { replace: true },
      )
    }
  }, [reposQuery.isPending, repos, repoParam, setSearchParams])

  const resolvedRepoId = useMemo(() => {
    if (repoParam && repos.some((r) => r.id === repoParam)) return repoParam
    return repos[0]?.id ?? null
  }, [repos, repoParam])

  const selected = useMemo(
    () => (resolvedRepoId ? (repos.find((r) => r.id === resolvedRepoId) ?? null) : null),
    [repos, resolvedRepoId],
  )

  const setRepoInUrl = (id: string) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        next.set('repo', id)
        return next
      },
      { replace: true },
    )
  }

  const setTabInUrl = (nextTab: DashboardTab) => {
    setSearchParams(
      (prev) => {
        const n = new URLSearchParams(prev)
        n.set('tab', nextTab)
        return n
      },
      { replace: true },
    )
  }

  const patchRepo = useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: string
      body: Partial<StoredRepo> & { pattern_intents?: PatternIntent[]; analysis_guidance?: string }
    }) =>
      fetchJsonParsed(`/api/dashboard/repos/${encodeURIComponent(id)}`, RepoEnvelopeSchema, {
        method: 'PATCH',
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
      toast.success('Guidance saved')
    },
    onError: (e) => {
      toast.error(e instanceof Error ? e.message : 'Failed to save guidance')
    },
  })

  const deleteRepo = useMutation({
    mutationFn: (id: string) =>
      fetchJsonParsed(`/api/dashboard/repos/${encodeURIComponent(id)}`, DeleteRepoResponseSchema, {
        method: 'DELETE',
      }),
    onSuccess: (_, id) => {
      void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
      toast.success('Repository removed from dashboard')
      if (repoParam === id) {
        setSearchParams(
          (prev) => {
            const next = new URLSearchParams(prev)
            next.delete('repo')
            return next
          },
          { replace: true },
        )
      }
    },
    onError: (e) => {
      toast.error(e instanceof Error ? e.message : 'Failed to remove repository')
    },
  })

  const runStream = () => {
    if (!resolvedRepoId) return
    setRunKey((k) => k + 1)
  }

  const { lines: streamLines, busy: streamBusy } = useAnalysisStream({
    activeRepoId: resolvedRepoId,
    runKey,
    streamDryRun,
    qc,
  })

  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => fetchJsonParsed('/api/health', HealthResponseSchema),
  })

  const boardQuery = useQuery({
    queryKey: ['backlog-board', resolvedRepoId],
    queryFn: () =>
      fetchJsonParsed(
        `/api/dashboard/repos/${encodeURIComponent(resolvedRepoId!)}/backlog-board`,
        BacklogBoardResponseSchema,
      ),
    enabled: Boolean(resolvedRepoId),
    refetchInterval: 15_000,
  })

  return (
    <>
      <Toaster richColors position="top-right" />
      <div className="flex min-h-screen bg-[#F8F9FC]">
        <ReposSidebar
          repos={repos}
          activeRepoId={resolvedRepoId}
          onSelectRepo={setRepoInUrl}
          isLoading={reposQuery.isPending}
          isError={reposQuery.isError}
          error={reposQuery.error instanceof Error ? reposQuery.error : null}
          onRetry={() => void reposQuery.refetch()}
          isOpen={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
          addRepoSlot={
            <AddRepoSheet
              open={sheetOpen}
              onOpenChange={setSheetOpen}
              onRepoAdded={(repo) => setRepoInUrl(repo.id)}
            />
          }
        />

        <main className="flex min-w-0 flex-1 flex-col">
          <header className="flex items-center justify-between gap-3 border-b border-[#E2E5EF] bg-white px-4 py-4 sm:px-6">
            <div className="flex min-w-0 flex-1 items-start gap-3">
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="mt-0.5 shrink-0 text-[#454E6E] lg:hidden"
                aria-label="Open repositories menu"
                onClick={() => setSidebarOpen(true)}
              >
                <Menu className="h-5 w-5" />
              </Button>
              <div className="min-w-0">
              <h1 className="text-xl font-semibold tracking-tight text-[#454E6E]">
                {selected ? selected.name : 'Dashboard'}
              </h1>
              <div className="mt-1 flex items-center gap-2 text-sm text-[#9AA3BE]">
                <Server className="h-3.5 w-3.5" />
                {health.data?.ok ? (
                  <>
                    <span className="text-[#16A34A]">API connected</span>
                    {health.data.workspace_enforced ? (
                      <Badge
                        variant="secondary"
                        className="border border-[#C7CCEE] bg-[#EEF0FB] text-[11px] text-[#4051BF]"
                      >
                        path lock on
                      </Badge>
                    ) : (
                      <Badge
                        variant="outline"
                        className="border-[#E2E5EF] text-[11px] text-[#9AA3BE]"
                      >
                        path lock off
                      </Badge>
                    )}
                  </>
                ) : health.isPending ? (
                  'API…'
                ) : (
                  <span className="text-[#DC2626]">API offline</span>
                )}
              </div>
              </div>
            </div>
            {selected && (
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button
                    variant="destructive"
                    size="sm"
                    className="gap-1 bg-[#FEE2E2] text-[#DC2626] hover:bg-[#FCA5A5] hover:text-[#991B1B] border border-[#FCA5A5]"
                    disabled={deleteRepo.isPending}
                  >
                    {deleteRepo.isPending ? (
                      <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />
                    ) : (
                      <Trash2 className="h-4 w-4" />
                    )}
                    Remove
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent className="border-[#E2E5EF] bg-white text-[#454E6E]">
                  <AlertDialogHeader>
                    <AlertDialogTitle className="text-[#454E6E]">Remove repository?</AlertDialogTitle>
                    <AlertDialogDescription className="text-[#6B7490]">
                      Remove "{selected.name}" from this dashboard workspace. This does not delete
                      files on disk.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel className="border-[#E2E5EF] text-[#454E6E] hover:bg-[#F8F9FC]">
                      Cancel
                    </AlertDialogCancel>
                    <AlertDialogAction
                      className="bg-[#DC2626] text-white hover:bg-[#B91C1C]"
                      onClick={() => deleteRepo.mutate(selected.id)}
                    >
                      Remove
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            )}
          </header>

          {!selected ? (
            <div className="flex flex-1 items-center justify-center p-8 text-[#9AA3BE]">
              {reposQuery.isPending
                ? 'Loading repositories…'
                : 'Select or add a repository to configure patterns and run analysis.'}
            </div>
          ) : (
            <div className="flex-1 overflow-auto p-6">
              <Tabs
                value={tab}
                onValueChange={(v) => setTabInUrl(normalizeDashboardTab(v))}
                className="w-full max-w-none"
              >
                <TabsList className="border border-[#E2E5EF] bg-[#F8F9FC]">
                  <TabsTrigger
                    value="overview"
                    className="data-[state=active]:bg-white data-[state=active]:text-[#4051BF] data-[state=active]:shadow-sm text-[#6B7490]"
                  >
                    Overview
                  </TabsTrigger>
                  <TabsTrigger
                    value="patterns"
                    className="data-[state=active]:bg-white data-[state=active]:text-[#4051BF] data-[state=active]:shadow-sm text-[#6B7490]"
                  >
                    {'Patterns & targets'}
                  </TabsTrigger>
                  <TabsTrigger
                    value="agent"
                    className="data-[state=active]:bg-white data-[state=active]:text-[#4051BF] data-[state=active]:shadow-sm text-[#6B7490]"
                  >
                    Agent
                  </TabsTrigger>
                  <TabsTrigger
                    value="analysis"
                    className="data-[state=active]:bg-white data-[state=active]:text-[#4051BF] data-[state=active]:shadow-sm text-[#6B7490]"
                  >
                    Live analysis
                  </TabsTrigger>
                  <TabsTrigger
                    value="board"
                    className="gap-1.5 data-[state=active]:bg-white data-[state=active]:text-[#4051BF] data-[state=active]:shadow-sm text-[#6B7490]"
                  >
                    <LayoutGrid className="h-3.5 w-3.5" />
                    Task board
                  </TabsTrigger>
                </TabsList>

                <TabsContent value="overview">
                  <OverviewTab selected={selected} />
                </TabsContent>

                <TabsContent value="patterns">
                  <PatternEditor
                    key={`${selected.id}-${selected.updated_at}`}
                    repo={selected}
                    saving={patchRepo.isPending}
                    saveError={patchRepo.error instanceof Error ? patchRepo.error : null}
                    onSave={(guidance) =>
                      patchRepo.mutate({
                        id: selected.id,
                        body: { analysis_guidance: guidance, pattern_intents: [] },
                      })
                    }
                  />
                </TabsContent>

                <TabsContent value="agent">
                  <AgentTab
                    key={`${selected.id}-${selected.updated_at}`}
                    repoId={selected.id}
                    selected={selected}
                  />
                </TabsContent>

                <TabsContent value="board">
                  <BoardTab
                    repoId={selected.id}
                    board={boardQuery.data}
                    isLoading={boardQuery.isPending}
                    isError={boardQuery.isError}
                    errorMessage={
                      boardQuery.error instanceof Error ? boardQuery.error.message : null
                    }
                  />
                </TabsContent>

                <TabsContent value="analysis">
                  <AnalysisTab
                    streamDryRun={streamDryRun}
                    onStreamDryRunChange={setStreamDryRun}
                    onRun={runStream}
                    streamBusy={streamBusy}
                    streamLines={streamLines}
                  />
                </TabsContent>
              </Tabs>
            </div>
          )}
        </main>
      </div>
    </>
  )
}

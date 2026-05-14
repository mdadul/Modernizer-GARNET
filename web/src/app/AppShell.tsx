import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { LayoutGrid, Loader2, PanelLeft, Server, Trash2 } from 'lucide-react'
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
import { AgentTab } from '@/features/agent/AgentTab'
import { BoardTab } from '@/features/board/BoardTab'
import { OverviewTab } from '@/features/overview/OverviewTab'
import { PatternEditor } from '@/features/patterns/PatternEditor'
import { AddRepoSheet } from '@/features/repos/AddRepoSheet'
import { ReposSidebar } from '@/features/repos/ReposSidebar'
import { TerminalFab } from '@/features/terminal/TerminalFab'
import { TerminalSheet } from '@/features/terminal/TerminalSheet'
import { useTerminalStream } from '@/features/terminal/useTerminalStream'
import { type DashboardTab, normalizeDashboardTab } from '@/lib/dashboard-url'

export function AppShell() {
  const qc = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [sheetOpen, setSheetOpen] = useState(false)
  // Start open on desktop, closed on mobile (drawer starts hidden)
  const [sidebarOpen, setSidebarOpen] = useState(() => window.innerWidth >= 1024)
  const [terminalOpen, setTerminalOpen] = useState(false)
  const { lines: terminalLines, activeJobs, hasRunning, connectionState, clearLines } = useTerminalStream(true)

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
      <div className="flex min-h-screen bg-[#F7F8FA]">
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

        <main className="flex min-w-0 flex-1 flex-col overflow-x-hidden">
          {/* Top header */}
          <header className="flex items-center justify-between gap-3 border-b border-[#E4E8F0] bg-white px-4 py-3.5 sm:px-6">
            <div className="flex min-w-0 flex-1 items-center gap-3">
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="shrink-0 text-[#8A93B0] hover:text-[#1A2332]"
                aria-label={sidebarOpen ? 'Close sidebar' : 'Open sidebar'}
                onClick={() => setSidebarOpen((o) => !o)}
              >
                <PanelLeft className="h-5 w-5" />
              </Button>
              <div className="min-w-0">
                <h1 className="text-lg font-semibold tracking-tight text-[#1A2332]">
                  {selected ? selected.name : 'Dashboard'}
                </h1>
                <div className="mt-0.5 flex items-center gap-2 text-xs text-[#8A93B0]">
                  <Server className="h-3 w-3" />
                  {health.data?.ok ? (
                    <>
                      <span className="font-medium text-[#16A34A]">API connected</span>
                      {health.data.workspace_enforced ? (
                        <Badge className="border border-[#C7CCEE] bg-[#EEF0FB] px-1.5 py-0 text-[10px] font-medium text-[#4051BF]">
                          path lock on
                        </Badge>
                      ) : (
                        <Badge variant="outline" className="border-[#E4E8F0] px-1.5 py-0 text-[10px] text-[#8A93B0]">
                          path lock off
                        </Badge>
                      )}
                    </>
                  ) : health.isPending ? (
                    <span>Connecting…</span>
                  ) : (
                    <span className="font-medium text-[#DC2626]">API offline</span>
                  )}
                </div>
              </div>
            </div>

            {selected && (
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="gap-1.5 text-[#8A93B0] hover:bg-[#FEF2F2] hover:text-[#DC2626]"
                    disabled={deleteRepo.isPending}
                  >
                    {deleteRepo.isPending ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" />
                    ) : (
                      <Trash2 className="h-3.5 w-3.5" />
                    )}
                    Remove
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent className="border-[#E4E8F0] bg-white">
                  <AlertDialogHeader>
                    <AlertDialogTitle className="text-[#1A2332]">Remove repository?</AlertDialogTitle>
                    <AlertDialogDescription className="text-[#4B5772]">
                      Remove &ldquo;{selected.name}&rdquo; from this dashboard workspace. This does
                      not delete files on disk.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel className="border-[#E4E8F0] text-[#4B5772] hover:bg-[#F7F8FA]">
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

          {/* Main content */}
          {!selected ? (
            <div className="flex flex-1 items-center justify-center p-8 text-[#8A93B0]">
              {reposQuery.isPending
                ? 'Loading repositories…'
                : 'Select or add a repository to get started.'}
            </div>
          ) : (
            <div className="flex-1 overflow-x-hidden overflow-y-auto">
              <Tabs
                value={tab}
                onValueChange={(v) => setTabInUrl(normalizeDashboardTab(v))}
                className="flex w-full flex-col"
              >
                {/* Tab bar — sits flush against header */}
                <div className="bg-white px-4 sm:px-6">
                  <TabsList>
                    <TabsTrigger value="overview">Overview</TabsTrigger>
                    <TabsTrigger value="patterns">Patterns</TabsTrigger>
                    <TabsTrigger value="agent">Agent</TabsTrigger>
                    <TabsTrigger value="board">
                      <LayoutGrid className="h-3.5 w-3.5" />
                      Board
                    </TabsTrigger>
                  </TabsList>
                </div>

                {/* Tab content — each tab owns its padding; board is flush */}
                <TabsContent value="overview" className="p-4 sm:p-6">
                  <OverviewTab
                    selected={selected}
                    onTabChange={(t) => setTabInUrl(normalizeDashboardTab(t))}
                  />
                </TabsContent>

                <TabsContent value="patterns" className="p-4 sm:p-6">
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

                <TabsContent value="agent" className="p-4 sm:p-6">
                  <AgentTab
                    key={`${selected.id}-${selected.updated_at}`}
                    repoId={selected.id}
                    selected={selected}
                  />
                </TabsContent>

                {/* Board tab — full-bleed, board's own header handles padding */}
                <TabsContent value="board" className="mt-0">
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
              </Tabs>
            </div>
          )}
        </main>
      </div>
      <TerminalFab
        open={terminalOpen}
        onToggle={() => setTerminalOpen((o) => !o)}
        hasRunning={hasRunning}
      />
      <TerminalSheet
        open={terminalOpen}
        onClose={() => setTerminalOpen(false)}
        lines={terminalLines}
        activeJobs={activeJobs}
        connectionState={connectionState}
        onClear={clearLines}
      />
    </>
  )
}

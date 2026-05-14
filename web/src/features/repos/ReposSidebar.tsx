import { LayoutDashboard, X } from 'lucide-react'
import type { ReactNode } from 'react'

import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Separator } from '@/components/ui/separator'

import type { StoredRepo } from '@/features/repos/types'

type ReposSidebarProps = {
  repos: StoredRepo[]
  activeRepoId: string | null
  onSelectRepo: (id: string) => void
  isLoading: boolean
  isError: boolean
  error: Error | null
  onRetry: () => void
  addRepoSlot: ReactNode
  isOpen: boolean
  onClose: () => void
}

export function ReposSidebar({
  repos,
  activeRepoId,
  onSelectRepo,
  isLoading,
  isError,
  error,
  onRetry,
  addRepoSlot,
  isOpen,
  onClose,
}: ReposSidebarProps) {
  const handleSelect = (id: string) => {
    onSelectRepo(id)
    onClose()
  }

  return (
    <>
      {/* Mobile backdrop */}
      {isOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/30 backdrop-blur-sm lg:hidden"
          aria-hidden
          onClick={onClose}
        />
      )}

      <aside
        className={[
          'flex flex-col border-r border-[#E2E5EF] bg-white',
          // Mobile: fixed drawer that slides in
          'fixed inset-y-0 left-0 z-50 w-72 shadow-xl transition-transform duration-300 lg:static lg:z-auto lg:w-64 lg:shadow-none lg:transition-none',
          isOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0',
        ].join(' ')}
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-2 border-b border-[#E2E5EF] px-4 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#4051BF]">
              <LayoutDashboard className="h-4 w-4 text-white" />
            </div>
            <div>
              <span className="block text-sm font-semibold leading-tight tracking-tight text-[#454E6E]">
                Modernizer
              </span>
              <span className="block text-[10px] text-[#9AA3BE]">Legacy → Modern</span>
            </div>
          </div>
          {/* Close button — mobile only */}
          <button
            type="button"
            onClick={onClose}
            className="flex h-7 w-7 items-center justify-center rounded-md text-[#9AA3BE] hover:bg-[#F8F9FC] hover:text-[#454E6E] lg:hidden"
            aria-label="Close sidebar"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Add repo */}
        <div className="px-3 py-2">{addRepoSlot}</div>
        <Separator className="bg-[#E2E5EF]" />

        {/* Repo list label */}
        <div className="px-4 pb-1 pt-3">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#C8CDE0]">
            Repositories
          </span>
        </div>

        <ScrollArea className="flex-1 px-2 pb-3">
          <div className="flex flex-col gap-0.5 pr-2">
            {isLoading && (
              <div
                className="flex flex-col gap-2 px-2"
                role="status"
                aria-busy="true"
                aria-label="Loading repositories"
              >
                {Array.from({ length: 4 }).map((_, i) => (
                  <div
                    key={i}
                    className="flex flex-col gap-1.5 rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] px-3 py-2.5"
                  >
                    <div className="h-3.5 w-3/4 animate-pulse rounded bg-[#E2E5EF] motion-reduce:animate-none" />
                    <div className="h-2.5 w-full animate-pulse rounded bg-[#EEF0FB] motion-reduce:animate-none" />
                  </div>
                ))}
              </div>
            )}

            {isError && !isLoading && (
              <div className="flex flex-col items-stretch gap-2 px-2 py-2 text-center">
                <p className="text-sm text-[#DC2626]">
                  {error?.message ?? 'Failed to load repositories'}
                </p>
                <Button type="button" size="sm" variant="secondary" onClick={onRetry}>
                  Retry
                </Button>
              </div>
            )}

            {!isLoading &&
              !isError &&
              repos.map((r) => {
                const active = r.id === activeRepoId
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => handleSelect(r.id)}
                    className={[
                      'flex w-full flex-col rounded-lg border px-3 py-2.5 text-left text-sm transition-all',
                      active
                        ? 'border-[#C7CCEE] bg-[#EEF0FB]'
                        : 'border-transparent bg-transparent hover:bg-[#F8F9FC]',
                    ].join(' ')}
                  >
                    <div className="flex items-center gap-2">
                      {/* Active indicator dot */}
                      <span
                        className={[
                          'h-1.5 w-1.5 shrink-0 rounded-full',
                          active ? 'bg-[#4051BF]' : 'bg-transparent',
                        ].join(' ')}
                        aria-hidden
                      />
                      <span
                        className={[
                          'min-w-0 flex-1 truncate font-medium',
                          active ? 'text-[#4051BF]' : 'text-[#454E6E]',
                        ].join(' ')}
                      >
                        {r.name}
                      </span>
                    </div>
                    <span className="mt-0.5 truncate pl-3.5 text-[11px] text-[#9AA3BE]">
                      {r.github_repository
                        ? `github.com/${r.github_repository}`
                        : r.repo_root.split('/').slice(-2).join('/')}
                    </span>
                  </button>
                )
              })}

            {!repos.length && !isLoading && !isError && (
              <div className="mx-2 mt-2 rounded-lg border border-dashed border-[#E2E5EF] px-3 py-4 text-center">
                <p className="text-xs font-medium text-[#C8CDE0]">No repositories yet</p>
                <p className="mt-0.5 text-[11px] text-[#C8CDE0]">
                  Add one above to get started.
                </p>
              </div>
            )}
          </div>
        </ScrollArea>

        {/* Footer hint */}
        <div className="border-t border-[#E2E5EF] px-4 py-3">
          <p className="text-[10px] leading-relaxed text-[#C8CDE0]">
            Each repo stores its own profile, backlog, and run history.
          </p>
        </div>
      </aside>
    </>
  )
}

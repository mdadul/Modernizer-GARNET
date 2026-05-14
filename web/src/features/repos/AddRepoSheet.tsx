import { useMutation, useQueryClient } from '@tanstack/react-query'
import { FolderGit, Loader2, Plus } from 'lucide-react'
import { useCallback, useState } from 'react'
import { toast } from 'sonner'

import { fetchJsonParsed } from '@/api/client'
import { RepoEnvelopeSchema, type StoredRepo } from '@/api/schemas'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet'
import { useCloneJobStream } from './useCloneJobStream'

type AddRepoSheetProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  onRepoAdded: (repo: StoredRepo) => void
}

export function AddRepoSheet({ open, onOpenChange, onRepoAdded }: AddRepoSheetProps) {
  const qc = useQueryClient()
  const [addSource, setAddSource] = useState<'github' | 'manual'>('github')
  const [newName, setNewName] = useState('')
  const [newRoot, setNewRoot] = useState('')
  const [newProfile, setNewProfile] = useState('data/profiles/example-php.yaml')
  const [newBacklog, setNewBacklog] = useState('')
  const [newRuns, setNewRuns] = useState('')
  const [ghUrl, setGhUrl] = useState('')
  const [ghDisplayName, setGhDisplayName] = useState('')
  const [ghRef, setGhRef] = useState('')

  const resetForm = () => {
    setNewName('')
    setNewRoot('')
    setNewProfile('data/profiles/example-php.yaml')
    setNewBacklog('')
    setNewRuns('')
    setGhUrl('')
    setGhDisplayName('')
    setGhRef('')
    setAddSource('github')
  }

  const handleSheetOpenChange = (next: boolean) => {
    if (!next) {
      resetForm()
      resetClone()
    }
    onOpenChange(next)
  }

  const handleRepoReady = useCallback(
    (repo: StoredRepo) => {
      void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
      toast.success(`Imported "${repo.name}" from GitHub`)
      onRepoAdded(repo)
      resetForm()
      onOpenChange(false)
    },
    [qc, onRepoAdded, onOpenChange],
  )

  const { state: cloneState, startClone, reset: resetClone } = useCloneJobStream(handleRepoReady)
  const isCloning = cloneState.status === 'starting' || cloneState.status === 'cloning'

  const createRepo = useMutation({
    mutationFn: () =>
      fetchJsonParsed(
        '/api/dashboard/repos',
        RepoEnvelopeSchema,
        {
          method: 'POST',
          body: JSON.stringify({
            name: newName.trim(),
            repo_root: newRoot.trim(),
            profile_path: newProfile.trim(),
            backlog_path: newBacklog.trim() || null,
            runs_log_path: newRuns.trim() || null,
          }),
        },
      ),
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
      toast.success(`Repository "${data.repo.name}" added`)
      onRepoAdded(data.repo)
      resetForm()
      onOpenChange(false)
    },
    onError: (e) => {
      toast.error(e instanceof Error ? e.message : 'Failed to add repository')
    },
  })


  return (
    <Sheet open={open} onOpenChange={handleSheetOpenChange}>
      <SheetTrigger asChild>
        <Button
          variant="secondary"
          className="w-full justify-start gap-2 border border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] hover:bg-[#EEF0FB] hover:text-[#4051BF] hover:border-[#C7CCEE]"
          size="sm"
        >
          <Plus className="h-4 w-4" />
          Add repository
        </Button>
      </SheetTrigger>
      <SheetContent side="right" className="overflow-y-auto border-[#E2E5EF] bg-white">
        <SheetHeader>
          <SheetTitle className="text-[#454E6E]">Add repository</SheetTitle>
          <SheetDescription className="text-[#6B7490]">
            Import from GitHub (clone + generated profile) or register paths you manage yourself.
            Private repos need{' '}
            <code className="rounded border border-[#E2E5EF] bg-[#F8F9FC] px-1 text-xs text-[#4051BF]">
              GITHUB_TOKEN
            </code>{' '}
            on the API host.
          </SheetDescription>
        </SheetHeader>
        <div className="mt-5 flex gap-2 rounded-xl border border-[#E2E5EF] bg-[#F8F9FC] p-1">
          <button
            type="button"
            onClick={() => setAddSource('github')}
            className={`flex flex-1 items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${
              addSource === 'github'
                ? 'bg-[#4051BF] text-white shadow-sm'
                : 'text-[#6B7490] hover:text-[#454E6E] hover:bg-white'
            }`}
          >
            <FolderGit className="h-4 w-4" />
            GitHub
          </button>
          <button
            type="button"
            onClick={() => setAddSource('manual')}
            className={`flex flex-1 items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${
              addSource === 'manual'
                ? 'bg-[#4051BF] text-white shadow-sm'
                : 'text-[#6B7490] hover:text-[#454E6E] hover:bg-white'
            }`}
          >
            Manual paths
          </button>
        </div>

        {addSource === 'github' ? (
          <div className="mt-6 flex flex-col gap-4">
            <div className="space-y-2">
              <Label htmlFor="ghurl" className="text-sm font-medium text-[#454E6E]">
                GitHub repository URL
              </Label>
              <Input
                id="ghurl"
                value={ghUrl}
                onChange={(e) => setGhUrl(e.target.value)}
                placeholder="https://github.com/org/repo"
                autoComplete="off"
                disabled={isCloning}
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF] disabled:opacity-50"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="ghnm" className="text-sm font-medium text-[#454E6E]">
                Display name (optional)
              </Label>
              <Input
                id="ghnm"
                value={ghDisplayName}
                onChange={(e) => setGhDisplayName(e.target.value)}
                placeholder="Defaults to owner/repo"
                disabled={isCloning}
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF] disabled:opacity-50"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="ghref" className="text-sm font-medium text-[#454E6E]">
                Branch or tag (optional)
              </Label>
              <Input
                id="ghref"
                value={ghRef}
                onChange={(e) => setGhRef(e.target.value)}
                placeholder="Uses GitHub default branch if empty"
                disabled={isCloning}
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF] disabled:opacity-50"
              />
            </div>
            <p className="rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] p-3 text-xs leading-relaxed text-[#6B7490]">
              The server clones into{' '}
              <code className="text-[#4051BF]">MODERNIZER_WEB_DATA</code>/workspaces, writes{' '}
              <code className="text-[#4051BF]">profile.yaml</code> with{' '}
              <code className="text-[#4051BF]">github.repository</code>, backlog paths, and starter
              patterns from detected language (composer → PHP, package.json → JS, etc.).
            </p>

            {/* Progress bar — visible while cloning */}
            {isCloning && (
              <div className="space-y-2 rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] p-3">
                <div className="flex items-center justify-between text-xs font-medium text-[#454E6E]">
                  <span className="capitalize">{cloneState.phase.replace(/_/g, ' ')}</span>
                  <span>{cloneState.pct}%</span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-[#E2E5EF]">
                  <div
                    className="h-full rounded-full bg-[#4051BF] transition-all duration-300"
                    style={{ width: `${cloneState.pct}%` }}
                  />
                </div>
                {cloneState.message && (
                  <p className="truncate text-xs text-[#6B7490]">{cloneState.message}</p>
                )}
              </div>
            )}

            <Button
              disabled={!ghUrl.trim() || isCloning}
              onClick={() => void startClone({ githubUrl: ghUrl, displayName: ghDisplayName, gitRef: ghRef })}
              className="bg-[#4051BF] text-white hover:bg-[#3344A8]"
            >
              {isCloning ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />
                  Cloning…
                </>
              ) : (
                <>
                  <FolderGit className="h-4 w-4" />
                  Clone and set up profile
                </>
              )}
            </Button>
            {cloneState.status === 'failed' && cloneState.error && (
              <p className="rounded-lg border border-[#FCA5A5] bg-[#FEE2E2] px-3 py-2 text-sm text-[#DC2626]">
                {cloneState.error}
              </p>
            )}
          </div>
        ) : (
          <div className="mt-6 flex flex-col gap-4">
            <div className="space-y-2">
              <Label htmlFor="nm" className="text-sm font-medium text-[#454E6E]">
                Display name
              </Label>
              <Input
                id="nm"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Payments monolith"
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF]"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="root" className="text-sm font-medium text-[#454E6E]">
                Repo root (absolute)
              </Label>
              <Input
                id="root"
                value={newRoot}
                onChange={(e) => setNewRoot(e.target.value)}
                placeholder="/path/to/checkout"
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF]"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="prof" className="text-sm font-medium text-[#454E6E]">
                Profile YAML
              </Label>
              <Input
                id="prof"
                value={newProfile}
                onChange={(e) => setNewProfile(e.target.value)}
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] focus-visible:ring-[#4051BF]"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="bl" className="text-sm font-medium text-[#454E6E]">
                Backlog JSON (optional)
              </Label>
              <Input
                id="bl"
                value={newBacklog}
                onChange={(e) => setNewBacklog(e.target.value)}
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF]"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="rl" className="text-sm font-medium text-[#454E6E]">
                Runs log (optional)
              </Label>
              <Input
                id="rl"
                value={newRuns}
                onChange={(e) => setNewRuns(e.target.value)}
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF]"
              />
            </div>
            <Button
              disabled={!newName.trim() || !newRoot.trim() || createRepo.isPending}
              onClick={() => createRepo.mutate()}
              className="bg-[#4051BF] text-white hover:bg-[#3344A8]"
            >
              {createRepo.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> Saving…
                </>
              ) : (
                'Save repository'
              )}
            </Button>
            {createRepo.isError && (
              <p className="rounded-lg border border-[#FCA5A5] bg-[#FEE2E2] px-3 py-2 text-sm text-[#DC2626]">
                {(createRepo.error as Error).message}
              </p>
            )}
          </div>
        )}
      </SheetContent>
    </Sheet>
  )
}

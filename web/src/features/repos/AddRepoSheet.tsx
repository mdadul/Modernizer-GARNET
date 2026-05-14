import { useMutation, useQueryClient } from '@tanstack/react-query'
import { FolderGit, Loader2, Plus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { fetchJsonParsed } from '@/api/client'
import { FromGitHubResponseSchema, RepoEnvelopeSchema, type StoredRepo } from '@/api/schemas'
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
    if (!next) resetForm()
    onOpenChange(next)
  }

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

  const fromGithub = useMutation({
    mutationFn: () =>
      fetchJsonParsed(
        '/api/dashboard/repos/from-github',
        FromGitHubResponseSchema,
        {
          method: 'POST',
          body: JSON.stringify({
            github_url: ghUrl.trim(),
            display_name: ghDisplayName.trim() || null,
            git_ref: ghRef.trim() || null,
          }),
        },
      ),
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
      toast.success(`Imported "${data.repo.name}" from GitHub`)
      onRepoAdded(data.repo)
      resetForm()
      onOpenChange(false)
    },
    onError: (e) => {
      toast.error(e instanceof Error ? e.message : 'GitHub import failed')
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
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF]"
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
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF]"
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
                className="border-[#E2E5EF] bg-[#F8F9FC] text-[#454E6E] placeholder:text-[#C8CDE0] focus-visible:ring-[#4051BF]"
              />
            </div>
            <p className="rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] p-3 text-xs leading-relaxed text-[#6B7490]">
              The server clones into{' '}
              <code className="text-[#4051BF]">MODERNIZER_WEB_DATA</code>/workspaces, writes{' '}
              <code className="text-[#4051BF]">profile.yaml</code> with{' '}
              <code className="text-[#4051BF]">github.repository</code>, backlog paths, and starter
              patterns from detected language (composer → PHP, package.json → JS, etc.).
            </p>
            <Button
              disabled={!ghUrl.trim() || fromGithub.isPending}
              onClick={() => fromGithub.mutate()}
              className="bg-[#4051BF] text-white hover:bg-[#3344A8]"
            >
              {fromGithub.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />
                  Cloning and generating profile…
                </>
              ) : (
                <>
                  <FolderGit className="h-4 w-4" />
                  Clone and set up profile
                </>
              )}
            </Button>
            {fromGithub.isError && (
              <p className="rounded-lg border border-[#FCA5A5] bg-[#FEE2E2] px-3 py-2 text-sm text-[#DC2626]">
                {(fromGithub.error as Error).message}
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

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Loader2, Play, RefreshCw } from 'lucide-react'
import { useCallback, useState } from 'react'
import { toast } from 'sonner'

import { fetchJsonParsed } from '@/api/client'
import {
  AgentJobStartResponseSchema,
  AgentJobStatusSchema,
  AgentPreflightResponseSchema,
  RepoEnvelopeSchema,
  type StoredRepo,
} from '@/api/schemas'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

type AgentKind = 'first_start' | 'run_cycle' | 'discover' | 'worker' | 'governance'

export function AgentTab({
  repoId,
  selected,
}: {
  repoId: string
  selected: StoredRepo
}) {
  const qc = useQueryClient()
  const [governanceOut, setGovernanceOut] = useState(selected.governance_output_path ?? '')
  const [patternDocs, setPatternDocs] = useState((selected.pattern_doc_paths ?? []).join('\n'))
  const [collectionMonth, setCollectionMonth] = useState(selected.agent_collection_month ?? '')
  const [collectionWeek, setCollectionWeek] = useState(selected.agent_collection_week ?? '')
  const [workerWeek, setWorkerWeek] = useState(selected.agent_worker_target_week ?? '')
  const [maxNew, setMaxNew] = useState(selected.agent_max_new_tasks != null ? String(selected.agent_max_new_tasks) : '')
  const [autonomous, setAutonomous] = useState(selected.agent_autonomous_enabled ?? false)
  const [intervalSec, setIntervalSec] = useState(String(selected.agent_interval_seconds ?? 3600))
  const [jobId, setJobId] = useState<string | null>(null)
  const [jobLog, setJobLog] = useState<string[]>([])

  const preflight = useQuery({
    queryKey: ['agent-preflight', repoId],
    queryFn: () =>
      fetchJsonParsed(`/api/dashboard/repos/${encodeURIComponent(repoId)}/agent-preflight`, AgentPreflightResponseSchema),
    enabled: Boolean(repoId),
  })

  const saveSettings = useMutation({
    mutationFn: async () => {
      const maxParsed = maxNew.trim() === '' ? null : Number.parseInt(maxNew, 10)
      const intParsed = Number.parseInt(intervalSec, 10)
      const body = {
        governance_output_path: governanceOut.trim() || null,
        pattern_doc_paths: patternDocs
          .split('\n')
          .map((s) => s.trim())
          .filter(Boolean),
        agent_collection_month: collectionMonth.trim() || null,
        agent_collection_week: collectionWeek.trim() || null,
        agent_worker_target_week: workerWeek.trim() || null,
        agent_max_new_tasks: Number.isNaN(maxParsed as number) ? null : maxParsed,
        agent_autonomous_enabled: autonomous,
        agent_interval_seconds: Number.isNaN(intParsed) ? 3600 : Math.min(604800, Math.max(60, intParsed)),
      }
      return fetchJsonParsed(`/api/dashboard/repos/${encodeURIComponent(repoId)}`, RepoEnvelopeSchema, {
        method: 'PATCH',
        body: JSON.stringify(body),
      })
    },
    onSuccess: () => {
      toast.success('Agent settings saved')
      void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
      void qc.invalidateQueries({ queryKey: ['agent-preflight', repoId] })
    },
    onError: (e: Error) => toast.error(e.message),
  })

  const startJob = useMutation({
    mutationFn: async (opts: { kind: AgentKind; dryRun: boolean; skipDiscover?: boolean }) => {
      const res = await fetchJsonParsed(
        `/api/dashboard/repos/${encodeURIComponent(repoId)}/agent-jobs`,
        AgentJobStartResponseSchema,
        {
          method: 'POST',
          body: JSON.stringify({
            kind: opts.kind,
            dry_run: opts.dryRun,
            skip_discover: opts.skipDiscover ?? false,
            skip_governance: false,
          }),
        },
      )
      return res
    },
    onError: (e: Error) => toast.error(e.message),
  })

  const pollJob = useCallback(async (id: string) => {
    const lines: string[] = []
    let lastCount = 0
    for (let i = 0; i < 600; i++) {
      const st = await fetchJsonParsed(
        `/api/dashboard/repos/${encodeURIComponent(repoId)}/agent-jobs/${encodeURIComponent(id)}`,
        AgentJobStatusSchema,
      )
      if (st.event_count > lastCount) {
        lines.push(`[${st.status}] events: ${st.event_count}`)
        lastCount = st.event_count
      }
      if (st.status === 'completed' || st.status === 'failed') {
        if (st.error) lines.push(`Error: ${st.error}`)
        if (st.summary) lines.push(`Summary: ${JSON.stringify(st.summary, null, 2)}`)
        setJobLog(lines)
        toast.success(st.status === 'completed' ? 'Agent job completed' : 'Agent job failed')
        void qc.invalidateQueries({ queryKey: ['backlog-board', repoId] })
        void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
        setJobId(null)
        return
      }
      await new Promise((r) => setTimeout(r, 800))
    }
    setJobLog((prev) => [...prev, 'Poll timeout — check API logs.'])
    setJobId(null)
  }, [qc, repoId])

  const runKind = async (kind: AgentKind, dryRun: boolean, skipDiscover?: boolean) => {
    setJobLog([])
    const res = await startJob.mutateAsync({ kind, dryRun, skipDiscover })
    setJobId(res.job_id)
    void pollJob(res.job_id)
  }

  const busy = startJob.isPending || jobId !== null

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="border-[#E2E5EF] bg-white shadow-sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base text-[#454E6E]">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF0FB]">
              <Bot className="h-4 w-4 text-[#4051BF]" />
            </span>
            Setup &amp; autonomy
          </CardTitle>
          <CardDescription className="text-[#6B7490]">
            Configure governance paths, discover filters, and optional background cycles. Save before starting jobs.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="border-[#E2E5EF]"
              onClick={() => void preflight.refetch()}
              disabled={preflight.isFetching}
            >
              {preflight.isFetching ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              Check preflight
            </Button>
            {preflight.data && (
              <span className={preflight.data.ok ? 'text-[#16A34A]' : 'text-[#DC2626]'}>
                {preflight.data.ok ? 'Paths OK' : 'Fix errors below'}
              </span>
            )}
          </div>
          {preflight.data?.errors?.length ? (
            <ul className="list-disc space-y-1 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2 text-[#991B1B]">
              {preflight.data.errors.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          ) : null}
          {preflight.data?.warnings?.length ? (
            <ul className="list-disc space-y-1 rounded-lg border border-[#FDE68A] bg-[#FFFBEB] px-4 py-2 text-[#854D0E]">
              {preflight.data.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          ) : null}

          <div className="space-y-2">
            <Label className="text-[#454E6E]">Governance output path (optional)</Label>
            <Input
              value={governanceOut}
              onChange={(e) => setGovernanceOut(e.target.value)}
              placeholder="e.g. docs/governance.md"
              className="font-mono text-xs"
            />
          </div>
          <div className="space-y-2">
            <Label className="text-[#454E6E]">Pattern doc paths (one per line, optional)</Label>
            <textarea
              value={patternDocs}
              onChange={(e) => setPatternDocs(e.target.value)}
              rows={4}
              className="w-full rounded-md border border-[#E2E5EF] bg-white px-3 py-2 font-mono text-xs text-[#454E6E] shadow-sm"
              placeholder="docs/patterns.md"
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label className="text-[#454E6E]">Collection month (YYYY-MM)</Label>
              <Input value={collectionMonth} onChange={(e) => setCollectionMonth(e.target.value)} className="font-mono text-xs" />
            </div>
            <div className="space-y-2">
              <Label className="text-[#454E6E]">Collection week (ISO)</Label>
              <Input value={collectionWeek} onChange={(e) => setCollectionWeek(e.target.value)} className="font-mono text-xs" />
            </div>
            <div className="space-y-2">
              <Label className="text-[#454E6E]">Worker target week</Label>
              <Input value={workerWeek} onChange={(e) => setWorkerWeek(e.target.value)} className="font-mono text-xs" />
            </div>
            <div className="space-y-2">
              <Label className="text-[#454E6E]">Max new tasks (discover cap)</Label>
              <Input value={maxNew} onChange={(e) => setMaxNew(e.target.value)} className="font-mono text-xs" />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex cursor-pointer items-center gap-2 text-[#454E6E]">
              <input type="checkbox" checked={autonomous} onChange={(e) => setAutonomous(e.target.checked)} className="h-4 w-4 rounded" />
              Autonomous scheduler (discover + worker on interval)
            </label>
            <div className="flex items-center gap-2">
              <Label className="text-[#6B7490]">Interval (sec)</Label>
              <Input
                className="w-24 font-mono text-xs"
                value={intervalSec}
                onChange={(e) => setIntervalSec(e.target.value)}
              />
            </div>
          </div>
          {selected.agent_last_cycle_at && (
            <p className="text-xs text-[#9AA3BE]">Last cycle: {selected.agent_last_cycle_at}</p>
          )}
          <Button type="button" onClick={() => saveSettings.mutate()} disabled={saveSettings.isPending} className="bg-[#4051BF]">
            {saveSettings.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Save settings
          </Button>
        </CardContent>
      </Card>

      <Card className="border-[#E2E5EF] bg-white shadow-sm">
        <CardHeader>
          <CardTitle className="text-base text-[#454E6E]">Run agent</CardTitle>
          <CardDescription className="text-[#6B7490]">
            <strong>First start</strong> runs the same sequence as <code className="text-xs">run_cycle</code>: optional governance,
            discover, then worker (respects <code className="text-xs">tasks_per_invocation</code>).
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <Button type="button" disabled={busy} onClick={() => void runKind('first_start', false)} className="gap-1 bg-[#4051BF]">
              <Play className="h-4 w-4" />
              Start agent (first cycle)
            </Button>
            <Button type="button" variant="outline" disabled={busy} onClick={() => void runKind('run_cycle', true)}>
              Dry run cycle
            </Button>
            <Button type="button" variant="outline" disabled={busy} onClick={() => void runKind('discover', false)}>
              Discover only
            </Button>
            <Button type="button" variant="outline" disabled={busy} onClick={() => void runKind('worker', false, true)}>
              Worker only
            </Button>
            <Button type="button" variant="secondary" disabled={busy} onClick={() => void runKind('governance', false)}>
              Governance only
            </Button>
          </div>
          {busy && <p className="text-xs text-[#9AA3BE]">Job running… UI polls status (worker can take several minutes).</p>}
          {jobLog.length > 0 && (
            <pre className="max-h-64 overflow-auto rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] p-3 font-mono text-[11px] text-[#454E6E]">
              {jobLog.join('\n')}
            </pre>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

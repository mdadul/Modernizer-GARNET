import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Bot,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Filter,
  GitPullRequest,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  Settings2,
  Wrench,
  Zap,
} from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { fetchJsonParsed } from '@/api/client'
import {
  AgentPreflightResponseSchema,
  RecoverStaleResponseSchema,
  RepoEnvelopeSchema,
  type StoredRepo,
} from '@/api/schemas'
import { PipelineStepper } from '@/components/ui/pipeline-stepper'
import { ProgressRing } from '@/components/ui/progress-ring'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { cn } from '@/lib/utils'
import { useAgentJobStream, type AgentKind } from './useAgentJobStream'

// ─── Helpers ────────────────────────────────────────────────────────────────

function parseOptionalPositiveInt(raw: string): number | null {
  const t = raw.trim()
  if (!t) return null
  const n = Number.parseInt(t, 10)
  if (Number.isNaN(n) || n < 0) return null
  return n
}

function formatApproxNextRun(
  lastCycleIso: string | null | undefined,
  intervalSeconds: number,
): string | null {
  if (!lastCycleIso?.trim()) return null
  const t = Date.parse(lastCycleIso)
  if (Number.isNaN(t)) return null
  const nextMs = t + Math.max(60, intervalSeconds) * 1000
  return new Date(nextMs).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function formatIntervalHuman(secs: number): string {
  if (secs < 60) return `${secs} sec`
  if (secs < 3600) return `${Math.round(secs / 60)} min`
  if (secs < 86400) {
    const h = secs / 3600
    return h === Math.floor(h) ? `${h} hour${h !== 1 ? 's' : ''}` : `${(secs / 3600).toFixed(1)} hours`
  }
  const d = secs / 86400
  return d === Math.floor(d) ? `${d} day${d !== 1 ? 's' : ''}` : `${(secs / 86400).toFixed(1)} days`
}

// ─── Sub-components ──────────────────────────────────────────────────────────

function OptionalChip() {
  return (
    <span className="ml-1.5 inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium bg-[#F0F2F7] text-[#8A93B0]">
      optional
    </span>
  )
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p className="mb-2 text-xs font-semibold text-[#4B5772]">{children}</p>
  )
}

function CollapsibleSection({
  icon,
  title,
  hint,
  children,
}: {
  icon: React.ReactNode
  title: string
  hint?: string
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(false)
  return (
    <div className="rounded-lg border border-[#E4E8F0] bg-[#FAFBFD]">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2.5 px-4 py-3 text-left"
      >
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-[#EEF0FB] text-[#4051BF]">
          {icon}
        </span>
        <span className="flex-1">
          <span className="block text-sm font-medium text-[#1A2332]">{title}</span>
          {hint && !open && (
            <span className="block text-[11px] text-[#8A93B0]">{hint}</span>
          )}
        </span>
        {open ? (
          <ChevronDown className="h-4 w-4 text-[#8A93B0]" />
        ) : (
          <ChevronRight className="h-4 w-4 text-[#8A93B0]" />
        )}
      </button>
      {open && <div className="border-t border-[#E4E8F0] px-4 pb-4 pt-3">{children}</div>}
    </div>
  )
}

// ─── How it works banner ─────────────────────────────────────────────────────

const PIPELINE_STEPS = [
  {
    icon: <Bot className="h-4 w-4" />,
    number: '1',
    title: 'Governance',
    desc: "Writes a policy report with Dos & Don'ts for your team",
    optional: true,
  },
  {
    icon: <Search className="h-4 w-4" />,
    number: '2',
    title: 'Discover',
    desc: 'Scans the codebase and adds modernization tasks to the backlog',
    optional: false,
  },
  {
    icon: <Wrench className="h-4 w-4" />,
    number: '3',
    title: 'Worker',
    desc: 'Picks a task, refactors the code, and commits the changes',
    optional: false,
  },
  {
    icon: <GitPullRequest className="h-4 w-4" />,
    number: '4',
    title: 'Pull Request',
    desc: 'Opens a PR on GitHub for review and merge',
    optional: false,
  },
]

function HowItWorksBanner() {
  return (
    <div className="rounded-xl border border-[#E4E8F0] bg-white p-4">
      <p className="mb-3 text-xs font-semibold text-[#4B5772]">How it works</p>
      <div className="flex flex-wrap items-start gap-2">
        {PIPELINE_STEPS.map((step, i) => (
          <div key={step.number} className="flex items-start gap-2">
            <div className="flex min-w-0 flex-col items-start gap-1">
              <div className="flex items-center gap-1.5">
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#EEF0FB] text-[10px] font-bold text-[#4051BF]">
                  {step.number}
                </span>
                <span className="flex items-center gap-1 text-sm font-medium text-[#1A2332]">
                  {step.title}
                  {step.optional && (
                    <span className="text-[10px] font-normal text-[#8A93B0]">(optional)</span>
                  )}
                </span>
              </div>
              <p className="max-w-[160px] text-[11px] leading-relaxed text-[#8A93B0]">
                {step.desc}
              </p>
            </div>
            {i < PIPELINE_STEPS.length - 1 && (
              <span className="mt-1.5 shrink-0 text-[#C9D0E3]">→</span>
            )}
          </div>
        ))}
      </div>
      <p className="mt-3 text-[11px] text-[#8A93B0]">
        Use <strong className="text-[#4B5772]">Start first cycle</strong> to run all phases in
        sequence, or trigger individual phases from the Run panel.
        Use <strong className="text-[#4B5772]">Dry run</strong> to preview without writing files or
        creating PRs.
      </p>
    </div>
  )
}

// ─── Preflight status bar ────────────────────────────────────────────────────

function PreflightBar({
  preflight,
  onRecheck,
}: {
  preflight: ReturnType<typeof useQuery<{ ok: boolean; errors?: string[]; warnings?: string[]; bedrock_configured?: boolean }>>
  onRecheck: () => void
}) {
  const data = preflight.data
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-[#E4E8F0] bg-[#F7F8FA] px-3 py-2.5">
      {/* Status indicator */}
      {!data ? (
        <span className="flex items-center gap-1.5 text-xs text-[#8A93B0]">
          <span className="h-2 w-2 rounded-full bg-[#C9D0E3]" />
          Run preflight to verify your setup before starting jobs
        </span>
      ) : data.ok ? (
        <span className="flex items-center gap-1.5 text-xs font-medium text-[#16A34A]">
          <span className="h-2 w-2 rounded-full bg-[#16A34A]" />
          Paths OK
        </span>
      ) : (
        <span className="flex items-center gap-1.5 text-xs font-medium text-[#DC2626]">
          <span className="h-2 w-2 rounded-full bg-[#DC2626]" />
          Setup issues found
        </span>
      )}

      {/* Bedrock status */}
      {data && (
        <span
          className={cn(
            'rounded px-1.5 py-0.5 text-[10px] font-medium',
            data.bedrock_configured === false
              ? 'bg-[#FFFBEB] text-[#B45309]'
              : 'bg-[#DCFCE7] text-[#16A34A]',
          )}
        >
          {data.bedrock_configured === false ? 'Bedrock: not configured' : 'Bedrock: connected'}
        </span>
      )}

      {/* Re-check button */}
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="ml-auto h-6 gap-1 px-2 text-[11px] text-[#4B5772] hover:text-[#1A2332]"
        onClick={onRecheck}
        disabled={preflight.isFetching}
      >
        {preflight.isFetching ? (
          <Loader2 className="h-3 w-3 animate-spin motion-reduce:animate-none" />
        ) : (
          <RefreshCw className="h-3 w-3" />
        )}
        {data ? 'Re-check' : 'Check now'}
      </Button>
    </div>
  )
}

// ─── Main component ──────────────────────────────────────────────────────────

export function AgentTab({ repoId, selected }: { repoId: string; selected: StoredRepo }) {
  const qc = useQueryClient()
  const { state: jobState, startJob, reset: resetJob } = useAgentJobStream(repoId, qc)

  const [governanceOut, setGovernanceOut] = useState(selected.governance_output_path ?? '')
  const [patternDocs, setPatternDocs] = useState((selected.pattern_doc_paths ?? []).join('\n'))
  const [collectionMonth, setCollectionMonth] = useState(selected.agent_collection_month ?? '')
  const [collectionWeek, setCollectionWeek] = useState(selected.agent_collection_week ?? '')
  const [workerWeek, setWorkerWeek] = useState(selected.agent_worker_target_week ?? '')
  const [maxNew, setMaxNew] = useState(
    selected.agent_max_new_tasks != null ? String(selected.agent_max_new_tasks) : '',
  )
  const [maxDiscoverDay, setMaxDiscoverDay] = useState(
    selected.agent_orchestration_max_discover_per_day != null
      ? String(selected.agent_orchestration_max_discover_per_day)
      : '',
  )
  const [maxDiscoverWeek, setMaxDiscoverWeek] = useState(
    selected.agent_orchestration_max_discover_per_week != null
      ? String(selected.agent_orchestration_max_discover_per_week)
      : '',
  )
  const [maxWorkerDay, setMaxWorkerDay] = useState(
    selected.agent_orchestration_max_worker_tasks_per_day != null
      ? String(selected.agent_orchestration_max_worker_tasks_per_day)
      : '',
  )
  const [maxPrReviewDay, setMaxPrReviewDay] = useState(
    selected.agent_orchestration_max_pr_review_cycles_per_day != null
      ? String(selected.agent_orchestration_max_pr_review_cycles_per_day)
      : '',
  )
  const [prReviewNumber, setPrReviewNumber] = useState('')
  const [autonomous, setAutonomous] = useState(selected.agent_autonomous_enabled ?? false)
  const [intervalSec, setIntervalSec] = useState(String(selected.agent_interval_seconds ?? 3600))
  const [recoverMinutes, setRecoverMinutes] = useState('90')
  const [logExpanded, setLogExpanded] = useState(false)

  const preflight = useQuery({
    queryKey: ['agent-preflight', repoId],
    queryFn: () =>
      fetchJsonParsed(
        `/api/dashboard/repos/${encodeURIComponent(repoId)}/agent-preflight`,
        AgentPreflightResponseSchema,
      ),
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
        agent_interval_seconds: Number.isNaN(intParsed)
          ? 3600
          : Math.min(604800, Math.max(60, intParsed)),
        agent_orchestration_max_discover_per_day: parseOptionalPositiveInt(maxDiscoverDay),
        agent_orchestration_max_discover_per_week: parseOptionalPositiveInt(maxDiscoverWeek),
        agent_orchestration_max_worker_tasks_per_day: parseOptionalPositiveInt(maxWorkerDay),
        agent_orchestration_max_pr_review_cycles_per_day: parseOptionalPositiveInt(maxPrReviewDay),
      }
      return fetchJsonParsed(
        `/api/dashboard/repos/${encodeURIComponent(repoId)}`,
        RepoEnvelopeSchema,
        { method: 'PATCH', body: JSON.stringify(body) },
      )
    },
    onSuccess: () => {
      toast.success('Agent settings saved')
      void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
      void qc.invalidateQueries({ queryKey: ['agent-preflight', repoId] })
    },
    onError: (e: Error) => toast.error(e.message),
  })

  const recoverStale = useMutation({
    mutationFn: async () =>
      fetchJsonParsed(
        `/api/dashboard/repos/${encodeURIComponent(repoId)}/recover-stale`,
        RecoverStaleResponseSchema,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            older_than_minutes: parseOptionalPositiveInt(recoverMinutes) ?? 90,
          }),
        },
      ),
    onSuccess: (data) => {
      toast.success(`Recovered ${data.recovered_tasks} stale task(s)`)
      void qc.invalidateQueries({ queryKey: ['backlog-board', repoId] })
    },
    onError: (e: Error) => toast.error(e.message),
  })

  const runKind = async (
    kind: AgentKind,
    dryRun: boolean,
    skipDiscover?: boolean,
    prNumber?: number | null,
  ) => {
    await startJob({ kind, dryRun, skipDiscover, prNumber })
  }

  const busy = jobState.status === 'starting' || jobState.status === 'running'

  const effectiveIntervalSec = (() => {
    const p = Number.parseInt(intervalSec, 10)
    return Number.isNaN(p) ? 3600 : Math.min(604800, Math.max(60, p))
  })()
  const intervalHuman = formatIntervalHuman(effectiveIntervalSec)

  const nextAutonomousLabel =
    autonomous && selected.agent_last_cycle_at
      ? formatApproxNextRun(selected.agent_last_cycle_at, effectiveIntervalSec)
      : null

  const quotas = [
    {
      label: 'Discover / day',
      sublabel: 'today',
      value: selected.agent_quota_discover_day ?? 0,
      max: selected.agent_orchestration_max_discover_per_day ?? 999,
      colorClass:
        (selected.agent_quota_discover_day ?? 0) >=
        (selected.agent_orchestration_max_discover_per_day ?? 999)
          ? 'stroke-[#DC2626]'
          : 'stroke-[#4051BF]',
    },
    {
      label: 'Worker / day',
      sublabel: 'today',
      value: selected.agent_quota_worker_tasks_day ?? 0,
      max: selected.agent_orchestration_max_worker_tasks_per_day ?? 999,
      colorClass:
        (selected.agent_quota_worker_tasks_day ?? 0) >=
        (selected.agent_orchestration_max_worker_tasks_per_day ?? 999)
          ? 'stroke-[#DC2626]'
          : 'stroke-[#16A34A]',
    },
    {
      label: 'PR review / day',
      sublabel: 'today',
      value: selected.agent_quota_pr_review_day ?? 0,
      max: selected.agent_orchestration_max_pr_review_cycles_per_day ?? 999,
      colorClass:
        (selected.agent_quota_pr_review_day ?? 0) >=
        (selected.agent_orchestration_max_pr_review_cycles_per_day ?? 999)
          ? 'stroke-[#DC2626]'
          : 'stroke-[#CA8A04]',
    },
    {
      label: 'Discover / wk',
      sublabel: 'this week',
      value: selected.agent_quota_discover_week ?? 0,
      max: selected.agent_orchestration_max_discover_per_week ?? 999,
      colorClass: 'stroke-[#8A93B0]',
    },
  ]

  return (
    <div className="space-y-4">
      {/* ── How it works banner (hidden while job runs) ───────────────── */}
      {jobState.status === 'idle' && <HowItWorksBanner />}

      {/* ── Live job progress ─────────────────────────────────────────── */}
      {jobState.status !== 'idle' && (
        <Card>
          <CardHeader className="border-b border-[#E4E8F0] pb-3">
            <div className="flex items-center justify-between gap-3">
              <CardTitle className="flex items-center gap-2 text-sm">
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin text-[#4051BF] motion-reduce:animate-none" />
                ) : jobState.status === 'completed' ? (
                  <span className="flex h-4 w-4 items-center justify-center rounded-full bg-[#DCFCE7] text-[9px] font-bold text-[#16A34A]">
                    ✓
                  </span>
                ) : (
                  <span className="flex h-4 w-4 items-center justify-center rounded-full bg-[#FEE2E2] text-[9px] font-bold text-[#DC2626]">
                    ✕
                  </span>
                )}
                {busy
                  ? 'Agent running…'
                  : jobState.status === 'completed'
                    ? 'Job completed'
                    : 'Job failed'}
                {jobState.jobId && (
                  <span className="font-mono text-[10px] text-[#8A93B0]">
                    {jobState.jobId.slice(0, 8)}
                  </span>
                )}
              </CardTitle>
              {!busy && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-7 text-xs text-[#4B5772]"
                  onClick={resetJob}
                >
                  <RotateCcw className="mr-1 h-3 w-3" />
                  Clear
                </Button>
              )}
            </div>
          </CardHeader>
          <CardContent className="space-y-4 pt-4">
            <PipelineStepper steps={jobState.steps} />
            {jobState.logLines.length > 0 && (
              <div>
                <button
                  type="button"
                  className="mb-1 flex items-center gap-1 text-[11px] text-[#4B5772] hover:text-[#1A2332]"
                  onClick={() => setLogExpanded((v) => !v)}
                >
                  {logExpanded ? (
                    <ChevronUp className="h-3 w-3" />
                  ) : (
                    <ChevronDown className="h-3 w-3" />
                  )}
                  {logExpanded ? 'Hide' : 'Show'} log ({jobState.logLines.length} lines)
                </button>
                {logExpanded && (
                  <pre className="max-h-64 overflow-auto rounded-lg border border-[#E4E8F0] bg-[#F7F8FA] p-3 font-mono text-[11px] leading-relaxed text-[#1A2332]">
                    {jobState.logLines.join('\n')}
                  </pre>
                )}
              </div>
            )}
            {jobState.error && (
              <p className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs text-[#DC2626]">
                {jobState.error}
              </p>
            )}
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {/* ── Configuration card ──────────────────────────────────────── */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF0FB]">
                <Bot className="h-4 w-4 text-[#4051BF]" />
              </span>
              Configuration
            </CardTitle>

            {/* ── Preflight status bar ─────────────────────────────── */}
            <div className="mt-2 space-y-2">
              <PreflightBar preflight={preflight} onRecheck={() => void preflight.refetch()} />

              {/* Preflight errors */}
              {(preflight.data?.errors?.length ?? 0) > 0 && (
                <ul className="list-disc space-y-0.5 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2">
                  {preflight.data!.errors!.map((e) => (
                    <li key={e} className="text-xs text-[#991B1B]">
                      {e}
                    </li>
                  ))}
                </ul>
              )}

              {/* Preflight warnings */}
              {(preflight.data?.warnings?.length ?? 0) > 0 && (
                <ul className="list-disc space-y-0.5 rounded-lg border border-[#FDE68A] bg-[#FFFBEB] px-4 py-2">
                  {preflight.data!.warnings!.map((w) => (
                    <li key={w} className="text-xs text-[#854D0E]">
                      {w}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </CardHeader>

          <CardContent className="space-y-4 text-sm">
            {/* ── Essentials ─────────────────────────────────────────── */}
            <div className="space-y-4">
              {/* Policy report file */}
              <div className="space-y-1.5">
                <Label className="flex items-center text-[#1A2332]">
                  Policy report file
                  <OptionalChip />
                </Label>
                <Input
                  value={governanceOut}
                  onChange={(e) => setGovernanceOut(e.target.value)}
                  placeholder="e.g. docs/modernization-policy.md"
                  className="font-mono text-xs"
                />
                <p className="text-[11px] leading-relaxed text-[#4B5772]">
                  The Governance agent writes a Markdown report here — covering executive summary,
                  Dos &amp; Don&apos;ts, per-pattern guidance, and review gates for your team.
                </p>
                <p className="text-[11px] text-[#8A93B0]">
                  Leave blank to skip the governance step entirely.
                </p>
              </div>

              {/* Pattern guide files */}
              <div className="space-y-1.5">
                <Label className="flex items-center text-[#1A2332]">
                  Pattern guide files
                  <OptionalChip />
                </Label>
                <textarea
                  value={patternDocs}
                  onChange={(e) => setPatternDocs(e.target.value)}
                  rows={2}
                  className="w-full rounded-md border border-[#E4E8F0] bg-white px-3 py-2 font-mono text-xs text-[#1A2332] shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4051BF] focus-visible:ring-offset-1"
                  placeholder="One path per line, e.g. docs/patterns.md"
                />
                <p className="text-[11px] leading-relaxed text-[#4B5772]">
                  Paths to your Markdown pattern docs — the agent reads these as its modernization
                  rulebook. Create them on the{' '}
                  <span className="font-medium text-[#4051BF]">Patterns</span> tab first.
                </p>
              </div>

              {/* Auto-schedule row */}
              <div className="rounded-lg border border-[#E4E8F0] bg-[#FAFBFD] px-3 py-3">
                <div className="flex items-center gap-3">
                  <label className="flex cursor-pointer items-center gap-2.5">
                    <input
                      type="checkbox"
                      checked={autonomous}
                      onChange={(e) => setAutonomous(e.target.checked)}
                      className="h-4 w-4 rounded accent-[#4051BF]"
                    />
                    <span className="flex items-center gap-1.5 text-sm font-medium text-[#1A2332]">
                      Auto-schedule
                      {autonomous && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-[#EEF0FB] px-2 py-0.5 text-[10px] font-medium text-[#4051BF]">
                          <Zap className="h-2.5 w-2.5" />
                          Active
                        </span>
                      )}
                    </span>
                  </label>
                  <div className="ml-auto flex items-center gap-1.5">
                    <span className="text-xs text-[#4B5772]">every</span>
                    <Input
                      className="w-20 font-mono text-xs"
                      value={intervalSec}
                      onChange={(e) => setIntervalSec(e.target.value)}
                    />
                    <span className="text-xs text-[#4B5772]">s</span>
                    <span className="text-xs font-medium text-[#4051BF]">= {intervalHuman}</span>
                  </div>
                </div>
                <p className="mt-1.5 text-[11px] text-[#8A93B0]">
                  When enabled, the server runs discover + worker cycles automatically, staying
                  within your daily/weekly quotas.
                </p>
                {selected.agent_last_cycle_at && (
                  <p className="mt-1 text-[11px] text-[#8A93B0]">
                    Last cycle: {selected.agent_last_cycle_at}
                    {autonomous && nextAutonomousLabel && ` · next ~${nextAutonomousLabel}`}
                  </p>
                )}
                {selected.agent_last_failed_at && (
                  <p className="mt-0.5 text-[11px] text-[#D97706]">
                    Last failed: {selected.agent_last_failed_at} — retries wait ~15 min.
                  </p>
                )}
              </div>
            </div>

            {/* ── Collapsible: Discovery filters ─────────────────────── */}
            <CollapsibleSection
              icon={<Filter className="h-3.5 w-3.5" />}
              title="Discovery filters"
              hint="Scope discovery to a specific month, week, or task cap — all optional"
            >
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label className="text-xs text-[#1A2332]">Collection month</Label>
                  <Input
                    value={collectionMonth}
                    onChange={(e) => setCollectionMonth(e.target.value)}
                    className="font-mono text-xs"
                    placeholder="YYYY-MM e.g. 2026-05"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs text-[#1A2332]">Collection week</Label>
                  <Input
                    value={collectionWeek}
                    onChange={(e) => setCollectionWeek(e.target.value)}
                    className="font-mono text-xs"
                    placeholder="e.g. 2026-W20"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs text-[#1A2332]">Worker target week</Label>
                  <Input
                    value={workerWeek}
                    onChange={(e) => setWorkerWeek(e.target.value)}
                    className="font-mono text-xs"
                    placeholder="e.g. 2026-W20"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs text-[#1A2332]">Max new tasks per run</Label>
                  <Input
                    value={maxNew}
                    onChange={(e) => setMaxNew(e.target.value)}
                    className="font-mono text-xs"
                    placeholder="blank = unlimited"
                  />
                </div>
              </div>
            </CollapsibleSection>

            {/* ── Collapsible: Quota overrides ───────────────────────── */}
            <CollapsibleSection
              icon={<Settings2 className="h-3.5 w-3.5" />}
              title="Quota overrides"
              hint="Override daily/weekly run limits — leave blank to use profile defaults"
            >
              <div className="space-y-3">
                <p className="text-[11px] text-[#8A93B0]">
                  Counters reset at UTC midnight (daily) and Monday UTC (weekly). Leave blank to use
                  the limits defined in the profile.
                </p>
                <div className="grid gap-2 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label className="text-xs text-[#1A2332]">Discover runs / day</Label>
                    <Input
                      value={maxDiscoverDay}
                      onChange={(e) => setMaxDiscoverDay(e.target.value)}
                      className="font-mono text-xs"
                      placeholder="blank = profile"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs text-[#1A2332]">Discover runs / week</Label>
                    <Input
                      value={maxDiscoverWeek}
                      onChange={(e) => setMaxDiscoverWeek(e.target.value)}
                      className="font-mono text-xs"
                      placeholder="blank = profile"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs text-[#1A2332]">Worker tasks / day</Label>
                    <Input
                      value={maxWorkerDay}
                      onChange={(e) => setMaxWorkerDay(e.target.value)}
                      className="font-mono text-xs"
                      placeholder="blank = profile"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs text-[#1A2332]">PR review sweeps / day</Label>
                    <Input
                      value={maxPrReviewDay}
                      onChange={(e) => setMaxPrReviewDay(e.target.value)}
                      className="font-mono text-xs"
                      placeholder="blank = profile"
                    />
                  </div>
                </div>

                {/* Quota rings */}
                <div className="rounded-lg border border-[#E4E8F0] bg-[#F7F8FA] p-3">
                  <p className="mb-3 text-[11px] font-medium text-[#4B5772]">
                    Current usage — Day: {selected.agent_quota_day_utc ?? '—'} · Week:{' '}
                    {selected.agent_quota_week_iso ?? '—'}
                  </p>
                  <div className="flex flex-wrap justify-around gap-4">
                    {quotas.map((q) => (
                      <ProgressRing
                        key={q.label}
                        value={q.value}
                        max={q.max}
                        size={56}
                        strokeWidth={5}
                        label={q.label}
                        sublabel={q.sublabel}
                        colorClass={q.colorClass}
                      />
                    ))}
                  </div>
                </div>
              </div>
            </CollapsibleSection>

            {/* ── Save ───────────────────────────────────────────────── */}
            <div className="pt-1">
              <Button
                type="button"
                onClick={() => saveSettings.mutate()}
                disabled={saveSettings.isPending}
                className="bg-[#4051BF] hover:bg-[#3344A8]"
              >
                {saveSettings.isPending && (
                  <Loader2 className="mr-1 h-4 w-4 animate-spin motion-reduce:animate-none" />
                )}
                Save settings
              </Button>
              <p className="mt-1.5 text-[11px] text-[#8A93B0]">
                Save before starting a job — changes take effect immediately.
              </p>
            </div>
          </CardContent>
        </Card>

        {/* ── Run agent ─────────────────────────────────────────────────── */}
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF0FB]">
                <Play className="h-4 w-4 text-[#4051BF]" />
              </span>
              Run agent
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-5">
            {/* Tier 1 — full cycle */}
            <div>
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  disabled={busy}
                  onClick={() => void runKind('first_start', false)}
                  className="gap-1.5 bg-[#4051BF] hover:bg-[#3344A8]"
                >
                  <Play className="h-4 w-4" />
                  Start first cycle
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={() => void runKind('run_cycle', true)}
                  className="border-[#E4E8F0]"
                >
                  Dry run
                </Button>
              </div>
              <p className="mt-1.5 text-[11px] text-[#4B5772]">
                <strong>Start first cycle</strong> runs all 3 phases in sequence: Governance →
                Discover → Worker.
                <br />
                <strong>Dry run</strong> previews the full cycle — no files written, no PRs created.
              </p>
            </div>

            {/* Tier 2 — specific phases */}
            <div className="border-t border-[#E4E8F0] pt-4">
              <SectionLabel>Run a specific phase</SectionLabel>
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => void runKind('discover', false)}
                  className="border-[#E4E8F0] text-xs"
                  title="Scan the repo for modernization opportunities and add them to the backlog"
                >
                  Discover only
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => void runKind('worker', false, true)}
                  className="border-[#E4E8F0] text-xs"
                  title="Pick the next queued task from the backlog and refactor it"
                >
                  Worker only
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => void runKind('governance', false)}
                  className="border-[#E4E8F0] text-xs"
                  title="Generate or refresh the policy report file"
                >
                  Governance only
                </Button>
              </div>
              <p className="mt-1.5 text-[11px] text-[#8A93B0]">
                Hover each button to see what it does. Useful when you need to re-run a single phase
                without triggering the others.
              </p>
            </div>

            {/* Tier 3 — maintenance */}
            <div className="border-t border-[#E4E8F0] pt-4">
              <SectionLabel>Maintenance</SectionLabel>

              {/* PR review */}
              <div className="space-y-1.5">
                <p className="text-[11px] text-[#4B5772]">
                  Review open PRs created by the agent and post comments or close stale ones.
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <Input
                    className="w-24 font-mono text-xs"
                    placeholder="PR # (opt)"
                    value={prReviewNumber}
                    onChange={(e) => setPrReviewNumber(e.target.value)}
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    onClick={() => {
                      const n = Number.parseInt(prReviewNumber.trim(), 10)
                      void runKind('pr_review', false, false, Number.isNaN(n) ? null : n)
                    }}
                    className="border-[#E4E8F0] text-xs"
                  >
                    PR review sweep
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    onClick={() => void runKind('pr_review', true)}
                    className="border-[#E4E8F0] text-xs text-[#8A93B0]"
                  >
                    Preview PR review
                  </Button>
                </div>
              </div>

              {/* Recover stale */}
              <div className="mt-3 space-y-1.5">
                <p className="text-[11px] text-[#4B5772]">
                  Reset tasks stuck in{' '}
                  <code className="rounded bg-[#F0F2F7] px-1 py-0.5 font-mono text-[10px] text-[#4B5772]">
                    in_progress
                  </code>{' '}
                  back to{' '}
                  <code className="rounded bg-[#F0F2F7] px-1 py-0.5 font-mono text-[10px] text-[#4B5772]">
                    queued
                  </code>{' '}
                  after a crash or timeout.
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs text-[#4B5772]">Stale after</span>
                    <Input
                      className="w-16 font-mono text-xs"
                      value={recoverMinutes}
                      onChange={(e) => setRecoverMinutes(e.target.value)}
                    />
                    <span className="text-xs text-[#4B5772]">min</span>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={recoverStale.isPending || busy}
                    onClick={() => recoverStale.mutate()}
                    className="border-[#E4E8F0] text-xs text-[#4B5772] hover:bg-[#F7F8FA]"
                  >
                    {recoverStale.isPending && (
                      <Loader2 className="mr-1 h-3 w-3 animate-spin motion-reduce:animate-none" />
                    )}
                    Recover stale tasks
                  </Button>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

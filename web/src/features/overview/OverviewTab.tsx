import {
  Activity,
  CheckCircle2,
  Circle,
  ExternalLink,
  GitBranch,
  RefreshCw,
  Settings,
  Zap,
} from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'

import type { StoredRepo } from '@/features/repos/types'

type JourneyStep = {
  id: string
  label: string
  desc: string
  done: (repo: StoredRepo) => boolean
  action?: string
  actionTab?: string
}

const JOURNEY_STEPS: JourneyStep[] = [
  {
    id: 'register',
    label: 'Register repository',
    desc: 'Add your repo via GitHub URL or manual paths.',
    done: (r) => Boolean(r.repo_root),
  },
  {
    id: 'configure',
    label: 'Write modernization guidance',
    desc: 'Describe legacy patterns and targets in the Patterns tab.',
    done: (r) => Boolean(r.analysis_guidance?.trim()),
    action: 'Go to Patterns',
    actionTab: 'patterns',
  },
  {
    id: 'analyze',
    label: 'Run discovery',
    desc: 'Use the Agent tab → "Discover only" to scan the codebase and populate the backlog.',
    done: (r) => Boolean(r.backlog_path),
    action: 'Go to Agent',
    actionTab: 'agent',
  },
  {
    id: 'agent',
    label: 'Start agent cycle',
    desc: 'Preflight paths, start the first discover+worker cycle, optionally enable scheduling.',
    done: (r) => Boolean(r.agent_last_cycle_at),
    action: 'Go to Agent',
    actionTab: 'agent',
  },
]

function lastOutcomeBadge(repo: StoredRepo) {
  if (repo.agent_last_failed_at && !repo.agent_last_cycle_at) {
    return (
      <Badge className="border-[#FECACA] bg-[#FEF2F2] text-[#DC2626]">
        Last run failed
      </Badge>
    )
  }
  if (repo.agent_last_failed_at && repo.agent_last_cycle_at) {
    const lastFail = Date.parse(repo.agent_last_failed_at)
    const lastOk = Date.parse(repo.agent_last_cycle_at)
    if (lastFail > lastOk) {
      return (
        <Badge className="border-[#FECACA] bg-[#FEF2F2] text-[#DC2626]">
          Last run failed
        </Badge>
      )
    }
  }
  if (repo.agent_last_cycle_at) {
    return (
      <Badge className="border-[#BBF7D0] bg-[#DCFCE7] text-[#16A34A]">
        Last run OK
      </Badge>
    )
  }
  return (
    <Badge variant="outline" className="border-[#E2E5EF] text-[#9AA3BE]">
      Not yet run
    </Badge>
  )
}

function PathRow({ label, value }: { label: string; value: string | null | undefined }) {
  if (!value) return null
  return (
    <div>
      <span className="text-[11px] font-semibold uppercase tracking-wider text-[#9AA3BE]">
        {label}
      </span>
      <p className="mt-1 break-all rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] px-2 py-1.5 font-mono text-xs text-[#454E6E]">
        {value}
      </p>
    </div>
  )
}

export function OverviewTab({
  selected,
  onTabChange,
}: {
  selected: StoredRepo
  onTabChange?: (tab: string) => void
}) {
  const completedSteps = JOURNEY_STEPS.filter((s) => s.done(selected)).length
  const progressPct = Math.round((completedSteps / JOURNEY_STEPS.length) * 100)

  return (
    <div className="grid gap-4 md:grid-cols-2">
      {/* ── Repo Health Card ─────────────────────────────────────────────── */}
      <Card className="border-[#E2E5EF] bg-white shadow-sm">
        <CardHeader>
          <div className="flex items-start justify-between gap-3">
            <CardTitle className="flex items-center gap-2 text-base text-[#454E6E]">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF0FB]">
                <GitBranch className="h-4 w-4 text-[#4051BF]" />
              </span>
              Repository
            </CardTitle>
            {lastOutcomeBadge(selected)}
          </div>
          <CardDescription className="text-[#6B7490]">
            Paths used by agents on this workspace.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <PathRow label="Root" value={selected.repo_root} />
          <PathRow label="Profile" value={selected.profile_path} />
          <PathRow label="Backlog" value={selected.backlog_path} />
          <PathRow label="Runs log" value={selected.runs_log_path} />

          {selected.github_repository && (
            <div>
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#9AA3BE]">
                GitHub
              </span>
              <p className="mt-1 text-xs">
                <a
                  href={`https://github.com/${selected.github_repository}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 font-medium text-[#4051BF] hover:text-[#3344A8] hover:underline"
                >
                  {selected.github_repository}
                  <ExternalLink className="h-3 w-3 opacity-60" />
                </a>
              </p>
            </div>
          )}

          {/* Quick stats row */}
          <div className="flex flex-wrap gap-2 border-t border-[#F0F2F8] pt-3">
            {selected.agent_autonomous_enabled && (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#EEF0FB] px-2.5 py-1 text-[11px] font-medium text-[#4051BF]">
                <Zap className="h-3 w-3" />
                Autonomous
              </span>
            )}
            {selected.agent_last_cycle_at && (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#F0FDF4] px-2.5 py-1 text-[11px] text-[#16A34A]">
                <RefreshCw className="h-3 w-3" />
                {new Date(selected.agent_last_cycle_at).toLocaleDateString(undefined, {
                  month: 'short',
                  day: 'numeric',
                })}
              </span>
            )}
            {selected.governance_output_path && (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#F8F9FC] px-2.5 py-1 text-[11px] text-[#6B7490]">
                <Settings className="h-3 w-3" />
                Governance configured
              </span>
            )}
          </div>
        </CardContent>
      </Card>

      {/* ── Onboarding Journey ───────────────────────────────────────────── */}
      <Card className="border-[#E2E5EF] bg-white shadow-sm">
        <CardHeader>
          <div className="flex items-center justify-between gap-3">
            <CardTitle className="flex items-center gap-2 text-base text-[#454E6E]">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#DCFCE7]">
                <Activity className="h-4 w-4 text-[#16A34A]" />
              </span>
              Getting started
            </CardTitle>
            <div className="flex items-center gap-2">
              <div className="h-1.5 w-20 overflow-hidden rounded-full bg-[#E2E5EF]">
                <div
                  className="h-full rounded-full bg-[#4051BF] transition-all duration-500"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
              <span className="text-xs font-medium text-[#6B7490]">
                {completedSteps}/{JOURNEY_STEPS.length}
              </span>
            </div>
          </div>
          <CardDescription className="text-[#6B7490]">
            Complete each step to set up automated modernization for this repository.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-3">
            {JOURNEY_STEPS.map((step) => {
              const done = step.done(selected)
              return (
                <div
                  key={step.id}
                  className={cn(
                    'flex gap-3 rounded-lg border p-3 transition-colors',
                    done
                      ? 'border-[#BBF7D0] bg-[#F0FDF4]'
                      : 'border-[#E2E5EF] bg-[#FAFBFF]',
                  )}
                >
                  <div className="mt-0.5 shrink-0">
                    {done ? (
                      <CheckCircle2 className="h-4 w-4 text-[#16A34A]" />
                    ) : (
                      <Circle className="h-4 w-4 text-[#C8CDE0]" />
                    )}
                  </div>
                  <div className="flex-1 min-w-0">
                    <p
                      className={cn(
                        'text-sm font-medium',
                        done ? 'text-[#16A34A]' : 'text-[#454E6E]',
                      )}
                    >
                      {step.label}
                    </p>
                    <p className="mt-0.5 text-xs text-[#6B7490]">{step.desc}</p>
                    {!done && step.action && onTabChange && (
                      <Button
                        type="button"
                        variant="link"
                        size="sm"
                        className="mt-1 h-auto p-0 text-xs text-[#4051BF] hover:text-[#3344A8]"
                        onClick={() => onTabChange(step.actionTab ?? 'overview')}
                      >
                        {step.action} →
                      </Button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}

import { Activity, GitBranch } from 'lucide-react'

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

import type { StoredRepo } from '@/features/repos/types'

export function OverviewTab({ selected }: { selected: StoredRepo }) {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card className="border-[#E2E5EF] bg-white shadow-sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base text-[#454E6E]">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF0FB]">
              <GitBranch className="h-4 w-4 text-[#4051BF]" />
            </span>
            Repository
          </CardTitle>
          <CardDescription className="text-[#6B7490]">
            Paths used by agents on this workspace.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div>
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#9AA3BE]">Root</span>
            <p className="mt-1 break-all rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] px-2 py-1.5 font-mono text-xs text-[#454E6E]">
              {selected.repo_root}
            </p>
          </div>
          <div>
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#9AA3BE]">Profile</span>
            <p className="mt-1 break-all rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] px-2 py-1.5 font-mono text-xs text-[#454E6E]">
              {selected.profile_path}
            </p>
          </div>
          {selected.github_repository && (
            <div>
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#9AA3BE]">GitHub</span>
              <p className="mt-1 text-xs">
                <a
                  href={`https://github.com/${selected.github_repository}`}
                  target="_blank"
                  rel="noreferrer"
                  className="font-medium text-[#4051BF] hover:text-[#3344A8] hover:underline"
                >
                  {selected.github_repository}
                </a>
              </p>
            </div>
          )}
          {(selected.backlog_path || selected.runs_log_path) && (
            <div className="space-y-2 text-xs">
              {selected.backlog_path && (
                <div>
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[#9AA3BE]">Backlog</span>
                  <p className="mt-1 rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] px-2 py-1.5 font-mono text-[#454E6E]">
                    {selected.backlog_path}
                  </p>
                </div>
              )}
              {selected.runs_log_path && (
                <div>
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[#9AA3BE]">Runs log</span>
                  <p className="mt-1 rounded-lg border border-[#E2E5EF] bg-[#F8F9FC] px-2 py-1.5 font-mono text-[#454E6E]">
                    {selected.runs_log_path}
                  </p>
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>
      <Card className="border-[#E2E5EF] bg-white shadow-sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base text-[#454E6E]">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#DCFCE7]">
              <Activity className="h-4 w-4 text-[#16A34A]" />
            </span>
            Journey
          </CardTitle>
          <CardDescription className="text-[#6B7490]">
            1) Register repo → 2) Describe patterns and targets → 3) Run live analysis to stream discovery → 4) Open{' '}
            <strong className="text-[#454E6E]">Agent</strong> to save filters, start the first discover+worker cycle, and optionally
            enable autonomous scheduling.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-3">
            {[
              { num: '1', label: 'Register', desc: 'Add your repo via GitHub URL or manual paths.' },
              { num: '2', label: 'Configure', desc: 'Write modernization guidance — one free-form note describing legacy patterns and targets.' },
              { num: '3', label: 'Analyze', desc: 'Run live analysis to stream agent reasoning while discovery executes.' },
              {
                num: '4',
                label: 'Agent',
                desc: 'Preflight paths, set discover/worker filters, run the first cycle, then turn on background scheduling if you want hands-off runs.',
              },
            ].map((step) => (
              <div key={step.num} className="flex gap-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#EEF0FB] text-xs font-semibold text-[#4051BF]">
                  {step.num}
                </span>
                <div>
                  <p className="text-sm font-medium text-[#454E6E]">{step.label}</p>
                  <p className="text-xs text-[#6B7490]">{step.desc}</p>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}

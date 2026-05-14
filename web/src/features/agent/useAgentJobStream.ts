import { useCallback, useEffect, useRef, useState } from 'react'

import type { QueryClient } from '@tanstack/react-query'

import { fetchJsonParsed } from '@/api/client'
import { AgentJobStartResponseSchema, AgentJobStatusSchema } from '@/api/schemas'
import type { PipelineStep, StepStatus } from '@/components/ui/pipeline-stepper'

export type AgentKind = 'first_start' | 'run_cycle' | 'discover' | 'worker' | 'governance' | 'pr_review'

export type AgentJobState = {
  jobId: string | null
  status: 'idle' | 'starting' | 'running' | 'completed' | 'failed'
  steps: PipelineStep[]
  logLines: string[]
  summary: Record<string, unknown> | null
  error: string | null
}

type StreamPayload =
  | { type: 'thought'; agent?: string; message?: string }
  | { type: 'summary'; message?: string; data?: Record<string, unknown> }
  | { type: 'error'; message?: string }
  | { type: 'done' }

const PIPELINE_STEPS: { id: string; label: string; agents: string[] }[] = [
  { id: 'planner', label: 'Plan', agents: ['planner', 'plan'] },
  { id: 'analyst', label: 'Analyze', agents: ['analyst', 'analysis', 'analyze'] },
  { id: 'architect', label: 'Architect', agents: ['architect', 'architecture'] },
  { id: 'engineer', label: 'Engineer', agents: ['engineer', 'engineering', 'code'] },
  { id: 'pr', label: 'PR / Done', agents: ['pr', 'validate', 'finalize', 'notify'] },
]

function initialSteps(): PipelineStep[] {
  return PIPELINE_STEPS.map((s) => ({ id: s.id, label: s.label, status: 'pending' as StepStatus }))
}

function agentToStepId(agent: string | undefined): string | null {
  if (!agent) return null
  const a = agent.toLowerCase()
  for (const s of PIPELINE_STEPS) {
    if (s.agents.some((alias) => a.includes(alias))) return s.id
  }
  return null
}

function advanceSteps(steps: PipelineStep[], activeStepId: string | null): PipelineStep[] {
  if (!activeStepId) return steps
  let foundActive = false
  return steps.map((s) => {
    if (s.id === activeStepId) {
      foundActive = true
      return { ...s, status: 'running' as StepStatus }
    }
    if (!foundActive && s.status !== 'done') {
      return { ...s, status: 'done' as StepStatus }
    }
    if (foundActive && s.status === 'running') {
      return { ...s, status: 'pending' as StepStatus }
    }
    return s
  })
}

function finaliseSteps(steps: PipelineStep[], outcome: 'completed' | 'failed'): PipelineStep[] {
  if (outcome === 'completed') {
    return steps.map((s) =>
      s.status === 'running' || s.status === 'pending'
        ? { ...s, status: 'done' as StepStatus }
        : s,
    )
  }
  return steps.map((s) =>
    s.status === 'running' ? { ...s, status: 'error' as StepStatus } : s,
  )
}

export function useAgentJobStream(repoId: string, qc: QueryClient) {
  const [state, setState] = useState<AgentJobState>({
    jobId: null,
    status: 'idle',
    steps: initialSteps(),
    logLines: [],
    summary: null,
    error: null,
  })
  const esRef = useRef<EventSource | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const reset = useCallback(() => {
    esRef.current?.close()
    esRef.current = null
    abortRef.current?.abort()
    setState({ jobId: null, status: 'idle', steps: initialSteps(), logLines: [], summary: null, error: null })
  }, [])

  const startJob = useCallback(
    async (opts: {
      kind: AgentKind
      dryRun: boolean
      skipDiscover?: boolean
      prNumber?: number | null
    }) => {
      esRef.current?.close()
      esRef.current = null
      setState({ jobId: null, status: 'starting', steps: initialSteps(), logLines: [], summary: null, error: null })

      const body: Record<string, unknown> = {
        kind: opts.kind,
        dry_run: opts.dryRun,
        skip_discover: opts.skipDiscover ?? false,
        skip_governance: false,
      }
      if (opts.prNumber != null && opts.prNumber > 0) {
        body.pr_number = opts.prNumber
      }

      let jobId: string
      let streamUrl: string
      try {
        const res = await fetchJsonParsed(
          `/api/dashboard/repos/${encodeURIComponent(repoId)}/agent-jobs`,
          AgentJobStartResponseSchema,
          { method: 'POST', body: JSON.stringify(body) },
        )
        jobId = res.job_id
        streamUrl = res.stream_url
      } catch (e) {
        const msg = e instanceof Error ? e.message : 'Failed to start job'
        setState((prev) => ({ ...prev, status: 'failed', error: msg, logLines: [msg] }))
        return
      }

      setState((prev) => ({ ...prev, jobId, status: 'running', logLines: [`Job ${jobId} started`] }))

      const es = new EventSource(streamUrl)
      esRef.current = es

      es.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data) as StreamPayload
          if (data.type === 'thought') {
            const text = data.message ?? ''
            const agent = data.agent
            const stepId = agentToStepId(agent)
            setState((prev) => ({
              ...prev,
              steps: advanceSteps(prev.steps, stepId),
              logLines: prev.logLines.length < 500
                ? [...prev.logLines, agent ? `[${agent}] ${text}` : text]
                : prev.logLines,
            }))
          } else if (data.type === 'summary') {
            const summaryData = data.data ?? null
            setState((prev) => ({
              ...prev,
              summary: summaryData,
              logLines: [...prev.logLines, `Summary: ${data.message ?? JSON.stringify(summaryData)}`],
            }))
          } else if (data.type === 'error') {
            const msg = data.message ?? 'Unknown error'
            setState((prev) => ({ ...prev, logLines: [...prev.logLines, `ERROR: ${msg}`] }))
          }
          if (data.type === 'done') {
            es.close()
            esRef.current = null
            setState((prev) => ({
              ...prev,
              status: 'completed',
              steps: finaliseSteps(prev.steps, 'completed'),
            }))
            void qc.invalidateQueries({ queryKey: ['backlog-board', repoId] })
            void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
            void qc.invalidateQueries({ queryKey: ['agent-preflight', repoId] })
          }
        } catch {
          // ignore parse errors
        }
      }

      es.onerror = async () => {
        es.close()
        esRef.current = null
        // Fetch final status to determine if it completed or failed
        try {
          const st = await fetchJsonParsed(
            `/api/dashboard/repos/${encodeURIComponent(repoId)}/agent-jobs/${encodeURIComponent(jobId)}`,
            AgentJobStatusSchema,
          )
          const outcome = st.status === 'completed' ? 'completed' : 'failed'
          setState((prev) => ({
            ...prev,
            status: outcome,
            steps: finaliseSteps(prev.steps, outcome),
            summary: st.summary ?? null,
            error: st.error ?? null,
            logLines: [
              ...prev.logLines,
              ...(st.error ? [`Error: ${st.error}`] : []),
              `Job ${outcome}.`,
            ],
          }))
          if (outcome === 'completed') {
            void qc.invalidateQueries({ queryKey: ['backlog-board', repoId] })
            void qc.invalidateQueries({ queryKey: ['dashboard-repos'] })
          }
        } catch {
          setState((prev) => ({
            ...prev,
            status: 'failed',
            steps: finaliseSteps(prev.steps, 'failed'),
            error: 'SSE connection lost',
          }))
        }
      }
    },
    [repoId, qc],
  )

  useEffect(() => {
    return () => {
      esRef.current?.close()
    }
  }, [])

  return { state, startJob, reset }
}

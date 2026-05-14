import { useEffect, useRef, useState } from 'react'

import type { QueryClient } from '@tanstack/react-query'

import { fetchJsonParsed } from '@/api/client'
import {
  AnalyzeJobStartResponseSchema,
  DashboardReposResponseSchema,
  type StoredRepo,
} from '@/api/schemas'

export type StreamLine = { agent?: string; text: string; tone: string }

type StreamPayload =
  | { type: 'thought'; agent?: string; message?: string }
  | { type: 'summary'; message?: string; data?: Record<string, unknown> }
  | { type: 'error'; message?: string }
  | { type: 'done' }

export type AnalysisStreamStatus = 'idle' | 'starting' | 'streaming' | 'error' | 'done'

export function useAnalysisStream(args: {
  activeRepoId: string | null
  runKey: number
  streamDryRun: boolean
  qc: QueryClient
}): { lines: StreamLine[]; status: AnalysisStreamStatus; busy: boolean } {
  const { activeRepoId, runKey, streamDryRun, qc } = args
  const [lines, setLines] = useState<StreamLine[]>([])
  const [status, setStatus] = useState<AnalysisStreamStatus>('idle')
  const esRef = useRef<EventSource | null>(null)

  useEffect(() => {
    if (!activeRepoId || runKey === 0) {
      setStatus('idle')
      return
    }
    let cancelled = false
    const timer = window.setTimeout(() => {
      void (async () => {
        setLines([])
        setStatus('starting')
        const dry = streamDryRun ? 'true' : 'false'
        try {
          await qc.fetchQuery({
            queryKey: ['dashboard-repos'],
            queryFn: () =>
              fetchJsonParsed('/api/dashboard/repos', DashboardReposResponseSchema),
          })
          const rows = qc.getQueryData<{ repos: StoredRepo[] }>(['dashboard-repos'])?.repos
          if (!rows?.some((r) => r.id === activeRepoId)) {
            setLines([
              {
                agent: 'System',
                text:
                  'This repository id is not registered on the API (stale UI or different MODERNIZER_WEB_DATA). Refresh the list or add the repo again, then retry.',
                tone: 'error',
              },
            ])
            setStatus('error')
            return
          }
          let stream_url: string
          try {
            ;({ stream_url } = await fetchJsonParsed(
              `/api/dashboard/repos/${encodeURIComponent(activeRepoId)}/analyze-jobs?dry_run=${dry}`,
              AnalyzeJobStartResponseSchema,
              { method: 'POST' },
            ))
          } catch (e) {
            setLines([
              {
                agent: 'System',
                text: e instanceof Error ? e.message : 'Failed to start job',
                tone: 'error',
              },
            ])
            setStatus('error')
            return
          }
          if (cancelled || !stream_url) {
            setStatus('idle')
            return
          }
          setStatus('streaming')
          setLines((prev) => [
            ...prev,
            {
              agent: 'Orchestrator',
              text: 'Discovery job is running in the background; streaming events as they are produced.',
              tone: 'thought',
            },
          ])
          const es = new EventSource(stream_url)
          esRef.current = es
          es.onmessage = (ev) => {
            try {
              const data = JSON.parse(ev.data) as StreamPayload
              if (data.type === 'thought' || data.type === 'summary') {
                const text = data.message ?? JSON.stringify(data)
                const tone = data.type === 'summary' ? 'summary' : 'thought'
                const agent = data.type === 'thought' ? data.agent : undefined
                setLines((prev) => [...prev, { agent, text, tone }])
              } else if (data.type === 'error') {
                setLines((prev) => [
                  ...prev,
                  { agent: 'System', text: data.message ?? 'Error', tone: 'error' },
                ])
              }
              if (data.type === 'done') {
                void qc.invalidateQueries({ queryKey: ['backlog-board', activeRepoId] })
                void qc.invalidateQueries({ queryKey: ['backlog-task', activeRepoId] })
                es.close()
                esRef.current = null
                setStatus('done')
              }
            } catch {
              setStatus('error')
              es.close()
              esRef.current = null
            }
          }
          es.onerror = () => {
            setStatus((s) => (s === 'done' ? 'done' : 'error'))
            es.close()
            esRef.current = null
          }
        } catch (e) {
          setLines((prev) => [
            ...prev,
            {
              agent: 'System',
              text: e instanceof Error ? e.message : 'Failed to start analysis job',
              tone: 'error',
            },
          ])
          setStatus('error')
        }
      })()
    }, 0)

    return () => {
      cancelled = true
      window.clearTimeout(timer)
      esRef.current?.close()
      esRef.current = null
      setStatus('idle')
    }
  }, [activeRepoId, runKey, streamDryRun, qc])

  const busy = status === 'starting' || status === 'streaming'
  return { lines, status, busy }
}

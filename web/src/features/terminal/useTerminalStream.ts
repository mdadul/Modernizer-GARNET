import { useEffect, useRef, useState } from 'react'

export type TerminalLine = {
  id: number
  type: 'thought' | 'summary' | 'error' | 'done' | 'ping'
  agent?: string
  message: string
  jobId: string
  repoId: string
  kind: string
  ts: number
}

export type ActiveJob = {
  jobId: string
  repoId: string
  kind: string
  status: string
}

export type ConnectionState = 'connecting' | 'live' | 'error'

const MAX_LINES = 2000
let _lineId = 0

export function useTerminalStream(enabled: boolean) {
  const [lines, setLines] = useState<TerminalLine[]>([])
  const [activeJobs, setActiveJobs] = useState<ActiveJob[]>([])
  const [connectionState, setConnectionState] = useState<ConnectionState>('connecting')
  const esRef = useRef<EventSource | null>(null)

  useEffect(() => {
    if (!enabled) return

    setConnectionState('connecting')
    const es = new EventSource('/api/dashboard/jobs/stream')
    esRef.current = es

    es.onmessage = (evt) => {
      setConnectionState('live')
      try {
        const payload = JSON.parse(evt.data) as Record<string, unknown>
        const type = String(payload.type ?? 'thought') as TerminalLine['type']

        if (type === 'ping' || type === 'done') return

        const jobId = String(payload._job_id ?? '')
        const repoId = String(payload._repo_id ?? '')
        const kind = String(payload._kind ?? '')
        const status = String(payload._status ?? '')
        const agent = payload.agent ? String(payload.agent) : undefined
        const message = String(payload.message ?? '')

        const line: TerminalLine = {
          id: ++_lineId,
          type,
          agent,
          message,
          jobId,
          repoId,
          kind,
          ts: Date.now(),
        }

        setLines((prev) => {
          const next = [...prev, line]
          return next.length > MAX_LINES ? next.slice(next.length - MAX_LINES) : next
        })

        if (jobId) {
          setActiveJobs((prev) => {
            const existing = prev.find((j) => j.jobId === jobId)
            if (existing) {
              if (existing.status === status) return prev
              return prev.map((j) => (j.jobId === jobId ? { ...j, status } : j))
            }
            return [...prev, { jobId, repoId, kind, status }]
          })
        }
      } catch {
        // ignore malformed events
      }
    }

    es.onerror = () => {
      setConnectionState('error')
    }

    return () => {
      es.close()
      esRef.current = null
    }
  }, [enabled])

  const hasRunning = activeJobs.some((j) => j.status === 'running' || j.status === 'queued')

  const clearLines = () => setLines([])

  return { lines, activeJobs, hasRunning, connectionState, clearLines }
}

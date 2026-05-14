import { useCallback, useEffect, useRef, useState } from 'react'

import { fetchJsonParsed } from '@/api/client'
import { CloneJobStartResponseSchema, type StoredRepo } from '@/api/schemas'

export type ClonePhase =
  | 'idle'
  | 'connecting'
  | 'starting'
  | 'enumerating'
  | 'counting'
  | 'compressing'
  | 'receiving'
  | 'resolving'
  | 'retrying'
  | 'setup'
  | 'done'

export type CloneJobState = {
  status: 'idle' | 'starting' | 'cloning' | 'completed' | 'failed'
  phase: ClonePhase
  pct: number
  message: string
  error: string | null
  repo: StoredRepo | null
  setup: Record<string, unknown> | null
}

type CloneStreamEvent =
  | { type: 'progress'; phase: string; pct: number; message: string }
  | { type: 'repo_ready'; repo: StoredRepo; setup: Record<string, unknown>; pct: number }
  | { type: 'error'; message: string }
  | { type: 'done' }

type JobStatusResponse = {
  status: string
  repo: StoredRepo | null
  setup: Record<string, unknown> | null
  error: string | null
}

const IDLE_STATE: CloneJobState = {
  status: 'idle',
  phase: 'idle',
  pct: 0,
  message: '',
  error: null,
  repo: null,
  setup: null,
}

export function useCloneJobStream(onRepoReady: (repo: StoredRepo) => void) {
  const [state, setState] = useState<CloneJobState>(IDLE_STATE)
  const esRef = useRef<EventSource | null>(null)
  // Prevents onRepoReady from being called twice if both onmessage and the
  // onerror fallback poll resolve around the same time.
  const reportedRef = useRef(false)

  const reset = useCallback(() => {
    esRef.current?.close()
    esRef.current = null
    reportedRef.current = false
    setState(IDLE_STATE)
  }, [])

  const startClone = useCallback(
    async (opts: { githubUrl: string; displayName: string; gitRef: string }) => {
      esRef.current?.close()
      esRef.current = null
      reportedRef.current = false
      setState({ ...IDLE_STATE, status: 'starting', phase: 'connecting', pct: 1, message: 'Starting…' })

      let streamUrl = ''
      try {
        const res = await fetchJsonParsed(
          '/api/dashboard/clone-jobs',
          CloneJobStartResponseSchema,
          {
            method: 'POST',
            body: JSON.stringify({
              github_url: opts.githubUrl.trim(),
              display_name: opts.displayName.trim() || null,
              git_ref: opts.gitRef.trim() || null,
            }),
          },
        )
        streamUrl = res.stream_url
      } catch (e) {
        const msg = e instanceof Error ? e.message : 'Failed to start clone'
        setState((prev) => ({ ...prev, status: 'failed', error: msg }))
        return
      }

      setState((prev) => ({ ...prev, status: 'cloning' }))
      const es = new EventSource(streamUrl)
      esRef.current = es

      // Called from both onmessage(repo_ready) and the onerror fallback poll.
      const handleSuccess = (repo: StoredRepo, setup: Record<string, unknown> | null) => {
        if (reportedRef.current) return
        reportedRef.current = true
        setState((prev) => ({
          ...prev,
          status: 'completed',
          phase: 'done',
          pct: 100,
          message: 'Repository ready',
          repo,
          setup,
        }))
        onRepoReady(repo)
      }

      es.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data as string) as CloneStreamEvent
          if (data.type === 'progress') {
            setState((prev) => ({
              ...prev,
              phase: (data.phase as ClonePhase) ?? prev.phase,
              pct: data.pct ?? prev.pct,
              message: data.message ?? prev.message,
            }))
          } else if (data.type === 'repo_ready') {
            es.close()
            esRef.current = null
            handleSuccess(data.repo, data.setup)
          } else if (data.type === 'error') {
            setState((prev) => ({
              ...prev,
              status: 'failed',
              error: data.message ?? 'Clone failed',
            }))
          } else if (data.type === 'done') {
            es.close()
            esRef.current = null
            setState((prev) =>
              prev.status !== 'completed' && prev.status !== 'failed'
                ? { ...prev, status: 'failed', error: prev.error ?? 'Clone ended without result' }
                : prev,
            )
          }
        } catch {
          // ignore parse errors
        }
      }

      es.onerror = () => {
        // esRef.current is nulled in onmessage when we close intentionally.
        // If it still points to this es, the connection dropped unexpectedly —
        // but it also fires when the server closes the stream after the final
        // event (a natural close). Poll the REST endpoint to get the real
        // outcome before deciding this was an error.
        if (esRef.current !== es) return
        es.close()
        esRef.current = null

        const statusUrl = streamUrl.replace(/\/stream$/, '')
        fetch(statusUrl)
          .then((r) => (r.ok ? (r.json() as Promise<JobStatusResponse>) : null))
          .then((data) => {
            if (data?.status === 'completed' && data.repo) {
              handleSuccess(data.repo, data.setup ?? null)
            } else {
              setState((prev) =>
                prev.status === 'cloning' || prev.status === 'starting'
                  ? { ...prev, status: 'failed', error: 'Connection lost during clone' }
                  : prev,
              )
            }
          })
          .catch(() => {
            setState((prev) =>
              prev.status === 'cloning' || prev.status === 'starting'
                ? { ...prev, status: 'failed', error: 'Connection lost during clone' }
                : prev,
            )
          })
      }
    },
    [onRepoReady],
  )

  useEffect(() => {
    return () => {
      esRef.current?.close()
    }
  }, [])

  return { state, startClone, reset }
}

import {
  ArrowDownToLine,
  Columns3,
  Maximize2,
  Minimize2,
  PanelBottomOpen,
  Terminal,
  Trash2,
  X,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { Drawer, DrawerContent } from '@/components/ui/drawer'
import { cn } from '@/lib/utils'
import type { ActiveJob, ConnectionState, TerminalLine } from './useTerminalStream'

// ── Color maps ───────────────────────────────────────────────────────────────

const AGENT_COLORS: Record<string, string> = {
  Engineer: 'text-purple-400',
  Planner: 'text-orange-400',
  Analyst: 'text-teal-400',
  Architect: 'text-violet-400',
  Discovery: 'text-yellow-400',
  'Discovery (LLM)': 'text-yellow-300',
  Worker: 'text-blue-400',
  Orchestrator: 'text-cyan-400',
  PRReview: 'text-green-400',
  Governance: 'text-pink-400',
  Profile: 'text-sky-400',
  System: 'text-gray-500',
}

const KIND_LABEL: Record<string, string> = {
  worker: 'worker',
  run_cycle: 'run-cycle',
  discover: 'discover',
  pr_review: 'pr-review',
  governance: 'governance',
  analyze: 'analyze',
}

function agentColor(agent?: string): string {
  if (!agent) return 'text-gray-400'
  return AGENT_COLORS[agent] ?? 'text-gray-400'
}

function formatTime(ts: number): string {
  return new Date(ts).toTimeString().slice(0, 8)
}

// ── Sub-components ───────────────────────────────────────────────────────────

function DiffLine({ text }: { text: string }) {
  const trimmed = text.trimStart()
  if (trimmed.startsWith('+') && !trimmed.startsWith('+++'))
    return <span className="text-green-400">{text}</span>
  if (trimmed.startsWith('-') && !trimmed.startsWith('---'))
    return <span className="text-red-400">{text}</span>
  if (trimmed.startsWith('@@'))
    return <span className="text-cyan-500">{text}</span>
  return <span>{text}</span>
}

function LogLine({ line }: { line: TerminalLine }) {
  const lineColor =
    line.type === 'summary'
      ? 'text-green-400'
      : line.type === 'error'
        ? 'text-red-400'
        : line.type === 'done'
          ? 'text-gray-600'
          : 'text-gray-300'

  const messageLines = line.message.split('\n')
  const isDiff = messageLines.some(
    (l) => l.startsWith('+') || l.startsWith('-') || l.startsWith('@@'),
  )

  return (
    <div className="flex min-w-0 gap-2 leading-5">
      <span className="shrink-0 select-none text-gray-700">{formatTime(line.ts)}</span>
      {line.agent && (
        <span className={cn('shrink-0 font-semibold', agentColor(line.agent))}>
          [{line.agent}]
        </span>
      )}
      <span className={cn('min-w-0 break-words whitespace-pre-wrap', lineColor)}>
        {isDiff
          ? messageLines.map((l, i) => (
              <span key={i}>
                {i > 0 && '\n'}
                <DiffLine text={l} />
              </span>
            ))
          : line.message}
      </span>
    </div>
  )
}

function JobPill({ job }: { job: ActiveJob }) {
  const isActive = job.status === 'running' || job.status === 'queued'
  const label = KIND_LABEL[job.kind] ?? job.kind
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px]',
        isActive
          ? 'border-green-800 bg-green-950 text-green-300'
          : 'border-gray-800 bg-gray-900 text-gray-500',
      )}
    >
      {isActive && (
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-green-400" />
      )}
      <span className="max-w-[100px] truncate">{job.repoId}</span>
      <span className="text-gray-600">·</span>
      <span>{label}</span>
    </span>
  )
}

function ConnectionDot({ state }: { state: ConnectionState }) {
  if (state === 'live') {
    return (
      <span className="flex items-center gap-1 text-[10px] text-green-400">
        <span className="h-1.5 w-1.5 rounded-full bg-green-400" />
        Live
      </span>
    )
  }
  if (state === 'error') {
    return (
      <span className="flex items-center gap-1 text-[10px] text-red-400">
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-red-400" />
        Reconnecting…
      </span>
    )
  }
  return (
    <span className="flex items-center gap-1 text-[10px] text-gray-500">
      <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-gray-500" />
      Connecting…
    </span>
  )
}

// ── Size presets ─────────────────────────────────────────────────────────────

type SheetSize = 'compact' | 'default' | 'full'

const SIZE_CONFIG: Record<SheetSize, { height: string; label: string }> = {
  compact:  { height: '38vh',   label: 'Compact' },
  default:  { height: '58vh',   label: 'Half' },
  full:     { height: '100dvh', label: 'Full screen' },
}

// ── Main component ────────────────────────────────────────────────────────────

type Props = {
  open: boolean
  onClose: () => void
  lines: TerminalLine[]
  activeJobs: ActiveJob[]
  connectionState: ConnectionState
  onClear: () => void
}

export function TerminalSheet({
  open,
  onClose,
  lines,
  activeJobs,
  connectionState,
  onClear,
}: Props) {
  const bottomRef = useRef<HTMLDivElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const autoScrollRef = useRef(true)
  const [autoScroll, setAutoScroll] = useState(true)
  const [size, setSize] = useState<SheetSize>('default')

  const isFullScreen = size === 'full'

  // Detect manual scroll to pause auto-scroll
  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const onScroll = () => {
      const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40
      autoScrollRef.current = atBottom
      setAutoScroll(atBottom)
    }
    el.addEventListener('scroll', onScroll, { passive: true })
    return () => el.removeEventListener('scroll', onScroll)
  }, [])

  // Auto-scroll to bottom when new lines arrive
  useEffect(() => {
    if (autoScrollRef.current) {
      bottomRef.current?.scrollIntoView({ behavior: 'instant' })
    }
  }, [lines])

  // Resume auto-scroll when sheet opens
  useEffect(() => {
    if (open) {
      autoScrollRef.current = true
      setAutoScroll(true)
      setTimeout(() => {
        bottomRef.current?.scrollIntoView({ behavior: 'instant' })
      }, 50)
    }
  }, [open])

  // Keyboard shortcut: F = full-screen toggle, Escape = close when full-screen
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA') return
      if (e.key === 'f' || e.key === 'F') {
        setSize((s) => (s === 'full' ? 'default' : 'full'))
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  const handleScrollToBottom = () => {
    autoScrollRef.current = true
    setAutoScroll(true)
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }

  const recentJobs = activeJobs.slice(-5)

  return (
    <Drawer open={open} onOpenChange={(o) => !o && onClose()} shouldScaleBackground={false}>
      <DrawerContent
        className={cn(
          // Override the default max-h-[90vh] and h-auto from DrawerContent
          'transition-[height] duration-300 ease-in-out',
          isFullScreen ? 'mt-0 rounded-none' : 'mt-4',
        )}
        style={{ height: SIZE_CONFIG[size].height, maxHeight: SIZE_CONFIG[size].height }}
      >
        {/* ── Header ─────────────────────────────────────────────────────── */}
        <div className="flex shrink-0 items-center gap-2 border-b border-[#1e1e2e] px-3 py-2">
          {/* Left: icon + title + connection */}
          <Terminal className="h-4 w-4 shrink-0 text-cyan-400" aria-hidden />
          <span className="text-sm font-semibold text-gray-200">Live Logs</span>
          <ConnectionDot state={connectionState} />

          {/* Center: active jobs (scrolls if overflow) */}
          <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {recentJobs.map((j) => (
              <JobPill key={j.jobId} job={j} />
            ))}
            {activeJobs.length === 0 && (
              <span className="whitespace-nowrap text-xs text-gray-700">No active agents</span>
            )}
          </div>

          {/* Right: controls */}
          <div className="ml-auto flex shrink-0 items-center gap-0.5">
            {/* Line count */}
            {lines.length > 0 && (
              <span className="mr-1.5 rounded border border-[#2a2a40] px-1.5 py-0.5 font-mono text-[10px] text-gray-600">
                {lines.length} lines
              </span>
            )}

            {/* Size presets */}
            <div
              className="mr-1 flex items-center rounded border border-[#2a2a40]"
              role="group"
              aria-label="Terminal height"
            >
              {(
                [
                  { s: 'compact' as SheetSize, icon: Columns3, label: 'Compact (38vh)' },
                  { s: 'default' as SheetSize, icon: PanelBottomOpen, label: 'Half (58vh)' },
                  { s: 'full' as SheetSize, icon: Maximize2, label: 'Full screen' },
                ] as const
              ).map(({ s, icon: Icon, label }) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setSize(s)}
                  title={label}
                  aria-label={label}
                  aria-pressed={size === s}
                  className={cn(
                    'flex h-6 w-6 items-center justify-center transition-colors first:rounded-l last:rounded-r',
                    size === s
                      ? 'bg-[#4051BF] text-white'
                      : 'text-gray-600 hover:bg-[#1e1e2e] hover:text-gray-300',
                  )}
                >
                  <Icon className="h-3 w-3" />
                </button>
              ))}
            </div>

            {/* Maximize/minimize shortcut */}
            <button
              type="button"
              onClick={() => setSize((s) => (s === 'full' ? 'default' : 'full'))}
              title={isFullScreen ? 'Exit full screen (F)' : 'Full screen (F)'}
              aria-label={isFullScreen ? 'Exit full screen' : 'Expand to full screen'}
              className="flex h-6 w-6 items-center justify-center rounded text-gray-600 transition-colors hover:bg-[#1e1e2e] hover:text-gray-300"
            >
              {isFullScreen ? (
                <Minimize2 className="h-3.5 w-3.5" />
              ) : (
                <Maximize2 className="h-3.5 w-3.5" />
              )}
            </button>

            {/* Scroll to bottom (shows when auto-scroll is off) */}
            {!autoScroll && lines.length > 0 && (
              <button
                type="button"
                onClick={handleScrollToBottom}
                title="Scroll to bottom &amp; resume auto-scroll"
                aria-label="Scroll to bottom"
                className="flex h-6 w-6 items-center justify-center rounded bg-[#4051BF]/20 text-[#93C5FD] transition-colors hover:bg-[#4051BF]/30"
              >
                <ArrowDownToLine className="h-3.5 w-3.5" />
              </button>
            )}

            {/* Clear logs */}
            <button
              type="button"
              onClick={onClear}
              disabled={lines.length === 0}
              title="Clear logs"
              aria-label="Clear logs"
              className="flex h-6 w-6 items-center justify-center rounded text-gray-600 transition-colors hover:bg-[#1e1e2e] hover:text-red-400 disabled:pointer-events-none disabled:opacity-30"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>

            {/* Close */}
            <button
              type="button"
              onClick={onClose}
              aria-label="Close terminal"
              className="flex h-6 w-6 items-center justify-center rounded text-gray-600 transition-colors hover:bg-[#1e1e2e] hover:text-gray-200"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* ── Auto-scroll paused banner ───────────────────────────────────── */}
        {!autoScroll && lines.length > 0 && (
          <div
            className="flex shrink-0 items-center justify-between gap-2 border-b border-[#1e1e2e] bg-[#1a1a2e] px-3 py-1.5"
          >
            <span className="text-[11px] text-gray-500">Auto-scroll paused</span>
            <button
              type="button"
              onClick={handleScrollToBottom}
              className="text-[11px] font-medium text-[#93C5FD] transition-colors hover:text-white"
            >
              Resume ↓
            </button>
          </div>
        )}

        {/* ── Terminal body ───────────────────────────────────────────────── */}
        <div
          ref={containerRef}
          className="min-h-0 flex-1 overflow-y-auto bg-[#0d0d0d] px-4 py-3 font-mono text-xs"
        >
          {lines.length === 0 ? (
            <div className="flex h-full min-h-[6rem] flex-col items-center justify-center gap-2 select-none">
              <Terminal className="h-6 w-6 text-gray-800" aria-hidden />
              <p className="text-gray-700">No active agents running…</p>
            </div>
          ) : (
            <div className="flex flex-col gap-0.5">
              {lines.map((line) => (
                <LogLine key={line.id} line={line} />
              ))}
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        {/* ── Footer: keyboard hint ───────────────────────────────────────── */}
        {isFullScreen && (
          <div className="flex shrink-0 items-center justify-between border-t border-[#1e1e2e] bg-[#0a0a14] px-4 py-1.5">
            <span className="text-[10px] text-gray-700">
              Press <kbd className="rounded border border-[#2a2a40] px-1 font-mono text-gray-600">F</kbd> to exit full screen
            </span>
            <span className="text-[10px] text-gray-700">{lines.length} lines</span>
          </div>
        )}
      </DrawerContent>
    </Drawer>
  )
}

/**
 * Interactive ROI slide — fetches live backlog data from the running server.
 * Shows real task counts, pattern breakdown, PR links, and a time-saved calculator.
 */
import { useEffect, useRef, useState } from 'react'

// ── Types ─────────────────────────────────────────────────────────────────────

interface BoardTask {
  task_id: string
  status: string
  kanban_column: string
  pattern_id: string
  priority: number
  findings_count: number
  pr_url: string | null
  headline: string
}

interface BoardData {
  tasks: BoardTask[]
  updated_at: string
}

interface RepoEntry {
  id: string
  github_repository: string
}

// ── Data fetching ─────────────────────────────────────────────────────────────

async function fetchFirstRepoId(): Promise<string | null> {
  const res = await fetch('/api/dashboard/repos')
  if (!res.ok) return null
  const data = await res.json()
  const repos: RepoEntry[] = data.repos ?? []
  return repos[0]?.id ?? null
}

async function fetchBoard(repoId: string): Promise<BoardData | null> {
  const res = await fetch(`/api/dashboard/repos/${repoId}/backlog-board`)
  if (!res.ok) return null
  return res.json()
}

// ── Sub-components ────────────────────────────────────────────────────────────

function LiveBadge() {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-widest"
      style={{ backgroundColor: 'var(--pitch-success-lighter)', color: 'var(--pitch-success-dark)' }}>
      <span className="block h-1.5 w-1.5 animate-pulse rounded-full" style={{ backgroundColor: 'var(--pitch-success-main)' }} />
      Live data
    </span>
  )
}

function StatCard({
  value, label, sub, color, bg,
}: { value: string; label: string; sub?: string; color: string; bg: string }) {
  return (
    <div className="flex flex-col items-center gap-1 rounded-xl p-4 text-center" style={{ backgroundColor: bg }}>
      <p className="text-3xl font-black leading-none" style={{ color }}>{value}</p>
      <p className="mt-1 text-[10px] font-bold uppercase tracking-widest opacity-80" style={{ color }}>{label}</p>
      {sub && <p className="text-[10px] opacity-60" style={{ color }}>{sub}</p>}
    </div>
  )
}

const PATTERN_LABELS: Record<string, string> = {
  bare_except: 'Bare except:',
  broad_except: 'Broad except',
  untyped_any: 'Untyped Any',
  type_ignore: 'type: ignore',
  noqa_suppression: 'noqa suppressions',
}

function patternLabel(id: string) {
  if (PATTERN_LABELS[id]) return PATTERN_LABELS[id]
  if (id.startsWith('intent:')) return 'AI-discovered'
  return id
}

// Minutes an engineer spends manually fixing one task
const MANUAL_MIN_DEFAULT = 150 // 2.5 h midpoint
const REVIEW_MIN = 25 // review-only with the tool

function Bar({ pct, color }: { pct: number; color: string }) {
  return (
    <div className="h-2 w-full overflow-hidden rounded-full" style={{ backgroundColor: 'var(--pitch-grey-200)' }}>
      <div
        className="h-full rounded-full transition-all duration-700"
        style={{ width: `${Math.max(pct, 2)}%`, backgroundColor: color }}
      />
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────────

export function RoiSlide() {
  const [board, setBoard] = useState<BoardData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [manualMin, setManualMin] = useState(MANUAL_MIN_DEFAULT)
  const fetchedRef = useRef(false)

  useEffect(() => {
    if (fetchedRef.current) return
    fetchedRef.current = true
    ;(async () => {
      try {
        const repoId = await fetchFirstRepoId()
        if (!repoId) { setError(true); setLoading(false); return }
        const data = await fetchBoard(repoId)
        if (!data) { setError(true); setLoading(false); return }
        setBoard(data)
      } catch {
        setError(true)
      } finally {
        setLoading(false)
      }
    })()
  }, [])

  // ── Derived stats ──────────────────────────────────────────────────────────
  const tasks = board?.tasks ?? []
  const total = tasks.length
  const queued = tasks.filter((t) => t.status === 'queued').length
  const prsOpen = tasks.filter((t) => t.pr_url).length
  const prLinks = tasks.filter((t) => t.pr_url).map((t) => t.pr_url as string)

  // Pattern breakdown sorted by count
  const patternMap: Record<string, number> = {}
  for (const t of tasks) {
    const key = t.pattern_id ?? 'unknown'
    patternMap[key] = (patternMap[key] ?? 0) + 1
  }
  const patterns = Object.entries(patternMap)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6)
  const maxPatternCount = patterns[0]?.[1] ?? 1

  // Time calculator
  const savedPerTask = manualMin - REVIEW_MIN
  const totalSavedMin = savedPerTask * total
  const totalSavedH = Math.round(totalSavedMin / 60)
  const pctSaved = Math.round((savedPerTask / manualMin) * 100)

  // ── Render ─────────────────────────────────────────────────────────────────
  return (
    <div className="pitch-slide-inner flex max-w-4xl flex-col gap-5">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-3xl font-bold sm:text-4xl" style={{ color: 'var(--pitch-primary-darker)' }}>
          ROI — real numbers
        </h2>
        {!loading && !error && <LiveBadge />}
      </div>

      {loading && (
        <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--pitch-text-secondary)' }}>
          <span className="block h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />
          Loading live backlog…
        </div>
      )}

      {error && (
        <div className="rounded-xl p-4 text-sm" style={{ backgroundColor: 'var(--pitch-warning-lighter)', color: 'var(--pitch-warning-darker)' }}>
          Could not reach the server — start <code className="rounded bg-white px-1">modernize-web</code> to see live data.
        </div>
      )}

      {!loading && !error && board && (
        <>
          {/* ── Top stat cards ── */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <StatCard value={String(total)} label="Tasks discovered" sub="this repo"
              color="var(--pitch-primary-darker)" bg="var(--pitch-primary-lighter)" />
            <StatCard value={String(queued)} label="Queued & ready"
              color="var(--pitch-info-darker)" bg="var(--pitch-info-lighter)" />
            <StatCard value={String(prsOpen)} label="PRs opened" sub="human review"
              color="var(--pitch-success-darker)" bg="var(--pitch-success-lighter)" />
            <StatCard value="0" label="Auto-merges" sub="always human-gated"
              color="var(--pitch-secondary-darker)" bg="var(--pitch-secondary-lighter)" />
          </div>

          {/* ── PR links ── */}
          {prLinks.length > 0 && (
            <div className="pitch-surface-card flex flex-wrap items-center gap-3 px-4 py-3">
              <span className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--pitch-success-dark)' }}>
                Open PRs
              </span>
              {prLinks.map((url) => (
                <a key={url} href={url} target="_blank" rel="noreferrer"
                  className="rounded-lg px-3 py-1 text-xs font-semibold transition-opacity hover:opacity-75"
                  style={{ backgroundColor: 'var(--pitch-success-lighter)', color: 'var(--pitch-success-darker)' }}
                >
                  {url.replace('https://github.com/', 'github.com/')}  ↗
                </a>
              ))}
            </div>
          )}

          <div className="grid gap-4 md:grid-cols-2">
            {/* ── Pattern breakdown ── */}
            <div className="pitch-surface-card flex flex-col gap-3 p-4">
              <p className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--pitch-text-secondary)' }}>
                Pattern breakdown
              </p>
              <div className="flex flex-col gap-2.5">
                {patterns.map(([pid, count]) => (
                  <div key={pid} className="flex flex-col gap-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium" style={{ color: 'var(--pitch-text-primary)' }}>
                        {patternLabel(pid)}
                      </span>
                      <span className="tabular-nums" style={{ color: 'var(--pitch-text-secondary)' }}>
                        {count} task{count !== 1 ? 's' : ''}
                      </span>
                    </div>
                    <Bar pct={(count / maxPatternCount) * 100} color="var(--pitch-primary-main)" />
                  </div>
                ))}
              </div>
            </div>

            {/* ── Interactive time calculator ── */}
            <div className="pitch-surface-card flex flex-col gap-4 p-4">
              <p className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--pitch-text-secondary)' }}>
                Time-saved calculator
              </p>

              <div className="flex flex-col gap-1">
                <div className="flex items-center justify-between text-xs">
                  <span style={{ color: 'var(--pitch-text-primary)' }}>
                    Manual fix time per task
                  </span>
                  <span className="font-bold tabular-nums" style={{ color: 'var(--pitch-primary-main)' }}>
                    {manualMin >= 60
                      ? `${Math.floor(manualMin / 60)}h ${manualMin % 60 > 0 ? `${manualMin % 60}m` : ''}`
                      : `${manualMin}m`}
                  </span>
                </div>
                <input
                  type="range"
                  min={45}
                  max={480}
                  step={15}
                  value={manualMin}
                  onChange={(e) => setManualMin(Number(e.target.value))}
                  className="w-full accent-(--pitch-primary-main) cursor-pointer"
                  aria-label="Manual minutes per task"
                />
                <div className="flex justify-between text-[10px]" style={{ color: 'var(--pitch-icon)' }}>
                  <span>45 min</span><span>8 h</span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div className="flex flex-col items-center gap-0.5 rounded-xl py-3 text-center"
                  style={{ backgroundColor: 'var(--pitch-success-lighter)' }}>
                  <span className="text-2xl font-black" style={{ color: 'var(--pitch-success-darker)' }}>
                    {pctSaved}%
                  </span>
                  <span className="text-[10px] font-semibold uppercase tracking-wider opacity-80"
                    style={{ color: 'var(--pitch-success-darker)' }}>
                    time saved/task
                  </span>
                </div>
                <div className="flex flex-col items-center gap-0.5 rounded-xl py-3 text-center"
                  style={{ backgroundColor: 'var(--pitch-info-lighter)' }}>
                  <span className="text-2xl font-black" style={{ color: 'var(--pitch-info-darker)' }}>
                    ~{totalSavedH}h
                  </span>
                  <span className="text-[10px] font-semibold uppercase tracking-wider opacity-80"
                    style={{ color: 'var(--pitch-info-darker)' }}>
                    reclaimed on {total} tasks
                  </span>
                </div>
              </div>

              <div className="flex flex-col gap-1.5 text-xs" style={{ color: 'var(--pitch-text-secondary)' }}>
                <div className="flex items-center gap-2">
                  <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: 'var(--pitch-error-main)' }} />
                  Manual: {manualMin}m context-switch + understand + write + PR
                </div>
                <div className="flex items-center gap-2">
                  <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: 'var(--pitch-success-main)' }} />
                  With tool: {REVIEW_MIN}m review a ready PR
                </div>
              </div>
            </div>
          </div>

          <p className="text-xs" style={{ color: 'var(--pitch-icon)' }}>
            Data from <code className="rounded bg-white px-1">backlog.json</code> · updated {new Date(board.updated_at).toLocaleString()}
          </p>
        </>
      )}
    </div>
  )
}

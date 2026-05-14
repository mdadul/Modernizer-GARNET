import { ChevronDown, ChevronUp, FileSearch, Loader2, Play, Save } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ScrollArea } from '@/components/ui/scroll-area'
import { cn } from '@/lib/utils'

import type { StreamLine } from '@/features/analysis/useAnalysisStream'

function FindingCard({ line }: { line: StreamLine }) {
  const [expanded, setExpanded] = useState(false)
  const isLong = line.text.length > 140

  return (
    <div
      className={cn(
        'rounded-lg border px-3 py-2',
        line.tone === 'error'
          ? 'border-[#FCA5A5] bg-[#FEE2E2] text-[#DC2626]'
          : line.tone === 'summary'
            ? 'border-[#86EFAC] bg-[#DCFCE7] text-[#16A34A]'
            : 'border-[#E2E5EF] bg-white text-[#454E6E]',
      )}
    >
      {line.agent && (
        <div className="mb-1 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-[#4051BF]">
          {line.tone === 'summary' ? (
            <FileSearch className="h-3 w-3" />
          ) : null}
          {line.agent}
        </div>
      )}
      <pre
        className={cn(
          'whitespace-pre-wrap font-sans text-[13px] leading-relaxed',
          !expanded && isLong && 'line-clamp-4',
        )}
      >
        {line.text}
      </pre>
      {isLong && (
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="mt-1 flex items-center gap-1 text-[11px] text-[#9AA3BE] hover:text-[#454E6E]"
        >
          {expanded ? (
            <>
              <ChevronUp className="h-3 w-3" /> Show less
            </>
          ) : (
            <>
              <ChevronDown className="h-3 w-3" /> Show more
            </>
          )}
        </button>
      )}
    </div>
  )
}

export function AnalysisTab({
  streamDryRun,
  onStreamDryRunChange,
  onRun,
  streamBusy,
  streamLines,
}: {
  streamDryRun: boolean
  onStreamDryRunChange: (v: boolean) => void
  onRun: () => void
  streamBusy: boolean
  streamLines: StreamLine[]
}) {
  const summaryLines = streamLines.filter((l) => l.tone === 'summary')
  const errorLines = streamLines.filter((l) => l.tone === 'error')
  const thoughtLines = streamLines.filter((l) => l.tone !== 'summary' && l.tone !== 'error')

  return (
    <Card className="border-[#E2E5EF] bg-white shadow-sm">
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4 border-b border-[#E2E5EF] bg-[#F8F9FC]">
        <div>
          <CardTitle className="text-base text-[#454E6E]">Live analysis</CardTitle>
          <CardDescription className="text-[#6B7490]">
            Discovery runs in a <strong className="text-[#454E6E]">background thread</strong>.
            Use <strong>Dry run</strong> to preview findings without saving them, then{' '}
            <strong>Run &amp; save</strong> to merge them into the backlog.
          </CardDescription>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex cursor-pointer items-center gap-2 text-sm text-[#6B7490]">
            <input
              type="checkbox"
              checked={streamDryRun}
              onChange={(e) => onStreamDryRunChange(e.target.checked)}
              className="h-4 w-4 rounded border-[#C8CDE0] accent-[#4051BF]"
            />
            Dry run (skip LLM refine)
          </label>
          <Button
            size="sm"
            className="gap-2 bg-[#4051BF] text-white hover:bg-[#3344A8]"
            onClick={onRun}
            disabled={streamBusy}
          >
            {streamBusy ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />
                Running…
              </>
            ) : (
              <>
                <Play className="h-4 w-4" />
                {streamDryRun ? 'Dry run analysis' : 'Run & save findings'}
              </>
            )}
          </Button>
          {streamDryRun && !streamBusy && streamLines.length > 0 && (
            <Button
              size="sm"
              variant="outline"
              className="gap-2 border-[#4051BF] text-[#4051BF] hover:bg-[#EEF0FB]"
              onClick={() => {
                onStreamDryRunChange(false)
                onRun()
              }}
              disabled={streamBusy}
            >
              <Save className="h-4 w-4" />
              Accept &amp; save findings
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4 pt-5">
        {/* Summary banner */}
        {summaryLines.length > 0 && (
          <div className="space-y-2">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#16A34A]">
              Summary
            </p>
            {summaryLines.map((line, i) => (
              <FindingCard key={`sum-${i}`} line={line} />
            ))}
          </div>
        )}

        {/* Error banner */}
        {errorLines.length > 0 && (
          <div className="space-y-2">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#DC2626]">
              Errors
            </p>
            {errorLines.map((line, i) => (
              <FindingCard key={`err-${i}`} line={line} />
            ))}
          </div>
        )}

        {/* Thought stream */}
        <ScrollArea className="h-80 rounded-xl border border-[#E2E5EF] bg-[#F8F9FC] p-4">
          <div
            className="space-y-2.5 pr-4 font-mono text-xs"
            aria-live="polite"
            aria-relevant="additions"
          >
            {!thoughtLines.length && !streamBusy && (
              <p className="text-[#9AA3BE]">
                Press &quot;Dry run analysis&quot; to stream discovery events without saving.
                Then use &quot;Accept &amp; save findings&quot; to merge results into the backlog.
              </p>
            )}
            {thoughtLines.map((line, i) => (
              <FindingCard key={`th-${i}-${line.text.slice(0, 16)}`} line={line} />
            ))}
          </div>
        </ScrollArea>

        {streamLines.length > 0 && (
          <p className="text-right text-[11px] text-[#9AA3BE]">
            {streamLines.length} event{streamLines.length !== 1 ? 's' : ''} streamed
            {summaryLines.length > 0
              ? ` · ${summaryLines.length} summar${summaryLines.length !== 1 ? 'ies' : 'y'}`
              : ''}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

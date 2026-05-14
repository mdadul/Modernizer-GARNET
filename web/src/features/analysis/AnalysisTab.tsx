import { Loader2, Play } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ScrollArea } from '@/components/ui/scroll-area'
import { cn } from '@/lib/utils'

import type { StreamLine } from '@/features/analysis/useAnalysisStream'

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
  return (
    <Card className="border-[#E2E5EF] bg-white shadow-sm">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-4 border-b border-[#E2E5EF] bg-[#F8F9FC]">
        <div>
          <CardTitle className="text-base text-[#454E6E]">Asynchronous discovery</CardTitle>
          <CardDescription className="text-[#6B7490]">
            Discovery runs in a <strong className="text-[#454E6E]">background thread</strong>; this panel
            opens an SSE stream to the job so you can disconnect and reconnect (same job id) if needed.
            Use <span className="font-mono text-[#4051BF]">GET …/analyze-jobs/…</span> for JSON status.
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
            Dry run (skip LLM refine / safer)
          </label>
          <Button
            size="sm"
            className="gap-2 bg-[#4051BF] text-white hover:bg-[#3344A8]"
            onClick={onRun}
            disabled={streamBusy}
          >
            {streamBusy ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> Running…
              </>
            ) : (
              <>
                <Play className="h-4 w-4" />
                Run analysis stream
              </>
            )}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="pt-5">
        <ScrollArea className="h-96 rounded-xl border border-[#E2E5EF] bg-[#F8F9FC] p-4">
          <div
            className="space-y-3 pr-4 font-mono text-xs"
            aria-live="polite"
            aria-relevant="additions"
          >
            {!streamLines.length && !streamBusy && (
              <p className="text-[#9AA3BE]">
                Press "Run analysis stream" to queue background discovery and watch orchestration,
                profile load, and discovery phases.
              </p>
            )}
            {streamLines.map((line, i) => (
              <div
                key={`${i}-${line.text.slice(0, 24)}`}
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
                  <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-[#4051BF]">
                    {line.agent}
                  </div>
                )}
                <pre className="whitespace-pre-wrap font-sans text-[13px] leading-relaxed">
                  {line.text}
                </pre>
              </div>
            ))}
          </div>
        </ScrollArea>
      </CardContent>
    </Card>
  )
}

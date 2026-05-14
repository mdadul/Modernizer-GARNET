import { Eye, EyeOff, Loader2 } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { cn } from '@/lib/utils'

import type { PatternIntent, StoredRepo } from '@/features/repos/types'

const ANALYSIS_GUIDANCE_PLACEHOLDER = `Write freely — one long note is fine. Structure is optional.

Legacy patterns / risks
- e.g. String-concatenated SQL, blocking calls in hot paths, shared mutable singletons
- e.g. Framework-specific smells: mysql_* in PHP, bare except: in Python, eval( in JS

Modernization targets
- e.g. Prepared statements + repository layer; async I/O with deadlines; DI instead of globals
- e.g. Target runtime or stack: "Java 21 + Spring Boot 3", ".NET 8 minimal APIs", "Rails 7.1 + Solid Queue"

Constraints & context (optional)
- Modules or packages in scope, deadlines, things agents must not change this quarter.
`

function migrateLegacyIntentsToText(intents: PatternIntent[]): string {
  if (!intents?.length) return ''
  const blocks = intents
    .map((p) => {
      const a = p.legacy_label.trim()
      const b = p.modern_approach.trim()
      const c = p.notes.trim()
      const parts: string[] = []
      if (a || b) {
        parts.push(
          [a ? `Legacy / patterns: ${a}` : '', b ? `Modern targets: ${b}` : '']
            .filter(Boolean)
            .join('\n'),
        )
      }
      if (c) parts.push(`Notes: ${c}`)
      return parts.join('\n')
    })
    .filter((s) => s.length > 0)
  return blocks.join('\n\n---\n\n')
}

function initialAnalysisGuidance(repo: StoredRepo): string {
  const raw = repo.analysis_guidance
  if (raw != null && raw.trim().length > 0) return raw
  return migrateLegacyIntentsToText(repo.pattern_intents ?? [])
}

export function PatternEditor({
  repo,
  onSave,
  saving,
  saveError,
}: {
  repo: StoredRepo
  onSave: (guidance: string) => void
  saving: boolean
  saveError: Error | null
}) {
  const [text, setText] = useState(() => initialAnalysisGuidance(repo))
  const [preview, setPreview] = useState(false)

  return (
    <Card className="border-[#E2E5EF] bg-white shadow-sm">
      <CardHeader className="border-b border-[#E2E5EF] bg-[#F8F9FC]">
        <div className="flex items-center justify-between gap-3">
          <div>
            <CardTitle className="text-base text-[#454E6E]">
              {'Patterns & modernization targets'}
            </CardTitle>
            <CardDescription className="text-[#6B7490]">
              One long field for any repo or stack.               This text is used by discover and worker agents so
              operators and agents share the same priorities (alongside YAML regex rules in the
              profile).
            </CardDescription>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setPreview((v) => !v)}
            className="shrink-0 gap-1.5 text-[#6B7490]"
          >
            {preview ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            {preview ? 'Edit' : 'Preview'}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-4 pt-5">
        <div className="space-y-2">
          <Label htmlFor="analysis-guidance" className="text-sm font-medium text-[#454E6E]">
            Guidance
          </Label>
          {preview ? (
            <div
              className={cn(
                'min-h-[14rem] w-full rounded-xl border border-[#E2E5EF] bg-[#F8F9FC]',
                'px-4 py-3 text-sm leading-relaxed text-[#454E6E]',
              )}
            >
              {text.trim() ? (
                <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed">
                  {text}
                </pre>
              ) : (
                <p className="text-[#C8CDE0]">Nothing saved yet.</p>
              )}
            </div>
          ) : (
            <textarea
              id="analysis-guidance"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={ANALYSIS_GUIDANCE_PLACEHOLDER}
              rows={16}
              spellCheck
              className={cn(
                'min-h-[14rem] w-full resize-y rounded-xl border border-[#E2E5EF] bg-[#F8F9FC]',
                'px-3 py-2 text-sm leading-relaxed text-[#454E6E] shadow-sm placeholder:text-[#C8CDE0]',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4051BF] focus-visible:border-[#4051BF]',
                'disabled:cursor-not-allowed disabled:opacity-50',
                'transition-colors',
              )}
            />
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            disabled={saving || preview}
            onClick={() => onSave(text)}
            className="bg-[#4051BF] text-white hover:bg-[#3344A8]"
          >
            {saving ? (
              <>
                <Loader2 className="animate-spin motion-reduce:animate-none" /> Saving…
              </>
            ) : (
              'Save guidance'
            )}
          </Button>
          {text.trim() && (
            <span className="text-xs text-[#9AA3BE]">{text.trim().split(/\s+/).length} words</span>
          )}
        </div>
        {saveError && (
          <p className="rounded-lg border border-[#FCA5A5] bg-[#FEE2E2] px-3 py-2 text-sm text-[#DC2626]">
            {saveError.message}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

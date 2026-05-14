import { CheckCircle2, Circle, Loader2, XCircle } from 'lucide-react'

import { cn } from '@/lib/utils'

export type StepStatus = 'pending' | 'running' | 'done' | 'skipped' | 'vetoed' | 'error'

export type PipelineStep = {
  id: string
  label: string
  status: StepStatus
  detail?: string
}

function StepIcon({ status }: { status: StepStatus }) {
  if (status === 'done')
    return <CheckCircle2 className="h-4 w-4 text-[#16A34A]" />
  if (status === 'running')
    return <Loader2 className="h-4 w-4 animate-spin text-[#4051BF] motion-reduce:animate-none" />
  if (status === 'vetoed' || status === 'error')
    return <XCircle className="h-4 w-4 text-[#DC2626]" />
  if (status === 'skipped')
    return <Circle className="h-4 w-4 text-[#9AA3BE]" />
  return <Circle className="h-4 w-4 text-[#C8CDE0]" />
}

function stepLabelClass(status: StepStatus): string {
  switch (status) {
    case 'done': return 'text-[#16A34A] font-medium'
    case 'running': return 'text-[#4051BF] font-semibold'
    case 'vetoed':
    case 'error': return 'text-[#DC2626] font-medium'
    case 'skipped': return 'text-[#9AA3BE]'
    default: return 'text-[#C8CDE0]'
  }
}

function connectorClass(leftStatus: StepStatus): string {
  if (leftStatus === 'done') return 'bg-[#16A34A]'
  if (leftStatus === 'running') return 'bg-[#4051BF] animate-pulse motion-reduce:animate-none'
  return 'bg-[#E2E5EF]'
}

interface PipelineStepperProps {
  steps: PipelineStep[]
  className?: string
  compact?: boolean
}

export function PipelineStepper({ steps, className, compact = false }: PipelineStepperProps) {
  return (
    <div className={cn('w-full', className)}>
      <div className="flex items-start">
        {steps.map((step, i) => (
          <div key={step.id} className="flex flex-1 flex-col items-center">
            <div className="flex w-full items-center">
              {i > 0 && (
                <div
                  className={cn(
                    'h-0.5 flex-1 transition-colors duration-300',
                    connectorClass(steps[i - 1]!.status),
                  )}
                />
              )}
              <div className="flex shrink-0 flex-col items-center">
                <StepIcon status={step.status} />
              </div>
              {i < steps.length - 1 && (
                <div
                  className={cn(
                    'h-0.5 flex-1 transition-colors duration-300',
                    connectorClass(step.status),
                  )}
                />
              )}
            </div>
            {!compact && (
              <div className="mt-1 flex flex-col items-center text-center">
                <span className={cn('text-[10px] leading-tight', stepLabelClass(step.status))}>
                  {step.label}
                </span>
                {step.detail && step.status !== 'pending' && (
                  <span className="mt-0.5 max-w-[6rem] truncate text-[9px] text-[#9AA3BE]" title={step.detail}>
                    {step.detail}
                  </span>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

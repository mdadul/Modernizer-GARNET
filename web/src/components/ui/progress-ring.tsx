import { cn } from '@/lib/utils'

interface ProgressRingProps {
  value: number
  max: number
  size?: number
  strokeWidth?: number
  label?: string
  sublabel?: string
  className?: string
  colorClass?: string
}

export function ProgressRing({
  value,
  max,
  size = 64,
  strokeWidth = 5,
  label,
  sublabel,
  className,
  colorClass = 'stroke-[#4051BF]',
}: ProgressRingProps) {
  const radius = (size - strokeWidth) / 2
  const circumference = 2 * Math.PI * radius
  const pct = max > 0 ? Math.min(value / max, 1) : 0
  const offset = circumference * (1 - pct)

  return (
    <div className={cn('flex flex-col items-center gap-1', className)}>
      <div className="relative" style={{ width: size, height: size }}>
        <svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          className="-rotate-90"
        >
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            strokeWidth={strokeWidth}
            className="stroke-[#E2E5EF]"
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            strokeWidth={strokeWidth}
            strokeDasharray={circumference}
            strokeDashoffset={offset}
            strokeLinecap="round"
            className={cn('transition-all duration-500', colorClass)}
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-[11px] font-bold tabular-nums text-[#454E6E]">
            {value}
          </span>
          {max < 9999 && (
            <span className="text-[9px] text-[#9AA3BE]">/{max}</span>
          )}
        </div>
      </div>
      {label && (
        <p className="text-center text-[10px] font-medium leading-tight text-[#6B7490]">
          {label}
        </p>
      )}
      {sublabel && (
        <p className="text-center text-[9px] leading-tight text-[#9AA3BE]">{sublabel}</p>
      )}
    </div>
  )
}

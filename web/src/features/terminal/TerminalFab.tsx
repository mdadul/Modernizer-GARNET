import { Terminal, X } from 'lucide-react'

import { cn } from '@/lib/utils'

type Props = {
  open: boolean
  onToggle: () => void
  hasRunning: boolean
}

export function TerminalFab({ open, onToggle, hasRunning }: Props) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-label={open ? 'Close live terminal' : 'Open live terminal'}
      className={cn(
        'fixed bottom-6 right-6 z-40 flex h-12 w-12 items-center justify-center rounded-full shadow-lg',
        'bg-[#0d0d1a] border text-gray-300',
        'transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-[#4051BF] focus:ring-offset-2 focus:ring-offset-transparent',
        open
          ? 'border-[#4051BF] text-white ring-2 ring-[#4051BF]/40'
          : 'border-[#2a2a40] hover:border-[#4051BF] hover:text-white',
      )}
    >
      {open ? (
        <X className="h-5 w-5" />
      ) : (
        <Terminal className="h-5 w-5" />
      )}

      {/* Running indicator */}
      {hasRunning && !open && (
        <span className="absolute right-2 top-2 flex h-2.5 w-2.5" aria-hidden>
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-green-400 opacity-75" />
          <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-green-500" />
        </span>
      )}

      {/* Active indicator when open */}
      {hasRunning && open && (
        <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-green-400" aria-hidden />
      )}
    </button>
  )
}

import * as React from 'react'

import { cn } from '@/lib/utils'

const Input = React.forwardRef<HTMLInputElement, React.ComponentProps<'input'>>(
  ({ className, type, ...props }, ref) => (
    <input
      type={type}
      className={cn(
        'flex h-9 w-full rounded-md border border-[#E4E8F0] bg-white px-3 py-1 text-sm text-[#1A2332] shadow-sm transition-colors',
        'file:border-0 file:bg-transparent file:text-sm file:font-medium',
        'placeholder:text-[#8A93B0]',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4051BF] focus-visible:ring-offset-1',
        'disabled:cursor-not-allowed disabled:opacity-50 disabled:bg-[#F7F8FA]',
        className,
      )}
      ref={ref}
      {...props}
    />
  ),
)
Input.displayName = 'Input'

export { Input }

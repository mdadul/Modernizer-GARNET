import { Slot } from '@radix-ui/react-slot'
import { cva, type VariantProps } from 'class-variance-authority'
import * as React from 'react'

import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4051BF] focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        default: 'bg-[#4051BF] text-white shadow hover:bg-[#3344A8]',
        secondary: 'bg-[#F0F2F7] text-[#1A2332] shadow-sm hover:bg-[#E4E8F0]',
        outline:
          'border border-[#E4E8F0] bg-white text-[#1A2332] shadow-sm hover:bg-[#F7F8FA] hover:border-[#C9D0E3]',
        ghost: 'text-[#4B5772] hover:bg-[#F0F2F7] hover:text-[#1A2332]',
        destructive: 'bg-[#DC2626] text-white shadow-sm hover:bg-[#B91C1C]',
        link: 'text-[#4051BF] underline-offset-4 hover:underline',
      },
      size: {
        default: 'h-9 px-4 py-2',
        sm: 'h-8 rounded-md px-3 text-xs',
        lg: 'h-10 rounded-md px-8',
        icon: 'h-9 w-9',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'default',
    },
  },
)

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : 'button'
    return (
      <Comp className={cn(buttonVariants({ variant, size, className }))} ref={ref} {...props} />
    )
  },
)
Button.displayName = 'Button'

// `buttonVariants` is consumed by non-component modules (e.g. alert-dialog).
// eslint-disable-next-line react-refresh/only-export-components -- shared CVA helper
export { Button, buttonVariants }

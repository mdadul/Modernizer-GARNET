import { cva, type VariantProps } from 'class-variance-authority'
import * as React from 'react'

import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center rounded-md border px-2.5 py-0.5 text-xs font-semibold transition-colors focus:outline-none focus:ring-2 focus:ring-[#4051BF] focus:ring-offset-2',
  {
    variants: {
      variant: {
        default: 'border-transparent bg-[#4051BF] text-white shadow',
        secondary: 'border-transparent bg-[#F0F2F7] text-[#4B5772]',
        outline: 'border-[#C9D0E3] text-[#4B5772] bg-transparent',
        success: 'border-transparent bg-[#DCFCE7] text-[#16A34A]',
      },
    },
    defaultVariants: {
      variant: 'default',
    },
  },
)

export interface BadgeProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />
}

export { Badge }
